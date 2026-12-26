"""Controller/reader tests only; no native frontend, model, GUI or service runs."""
import contextlib
import copy
import hashlib
import io
import json
import os
import pathlib
import shutil
import tempfile
import unittest

from .scenarios import ROOT,VERSION,PROFILES,catalog,load,main,refresh,validate_scenario
from .runner import ContractFailure,payload_for
from .test_harness import set_path


def witness(case,profile=None):
    rows={s['id']:{'step':s['id']} for s in case['steps']}
    for check in case['checks']:
        op=check['operator']
        if 'expected' in check:value=copy.deepcopy(check['expected'])
        elif op=='finite-range':value=(check['minimum']+check['maximum'])/2
        elif op=='length-range':value=[{} for _ in range(check['minimum'])]
        elif op=='all-finite-range':value=[{check['field']:(check['minimum']+check['maximum'])/2}]
        else:raise AssertionError(op)
        try:
            current=rows[check['step']]
            for k in check['path']:current=current[k]
        except (KeyError,IndexError,TypeError):current=None
        # Merge independent checks on result lists and report rows.
        if op=='length-range' and isinstance(current,list):
            while len(current)<check['minimum']:current.append({})
            continue
        if op=='all-finite-range' and isinstance(current,list):
            for row in current:row[check['field']]=(check['minimum']+check['maximum'])/2
            continue
        row=rows[check['step']]
        for i,key in enumerate(check['path'][:-1]):
            nxt=check['path'][i+1]
            if isinstance(row,list):
                while len(row)<=key:row.append({} if not isinstance(nxt,int) else [])
                row=row[key]
            else:
                row=row.setdefault(key,[] if isinstance(nxt,int) else {})
        key=check['path'][-1]
        if isinstance(row,list):
            while len(row)<=key:row.append({})
            row[key]=value
        else:row[key]=value
    source=case['steps'][1]['args']['form']
    rows['s1']['evaluation']={'scope':'frontend-scenario','form_sha256':hashlib.sha256(source.encode()).hexdigest()}
    return {'completed':True,'observations':list(rows.values()),'provenance':{'kind':'oracle-fixture',
            'scope':'frontend-scenario','contract_version':VERSION,'backend':profile['backend'] if profile else 'socket'}}


