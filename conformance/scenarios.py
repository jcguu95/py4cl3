"""Test-only loader/controller for one-source-per-file frontend scenarios."""
import copy
import hashlib
import json
import math
import os
import pathlib
import re
import subprocess
import sys
import tempfile

from .interface_contract import PROFILES
from .runner import ContractFailure, lookup, main as run, strict_equal, validate

ROOT = pathlib.Path(__file__).resolve().parents[1] / 'scenarios'
VERSION = 'py4cl3-scenario-syntax-v1'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def refresh(executable, root=ROOT):
    """Parse with an explicitly selected trusted SBCL; zero frontend evaluations."""
    contract = json.loads((root/'frontends.json').read_text())
    declarations = [[name, [s.upper() for s in symbols]] for name, symbols in contract['packages'].items()]
    def string(s):
        return '"' + s.replace('\\', '\\\\').replace('"', '\\"') + '"'
    data = '(' + ' '.join('(' + string(name) + ' (' + ' '.join(string(s) for s in symbols) + '))'
                          for name, symbols in declarations) + ')\n'
    paths = sorted(root.glob('*.lisp'))
    with tempfile.TemporaryDirectory() as temporary:
        path = pathlib.Path(temporary)/'symbols.lisp';path.write_text(data)
        result = subprocess.run([executable, '--script', str(pathlib.Path(__file__).with_name('scenario_reader.lisp')),
                                 str(path), *map(str,paths)],capture_output=True,text=True,timeout=20)
    if result.returncode:
        raise ContractFailure('Reader failed: '+result.stderr[-2500:])
    rows = json.loads(result.stdout)
    if 'zero frontend evaluations' not in result.stderr:
        raise ContractFailure('Missing reader-only receipt')
    names = [p.name for p in paths]+['frontends.json','fixtures.json']
    manifest = {'version':VERSION,'status':'PENDING; syntax review tests, no frontend implementation',
                'scenarios':rows,'source_sha256':{name:digest(root/name) for name in names},
                'reader_sha256':digest(pathlib.Path(__file__).with_name('scenario_reader.lisp')),
                'profiles':PROFILES,'reader_evaluations':0}
    (root/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
    return manifest


def load(root=ROOT):
    manifest=json.loads((root/'manifest.json').read_text())
    if manifest['version']!=VERSION or manifest['reader_evaluations']!=0:
        raise ContractFailure('Wrong scenario manifest version or execution status')
    expected={p.name for p in root.glob('*.lisp')}|{'frontends.json','fixtures.json'}
    if set(manifest['source_sha256'])!=expected:
        raise ContractFailure('Missing or unexpected scenario source')
    for name,sha in manifest['source_sha256'].items():
        if digest(root/name)!=sha:
            raise ContractFailure('Stale manifest; refresh after changing '+name)
    if digest(pathlib.Path(__file__).with_name('scenario_reader.lisp'))!=manifest['reader_sha256']:
        raise ContractFailure('Stale reader receipt')
    return manifest


def catalog(root=ROOT):
    manifest=load(root);fixtures=json.loads((root/'fixtures.json').read_text());cases=[]
    for row in manifest['scenarios']:
        setup={'frontend_version':VERSION,'prerequisites':row['requires'],
               'fixtures':{name:fixtures[name] for name in row['fixtures']},
               'auto_install':False,'auto_download':False,'external_services':False}
        steps=[{'id':'s0','op':'create_scenario_harness','args':setup},
               {'id':'s1','op':'eval_frontend','args':{'form':row['form'],'file':row['file']}},
               {'id':'s2','op':'destroy_scenario_harness','args':{'discard_unknown':False}}]
        checks=[{'step':s['id'],'path':['status'],'operator':'equal','expected':'ok'} for s in steps]
        for check in row['checks']:
            spec=copy.deepcopy(check)
            spec.update(step='s1',path=['data',*check['path']],operator=spec.pop('op'))
            if 'value' in spec:spec['expected']=spec.pop('value')
            checks.append(spec)
        cases.append({'id':row['id'],'area':row['id'],'requires':['core'],
                      'timeout_seconds':120 if 'katago' in row['id'] or 'text-embedding' in row['id'] else 30,
                      'steps':steps,'checks':checks,'source_file':row['file']})
    return cases


def finite(value):
    return type(value) is int or (type(value) is float and math.isfinite(value))


def close(actual,expected,tolerance):
    if isinstance(expected,list):
        return isinstance(actual,list) and len(actual)==len(expected) and all(close(a,b,tolerance) for a,b in zip(actual,expected))
    try:
        return finite(actual) and abs(actual-expected)<=tolerance
    except OverflowError:
        return False


def validate_scenario(case,response,configuration=None,*,production=True):
    ordinary=copy.copy(case);ordinary['checks']=[c for c in case['checks'] if c['operator'] in ('equal','at-most')]
    validate(ordinary,response,production=production)
    by_id={r['step']:r for r in response['observations']}
    for check in case['checks']:
        op=check['operator']
        if op in ('equal','at-most'):continue
        value=lookup(by_id[check['step']],check['path'])
        if op=='near':valid=close(value,check['expected'],check['tolerance'])
        elif op=='finite-range':valid=finite(value) and check['minimum']<=value<=check['maximum']
        elif op=='length-range':valid=isinstance(value,list) and check['minimum']<=len(value)<=check['maximum']
        elif op=='all-finite-range':
            valid=isinstance(value,list) and bool(value) and all(isinstance(v,dict) and finite(v.get(check['field']))
                  and check['minimum']<=v[check['field']]<=check['maximum'] for v in value)
        elif op=='set-equal':
            expected=check['expected']
            valid=(isinstance(value,list) and len(value)==len(expected) and
                   all(sum(strict_equal(v,e) for v in value)==1 for e in expected))
        else:raise ContractFailure('Unknown scenario assertion '+op)
        if not valid:raise ContractFailure('Scenario assertion failed: '+str(check['path']))
    evaluation=by_id['s1'].get('evaluation',{})
    source=case['steps'][1]['args']['form']
    if evaluation!={'scope':'frontend-scenario','form_sha256':hashlib.sha256(source.encode()).hexdigest()}:
        raise ContractFailure('Actual frontend form receipt missing')
    p=response.get('provenance',{})
    if p.get('scope')!='frontend-scenario' or p.get('contract_version')!=VERSION:
        raise ContractFailure('Wrong scenario scope/version')
    if configuration is not None and p.get('backend')!=configuration['backend']:
        raise ContractFailure('Wrong physical backend')
    if production:
        for key in ('source_sha256','trace_sha256'):
            if not isinstance(p.get(key),str) or not re.fullmatch('[0-9a-f]{64}',p[key]):
                raise ContractFailure('Missing source/trace evidence')
        if p.get('oracle_imported') is not False or type(p.get('silent_fallbacks')) is not int or p['silent_fallbacks']!=0:
            raise ContractFailure('Oracle imported or backend fallback')
        mode=PROFILES.get(p.get('backend'));people=p.get('participants')
        if (mode is None or not isinstance(people,list) or len(people)!=2
                or any(not isinstance(person,dict) or type(person.get('pid')) is not int
                       or person['pid']<=0 for person in people)
                or {person.get('language') for person in people}!={'cl','python'}):
            raise ContractFailure('Missing real CL/Python participants')
        if ((people[0]['pid']==people[1]['pid'])!=(mode['mode']=='embedded')
                or p.get('waiting')!=mode['waiting']):
            raise ContractFailure('Physical placement/wait policy mismatch')


def main(argv=None):
    args=sys.argv[1:] if argv is None else argv
    if args==['--refresh']:
        executable=os.environ.get('SBCL')
        if not executable:raise ContractFailure('Set SBCL to the explicitly trusted reader executable')
        manifest=refresh(executable)
        print(json.dumps({'scenarios':len(manifest['scenarios']),'frontend_evaluations':0}));return 0
    return run(args,catalog_cases=catalog(),profile_map=PROFILES,
               configuration_validator=validate_scenario,protocol=VERSION,kind='production-frontend-scenario-conformance')


if __name__=='__main__':raise SystemExit(main())
