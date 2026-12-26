"""Oracle/fixture/reader tests only; never a PASS for the missing public API."""
import ast
import contextlib
import copy
import io
import json
import os
import pathlib
import re
import subprocess
import tempfile
import unittest

from .interface_contract import API, RULES, VERSION, PROFILES
from .interface_catalog import cases, profiles
from .interface_runner import applies, form_digest, main, reader_data, validate_interface, write_manifest
from .runner import ContractFailure, payload_for
from .test_harness import set_path


def witness(case, profile=None):
    rows = {s['id']: {'step': s['id']} for s in case['steps']}
    for check in case['checks']:
        expected = check['expected']['value'] if check['operator'] == 'near' else check['expected']
        set_path(rows[check['step']], check['path'], copy.deepcopy(expected))
    for step in case['steps']:
        if step['op'] == 'eval_cl':
            rows[step['id']]['evaluation'] = {'entrypoint': 'py', 'form_sha256': form_digest(step['args']['form'])}
    return {'completed': True, 'observations': list(rows.values()),
            'provenance': {'kind': 'oracle-fixture', 'scope': 'public-interface', 'entrypoint': 'py',
                           'contract_version': VERSION, 'backend': profile['backend'] if profile else 'socket'}}


class InterfaceOracleTests(unittest.TestCase):
    def test_rules_symbols_and_case_ids_are_complete(self):
        self.assertEqual(len(cases), len({c['id'] for c in cases}))
        self.assertEqual(set(RULES), {r for c in cases for r in c['rules']})
        sources = '\n'.join(s['args']['form'] for c in cases for s in c['steps'] if s['op'] == 'eval_cl')
        conditions = '\n'.join(str(c['checks']) for c in cases)
        for symbol, kind in API.items():
            with self.subTest(symbol=symbol):
                self.assertIn('py:' + symbol, conditions if kind == 'condition' else sources)
        for case in cases:
            self.assertTrue(case['rules'])
            self.assertEqual(case['steps'][0]['op'], 'create_interface_harness')
            self.assertEqual(case['steps'][-1]['op'], 'destroy_interface_harness')
            self.assertGreater(len(case['checks']), len(case['steps']))
            self.assertTrue(any(applies(case, p) for p in profiles.values()))
            validate_interface(case, witness(case), production=False)

    def test_every_assertion_rejects_a_corrupted_value(self):
        count = 0
        for case in cases:
            good = witness(case)
            for check in case['checks']:
                bad = copy.deepcopy(good)
                row = next(r for r in bad['observations'] if r['step'] == check['step'])
                set_path(row, check['path'], None if check['expected'] is not None else {'bad': True})
                with self.subTest(case=case['id'], path=check['path']), self.assertRaises(ContractFailure):
                    validate_interface(case, bad, production=False)
                count += 1
        self.assertGreater(count, 1500)

    def test_all_common_forms_and_expected_values_are_identical_across_modes(self):
        self.assertEqual(set(profiles), {'socket', 'embedded', 'shm-sem', 'shm-spin', 'shm-hybrid'})
        common = [c for c in cases if c['modes'] is None]
        self.assertGreater(len(common), 100)
        for case in common:
            commands = None
            for profile in profiles.values():
                self.assertTrue(applies(case, profile))
                payload = payload_for(case, profile)
                self.assertNotIn('checks', payload)
                self.assertNotIn('expected', payload)
                if commands is None:
                    commands = payload['steps']
                self.assertEqual(commands, payload['steps'])
                validate_interface(case, witness(case, profile), profile, production=False)

    def test_scope_backend_contract_and_eval_digest_cannot_be_forged_by_label(self):
        case = cases[0]
        for field, value in (('scope', 'component'), ('entrypoint', 'old-client'),
                             ('contract_version', 'other-version'), ('backend', 'embedded')):
            bad = witness(case, profiles['socket'])
            bad['provenance'][field] = value
            with self.assertRaises(ContractFailure):
                validate_interface(case, bad, profiles['socket'], production=False)
        for mutation in ('missing', 'wrong-digest', 'wrong-entrypoint'):
            bad = witness(case)
            row = next(r for r in bad['observations'] if 'evaluation' in r)
            if mutation == 'missing':
                del row['evaluation']
            else:
                row['evaluation']['form_sha256' if mutation == 'wrong-digest' else 'entrypoint'] = 'wrong'
            with self.assertRaises(ContractFailure):
                validate_interface(case, bad, production=False)

    def test_missing_duplicate_extra_and_unfinished_observations_fail(self):
        case = cases[0]
        for mutation in ('missing', 'duplicate', 'extra', 'unfinished'):
            bad = witness(case)
            if mutation == 'missing':
                bad['observations'].pop()
            elif mutation == 'duplicate':
                bad['observations'].append(bad['observations'][0])
            elif mutation == 'extra':
                bad['observations'].append({'step': 'unknown'})
            else:
                bad['completed'] = False
            with self.assertRaises(ContractFailure):
                validate_interface(case, bad, production=False)

    def test_oracle_cannot_establish_public_api_conformance(self):
        with self.assertRaises(ContractFailure):
            validate_interface(cases[0], witness(cases[0]))

    def test_physical_placement_waiting_and_provenance_are_mandatory(self):
        case = cases[0]
        for profile in profiles.values():
            response = witness(case, profile)
            response['provenance'].update(kind='production', oracle_imported=False, silent_fallbacks=0,
                                          source_sha256='a'*64, trace_sha256='b'*64, waiting=profile['waiting'],
                                          participants=[{'language': 'cl', 'pid': 101},
                                                        {'language': 'python', 'pid': 101 if profile['mode']=='embedded' else 102}])
            validate_interface(case, response, profile)  # Syntactic evidence only, not an audited product run.
            for mutation in ('wrong-pid', 'wrong-wait', 'oracle', 'fallback', 'no-trace', 'bool-pid', 'bool-fallback'):
                bad = copy.deepcopy(response)
                if mutation == 'wrong-pid':
                    bad['provenance']['participants'][1]['pid'] = 102 if profile['mode']=='embedded' else 101
                elif mutation == 'wrong-wait':
                    bad['provenance']['waiting'] = 'not-this-wait'
                elif mutation == 'oracle':
                    bad['provenance']['oracle_imported'] = True
                elif mutation == 'fallback':
                    bad['provenance']['silent_fallbacks'] = 1
                elif mutation == 'bool-fallback':
                    bad['provenance']['silent_fallbacks'] = False
                elif mutation == 'no-trace':
                    bad['provenance']['trace_sha256'] = ''
                else:
                    bad['provenance']['participants'][0]['pid'] = True
                with self.subTest(profile=profile['backend'], mutation=mutation), self.assertRaises(ContractFailure):
                    validate_interface(case, bad, profile)

    def test_all_modes_plan_pending_and_missing_adapter_is_nonzero(self):
        with tempfile.TemporaryDirectory() as directory:
            for name, profile in profiles.items():
                path = pathlib.Path(directory)/(name+'.json')
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(main(['--profile', name, '--plan', '--report', str(path)]), 0)
                report = json.loads(path.read_text())
                self.assertEqual(report['counts']['PASS'], 0)
                self.assertEqual(report['counts']['FAIL'], 0)
                self.assertEqual(report['counts']['UNKNOWN'], 0)
                self.assertEqual(report['counts']['NOT_APPLICABLE'], 0)
                self.assertEqual(report['counts']['PENDING'], sum(applies(c, profile) for c in cases))
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(['--profile', 'embedded', '--case', 'interface/session/no-implicit-start',
                                       '--report', str(pathlib.Path(directory)/'missing.json')]), 2)

    def test_numeric_bounds_reject_bad_shape_boolean_nonfinite_and_excess(self):
        for operator in ('near', 'at-most'):
            case = next(c for c in cases if any(k['operator']==operator for k in c['checks']))
            check = next(k for k in case['checks'] if k['operator']==operator)
            for value in (True, float('nan'), float('inf'), -1 if operator=='at-most' else [], 10**20):
                bad = witness(case)
                row = next(r for r in bad['observations'] if r['step']==check['step'])
                set_path(row, check['path'], value)
                with self.assertRaises(ContractFailure):
                    validate_interface(case, bad, production=False)

    def test_unknown_and_transfer_assertions_are_tied_to_actual_commands(self):
        unknown = [c for c in cases if 'E2' in c['rules']]
        self.assertTrue(all(any(s['op']=='observe_interface' and s['args']['field']=='automatic_replays'
                                for s in c['steps']) for c in unknown))
        owner = next(c for c in cases if c['id'].endswith('large-return-stays-owner-side'))
        fields = [s['args']['field'] for s in owner['steps'] if s['op']=='observe_interface']
        self.assertEqual(fields.count('bulk_bytes_received'), 2)
        for case in cases:
            self.assertFalse(case['steps'][-1]['args']['discard_unknown'])

    def test_manifest_and_reader_input_have_stable_versions_and_hashes(self):
        with tempfile.TemporaryDirectory() as directory:
            p=pathlib.Path(directory)/'manifest.json'
            result=write_manifest(p)
            self.assertEqual(result,json.loads(p.read_text()))
            self.assertEqual(result['protocol'],VERSION)
            self.assertTrue(all(result['rule_cases'].values()))
            self.assertEqual(result['case_count'],len(cases))
            count=reader_data(pathlib.Path(directory)/'forms.lisp')
            self.assertGreater(count,400)
            self.assertTrue(all(len(x)==64 for x in result['source_sha256'].values()))

    def test_actual_cl_reader_accepts_all_sources_without_implementing_or_evaluating(self):
        executable=os.environ.get('SBCL')
        if not executable:
            self.skipTest('SBCL not provided; reader audit remains pending')
        with tempfile.TemporaryDirectory() as directory:
            p=pathlib.Path(directory)/'forms.lisp'
            count=reader_data(p)
            script=pathlib.Path(__file__).with_name('interface_reader.lisp')
            result=subprocess.run([executable,'--script',str(script),str(p)],capture_output=True,text=True,timeout=15)
            self.assertEqual(result.returncode,0,result.stderr[-2000:])
            self.assertIn('READ-ONLY '+str(count)+' forms; zero evaluations',result.stdout)


