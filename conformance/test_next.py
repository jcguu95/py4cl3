"""Mutation tests of the new controller. Never missing-component passes."""
import collections
import copy
import json
import pathlib
import tempfile
import unittest

from .next_catalog import cases, profiles, DEPENDENCIES, scheduled_actions
from .next_runner import main, validate_next, write_manifest
from .runner import ContractFailure, payload_for
from .test_harness import set_path


def witness(case):
    rows = {s['id']: {'step': s['id']} for s in case['steps']}
    for check in case['checks']:
        value = check['expected']
        if check['operator'] == 'near':
            value = value['value']
        set_path(rows[check['step']], check['path'], copy.deepcopy(value))
    return {'completed': True, 'observations': list(rows.values()),
            'provenance': {'kind': 'oracle-fixture', 'subject': case['component'],
                           'scope': 'workflow' if case['component'] == 'scientific-workflow' else 'component'},
            'loaded_components': [case['component']],
            'injected_interfaces': copy.deepcopy(DEPENDENCIES[case['component']][0])}


class NextControllerTests(unittest.TestCase):
    def test_each_component_goal_and_profile_is_reachable(self):
        self.assertEqual(set(DEPENDENCIES), {c['component'] for c in cases})
        self.assertEqual({1, 2, 3, 4}, {c['goal'] for c in cases})
        self.assertEqual(len(cases), len({c['id'] for c in cases}))
        for case in cases:
            with self.subTest(case=case['id']):
                self.assertEqual(case['steps'][0]['op'], 'create_component')
                self.assertEqual(case['steps'][-1]['op'], 'destroy_component')
                ids = [s['id'] for s in case['steps']]
                self.assertEqual(len(ids), len(set(ids)))
                self.assertTrue(all(c['step'] in ids for c in case['checks']))
                self.assertGreater(len(case['checks']), len(case['steps']))
                self.assertTrue(any(p['component'] == case['component'] and
                                    set(case['requires']) <= set(p['capabilities']) for p in profiles.values()))
                validate_next(case, witness(case), production=False)

    def test_every_assertion_rejects_corruption(self):
        count = 0
        for case in cases:
            good = witness(case)
            for check in case['checks']:
                bad = copy.deepcopy(good)
                row = next(r for r in bad['observations'] if r['step'] == check['step'])
                set_path(row, check['path'], None if check['expected'] is not None else {'bad': True})
                with self.subTest(case=case['id'], path=check['path']), self.assertRaises(ContractFailure):
                    validate_next(case, bad, production=False)
                count += 1
        self.assertGreater(count, 1500)

    def test_missing_duplicate_extra_out_of_order_and_unfinished_observations(self):
        case = cases[0]
        good = witness(case)
        for fault in ('missing', 'duplicate', 'extra', 'incomplete', 'wrong-step-type'):
            bad = copy.deepcopy(good)
            if fault == 'missing':
                bad['observations'].pop()
            elif fault == 'duplicate':
                bad['observations'].append(bad['observations'][0])
            elif fault == 'extra':
                bad['observations'].append({'step': 'foreign'})
            elif fault == 'incomplete':
                bad['completed'] = False
            else:
                bad['observations'][0]['step'] = 0
            with self.subTest(fault=fault), self.assertRaises(ContractFailure):
                validate_next(case, bad, production=False)
        good['observations'].reverse()  # Async observation arrival order is irrelevant.
        validate_next(case, good, production=False)

    def test_whole_framework_and_wrong_injections_cannot_pass_as_component(self):
        for component in DEPENDENCIES:
            case = next(c for c in cases if c['component'] == component)
            good = witness(case)
            for field in ('scope', 'subject', 'injected', 'missing-load', 'duplicate-load', 'foreign-load'):
                bad = copy.deepcopy(good)
                if field in ('scope', 'subject'):
                    bad['provenance'][field] = 'wrong'
                elif field == 'injected':
                    bad['injected_interfaces'] = {'unwanted': 'real-framework'}
                elif field == 'missing-load':
                    bad['loaded_components'] = []
                elif field == 'duplicate-load':
                    bad['loaded_components'] *= 2
                else:
                    bad['loaded_components'].append('foreign-unlisted-framework')
                with self.subTest(component=component, field=field), self.assertRaises(ContractFailure):
                    validate_next(case, bad, production=False)

    def test_fixture_cannot_establish_production_or_bypass_provenance(self):
        case = cases[0]
        response = witness(case)
        with self.assertRaises(ContractFailure):
            validate_next(case, response)
        response['provenance']['kind'] = 'production'
        with self.assertRaises(ContractFailure):
            validate_next(case, response)
        response['provenance']['evidence'] = {'source_sha256': 'a'*64, 'trace_sha256': 'b'*64,
                                             'oracle_imported': False}
        validate_next(case, response)  # Validator accepts syntactic evidence, not proof of honesty.
        for field, value in (('source_sha256', 'G'*64), ('trace_sha256', ''), ('oracle_imported', True)):
            bad = copy.deepcopy(response)
            bad['provenance']['evidence'][field] = value
            with self.assertRaises(ContractFailure):
                validate_next(case, bad)

    def test_payload_has_no_oracle_or_assertion_expressions(self):
        for case in cases:
            profile = next(p for p in profiles.values() if p['component'] == case['component'])
            payload = payload_for(case, profile)
            self.assertNotIn('checks', payload)
            self.assertNotIn('expected', payload)
            self.assertNotIn('goal', payload)
            self.assertEqual(payload['steps'], case['steps'])

    def test_all_profiles_plan_pending_only(self):
        with tempfile.TemporaryDirectory() as directory:
            for name, profile in profiles.items():
                path = pathlib.Path(directory) / (name + '.json')
                with self.subTest(profile=name):
                    self.assertEqual(main(['--profile', name, '--plan', '--report', str(path)]), 0)
                    report = json.loads(path.read_text())
                    self.assertEqual(report['counts']['PASS'], 0)
                    self.assertEqual(report['counts']['FAIL'], 0)
                    self.assertEqual(report['counts']['NOT_APPLICABLE'], 0)
                    self.assertEqual(report['counts']['PENDING'], sum(c['component'] == profile['component'] for c in cases))
                    self.assertTrue(all(r['status'] == 'PENDING' for r in report['results']))
            path = pathlib.Path(directory) / 'missing.json'
            self.assertEqual(main(['--profile', 'session', '--report', str(path)]), 2)

    def test_numeric_oracle_rejects_nan_infinity_wrong_shape_and_boolean(self):
        case = next(c for c in cases if any(k['operator'] == 'near' for k in c['checks']))
        check = next(k for k in case['checks'] if k['operator'] == 'near')
        for bad_value in (float('nan'), float('inf'), True, [], [[True]], [[1.0]], [[9e99, 9e99]]):
            bad = witness(case)
            row = next(r for r in bad['observations'] if r['step'] == check['step'])
            set_path(row, check['path'], bad_value)
            with self.assertRaises(ContractFailure):
                validate_next(case, bad, production=False)

    def test_at_most_bound_rejects_negative_nan_boolean_and_overflow(self):
        case = next(c for c in cases if any(k['operator'] == 'at-most' for k in c['checks']))
        check = next(k for k in case['checks'] if k['operator'] == 'at-most')
        for bad_value in (-1, float('nan'), float('inf'), True, check['expected']+1):
            bad = witness(case)
            row = next(r for r in bad['observations'] if r['step'] == check['step'])
            set_path(row, check['path'], bad_value)
            with self.assertRaises(ContractFailure):
                validate_next(case, bad, production=False)

    def test_stress_cases_are_bounded_reproducible_and_not_replays(self):
        self.assertEqual(scheduled_actions(41), scheduled_actions(41))
        self.assertNotEqual(scheduled_actions(7), scheduled_actions(41))
        stress = [c for c in cases if c['stress']]
        self.assertGreater(len(stress), 15)
        for case in stress:
            self.assertEqual(case['timeout_seconds'], 600)
            self.assertTrue(any(s['op'].startswith(('run_', 'ownership_', 'shm_')) for s in case['steps']))
            self.assertTrue(any(k['operator'] == 'at-most' or k['expected'] == 0 for k in case['checks']))
        unknown = [c for c in cases if 'unknown' in c['id'] and c['component'] not in ('contract', 'codec')]
        self.assertTrue(unknown)
        self.assertTrue(all(any(s['op'] == 'observe' and
                                    any(word in s['args']['field'] for word in ('replay', 'reachable', 'root'))
                                    for s in c['steps']) for c in unknown))

    def test_manifest_serializes_without_nonfinite_numbers_and_has_hashes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory) / 'manifest.json'
            result = write_manifest(path)
            self.assertEqual(result, json.loads(path.read_text()))
            self.assertEqual(result['case_count'], len(cases))
            self.assertEqual(sum(result['components'].values()), len(cases))
            self.assertTrue(all(len(x) == 64 for x in result['source_sha256'].values()))