class ScenarioControllerTests(unittest.TestCase):
    def test_one_independent_file_per_scenario_and_declared_inputs(self):
        manifest=load();cases=catalog();fixtures=json.loads((ROOT/'fixtures.json').read_text())
        self.assertEqual(len(cases),11)
        self.assertEqual(len(cases),len({c['id'] for c in cases}))
        self.assertEqual({c['source_file'] for c in cases},{p.name for p in ROOT.glob('*.lisp')})
        self.assertEqual({c['source_file'] for c in cases},{s['file'] for s in manifest['scenarios']})
        for case,row in zip(cases,manifest['scenarios']):
            self.assertGreater(len(case['checks']),3)
            self.assertTrue(set(row['fixtures'])<=set(fixtures))
            self.assertTrue(row['form'])
            validate_scenario(case,witness(case),production=False)

    def test_every_assertion_rejects_corruption(self):
        for case in catalog():
            for check in case['checks']:
                bad=witness(case);row=next(r for r in bad['observations'] if r['step']==check['step'])
                path=check['path'];obj=row
                for key in path[:-1]:obj=obj[key]
                obj[path[-1]]=None
                with self.subTest(case=case['id'],path=path),self.assertRaises(ContractFailure):
                    validate_scenario(case,bad,production=False)

    def test_common_forms_and_expectations_are_shared_by_all_modes(self):
        for case in catalog():
            steps=None
            for profile in PROFILES.values():
                payload=payload_for(case,profile)
                if steps is None:steps=payload['steps']
                self.assertEqual(steps,payload['steps'])
                self.assertNotIn('checks',payload)
                validate_scenario(case,witness(case,profile),profile,production=False)

    def test_all_five_profiles_plan_pending_without_running_external_work(self):
        with tempfile.TemporaryDirectory() as directory:
            for name in PROFILES:
                p=pathlib.Path(directory)/(name+'.json')
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(main(['--profile',name,'--plan','--report',str(p)]),0)
                result=json.loads(p.read_text())
                self.assertEqual(result['counts'],{'PASS':0,'FAIL':0,'UNKNOWN':0,'PENDING':11,'NOT_APPLICABLE':0})
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(['--case','text-embedding-nearest','--report',str(p)]),2)

    def test_source_changes_make_manifest_stale(self):
        with tempfile.TemporaryDirectory() as directory:
            root=pathlib.Path(directory)/'scenarios';shutil.copytree(ROOT,root)
            load(root)
            p=root/'pandas-query.lisp';p.write_text(p.read_text()+'\n; modified syntax\n')
            with self.assertRaises(ContractFailure):load(root)

    def test_missing_extra_or_rehashed_reader_metadata_is_rejected(self):
        for mutation in ('missing-source','extra-source','wrong-reader'):
            with tempfile.TemporaryDirectory() as directory:
                root=pathlib.Path(directory)/'scenarios';shutil.copytree(ROOT,root)
                if mutation=='missing-source':(root/'matrix-room-history.lisp').unlink()
                elif mutation=='extra-source':(root/'extra.lisp').write_text('(oops)')
                else:
                    p=root/'manifest.json';x=json.loads(p.read_text());x['reader_sha256']='0'*64;p.write_text(json.dumps(x))
                with self.assertRaises(ContractFailure):load(root)

    def test_frontend_receipt_scope_backend_and_oracle_are_mandatory(self):
        case=catalog()[0]
        with self.assertRaises(ContractFailure):validate_scenario(case,witness(case))
        for mutation in ('no-evaluation','wrong-version','wrong-scope','wrong-backend'):
            bad=witness(case,PROFILES['socket'])
            if mutation=='no-evaluation':del bad['observations'][1]['evaluation']
            else:bad['provenance'][{'wrong-version':'contract_version','wrong-scope':'scope','wrong-backend':'backend'}[mutation]]='wrong'
            with self.assertRaises(ContractFailure):validate_scenario(case,bad,PROFILES['socket'],production=False)

    def test_physical_placement_waiting_and_source_trace_evidence(self):
        case=catalog()[0]
        for profile in PROFILES.values():
            good=witness(case,profile);good['provenance'].update(kind='production',source_sha256='a'*64,
                trace_sha256='b'*64,oracle_imported=False,silent_fallbacks=0,waiting=profile['waiting'],
                participants=[{'language':'cl','pid':101},{'language':'python','pid':101 if profile['mode']=='embedded' else 102}])
            validate_scenario(case,good,profile) # syntactic evidence only; not a production run
            for mutation in ('bool-fallback','bool-pid','wrong-placement','missing-trace','wrong-waiting'):
                bad=copy.deepcopy(good);p=bad['provenance']
                if mutation=='bool-fallback':p['silent_fallbacks']=False
                elif mutation=='bool-pid':p['participants'][0]['pid']=True
                elif mutation=='wrong-placement':p['participants'][1]['pid']=102 if profile['mode']=='embedded' else 101
                elif mutation=='missing-trace':p['trace_sha256']=''
                else:p['waiting']='wrong'
                with self.assertRaises(ContractFailure):validate_scenario(case,bad,profile)

    def test_range_bounds_reject_nan_infinity_boolean_and_overflow(self):
        for case in catalog():
            for check in case['checks']:
                if check['operator']!='finite-range':continue
                for value in (float('nan'),float('inf'),True,check['maximum']+1):
                    bad=witness(case);row=bad['observations'][1]
                    obj=row
                    for key in check['path'][:-1]:obj=obj[key]
                    obj[check['path'][-1]]=value
                    with self.assertRaises(ContractFailure):validate_scenario(case,bad,production=False)

    def test_set_comparison_rejects_duplicate_or_missing_experiments(self):
        case=next(c for c in catalog() if c['id']=='ml-experiment-spec')
        for mutation in ('duplicate','missing'):
            bad=witness(case);pairs=bad['observations'][1]['data']['observations']['model_seed_pairs']
            if mutation=='duplicate':pairs[-1]=pairs[0]
            else:pairs.pop()
            with self.assertRaises(ContractFailure):validate_scenario(case,bad,production=False)

    def test_fixture_plans_never_install_download_or_connect_to_real_services(self):
        fixtures=json.loads((ROOT/'fixtures.json').read_text())
        self.assertEqual(fixtures['matrix-local-server']['allowed_methods'],['GET'])
        self.assertFalse(fixtures['matrix-local-server']['external_connections'])
        self.assertTrue(fixtures['text-embedding-model']['local_files_only'])
        for case in catalog():
            setup=case['steps'][0]['args']
            self.assertFalse(setup['auto_install']);self.assertFalse(setup['auto_download']);self.assertFalse(setup['external_services'])
            self.assertFalse(case['steps'][-1]['args']['discard_unknown'])

    def test_actual_sbcl_reader_matches_all_files_without_frontend_evaluation(self):
        executable=os.environ.get('SBCL')
        if not executable:self.skipTest('Explicit trusted SBCL missing; reader audit pending')
        with tempfile.TemporaryDirectory() as directory:
            root=pathlib.Path(directory)/'scenarios';shutil.copytree(ROOT,root)
            result=refresh(executable,root)
            self.assertEqual(result['scenarios'],load()['scenarios'])
            self.assertEqual(result['reader_evaluations'],0)


if __name__=='__main__':unittest.main()