class PublicPythonFixtureTests(unittest.TestCase):
    def setUp(self):
        from . import interface_python_fixture as f
        self.f=f
        f.reset()

    def test_binding_fixture_has_real_python_signature_and_no_prebinding_side_effect(self):
        f=self.f
        for call in (lambda:f.bind(a=20),lambda:f.bind(),lambda:f.bind(20,22,b=1),lambda:f.bind(20,missing=1)):
            with self.assertRaises(TypeError):call()
        self.assertEqual(f.counter('calls'),0)
        self.assertEqual(f.bind(20,b=1,scale=2),42)
        self.assertEqual(f.exact_kwargs(some_Name=42),[('some_Name',42)])

    def test_object_alias_indexing_mutation_property_and_repr_fixture(self):
        f=self.f;o=f.new_object()
        self.assertIs(o.alias(),o)
        self.assertEqual(o[-1],30)
        self.assertEqual(o[::2],[10,30])
        o[1]=99
        self.assertEqual(f.counter('mutations'),1)
        with self.assertRaises(ValueError):o.broken
        self.assertEqual(o.answer,42)
        with self.assertRaises(RuntimeError):repr(o)
        self.assertEqual(f.counter('repr_calls'),1)

    def test_fixture_weak_reference_does_not_artificially_keep_object_alive(self):
        f=self.f;o=f.new_object()
        self.assertEqual(f.collect_and_count(),1)
        del o
        self.assertEqual(f.collect_and_count(),0)

    def test_callback_fixture_retains_and_invokes_real_callable_on_foreign_thread(self):
        f=self.f
        self.assertEqual(f.call_callback(lambda x:x*2),42)
        self.assertTrue(f.retain_callback(lambda x:x*2))
        self.assertEqual(f.invoke_retained(),42)
        self.assertEqual(f.foreign_thread_callback(lambda x:x*2),42)
        f.drop_retained()
        with self.assertRaises(KeyError):f.invoke_retained()

    def test_container_false_none_empty_and_cycle_are_distinct_fixture_objects(self):
        f=self.f;x=f.container()
        self.assertIs(x[0],False);self.assertIs(x[1],None);self.assertEqual(x[2],[])
        cycle=f.cyclic_container();self.assertIs(cycle[0],cycle)
        self.assertEqual(len(f.large_object(1024)),1024)
        with self.assertRaises(ValueError):f.fail_after_increment()
        self.assertEqual(f.counter('mutations'),1)

    def test_fixture_does_not_import_production_bridge_or_heavy_dependencies(self):
        path=pathlib.Path(__file__).with_name('interface_python_fixture.py')
        tree=ast.parse(path.read_text())
        imports=[a.name for n in ast.walk(tree) if isinstance(n,ast.Import) for a in n.names]
        imports += [n.module for n in ast.walk(tree) if isinstance(n,ast.ImportFrom)]
        self.assertEqual(set(imports),{'gc','threading','weakref'})


if __name__=='__main__':
    unittest.main()