class HostileFixtureDataTests(unittest.TestCase):
    def test_frame_mutations_and_every_split_are_actual_bytes(self):
        import struct
        from .next_fixtures import codec_fixture, transport_fixture
        for case in cases:
            if case['component'] == 'codec':
                for step in case['steps']:
                    if step['op'] != 'decode_fault_fixture':
                        continue
                    wire = bytes.fromhex(step['args']['fixture']['wire_hex'])
                    self.assertEqual(wire[:4], b'P4J1')
                    self.assertGreaterEqual(len(wire), 8)
                    length = struct.unpack('!I', wire[4:8])[0]
                    if step['args']['fault'] == 'huge-length':
                        self.assertEqual(length, 2**32-1)
                        self.assertEqual(len(wire), 8)
                    else:
                        self.assertEqual(length, len(wire)-8)
        fixture = transport_fixture('every-byte-split')
        wire = bytes.fromhex(fixture['wire_hex'])
        self.assertEqual(fixture['split_offsets'], list(range(1, len(wire))))
        for offset in fixture['split_offsets']:
            self.assertEqual(wire[:offset] + wire[offset:], wire)
        self.assertEqual(transport_fixture('length-bomb')['wire_hex'], '50344a31ffffffff')

    def test_invalid_descriptors_are_fully_specified_without_mapping(self):
        from .next_fixtures import buffer_fixture
        faults = [step['args']['defect'] for case in cases for step in case['steps']
                  if step['op'] == 'exercise_invalid_descriptor']
        self.assertEqual(len(faults), 12)
        for fault in faults:
            fixture = buffer_fixture(fault)
            self.assertEqual(fixture['allocation_generation'], 1)
            self.assertEqual(fixture['allocation_session'], 'S')
            self.assertEqual(set(fixture['descriptor']), {'size', 'offset', 'shape', 'strides', 'item_size',
                                                        'generation', 'session', 'readonly'})

    def test_existing_python_codec_rejects_all_new_bad_frame_fixtures(self):
        # A real regression for the existing codec only. Not evidence for any
        # pending session/proxy/embedded/SHM or scientific workflow subject.
        from py4c_components.codec import Codec
        from py4c_components.contract import ComponentError
        for case in cases:
            for step in case['steps']:
                if step['op'] == 'decode_fault_fixture':
                    with self.subTest(case=case['id']), self.assertRaises(ComponentError) as ctx:
                        Codec(nested_depth=8).decode(bytes.fromhex(step['args']['fixture']['wire_hex']))
                    self.assertEqual(ctx.exception.code, 'ProtocolError')

    def test_all_components_have_hostile_stress_and_no_fixture_starts_production(self):
        stress = {c['component'] for c in cases if c['stress']}
        self.assertEqual(stress, set(DEPENDENCIES))
        import ast
        path = pathlib.Path(__file__).with_name('next_fixtures.py')
        tree = ast.parse(path.read_text())
        modules = [n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
        modules += [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
        self.assertEqual(set(modules), {'copy', 'json', 'struct'})


if __name__ == '__main__':
    unittest.main()
