"""Execute application source forms in a real SBCL session, without oracle access."""
import hashlib
import json
import os
import pathlib
import subprocess
import sys
from py4cl3.owner import Runtime

ROOT=pathlib.Path(__file__).resolve().parents[1]


def main():
    payload=json.load(sys.stdin);configuration=payload['configuration'];steps=payload['steps']
    executable=os.environ.get('SBCL')
    if not executable:raise RuntimeError('explicit trusted SBCL required')
    form=steps[1]['args']['form']
    request={'mode':configuration['mode'],'waiting':configuration['waiting'] or '',
             'fixtures':steps[0]['args']['fixtures'],'form':form}
    process=subprocess.run([executable,'--script',str(ROOT/'common-lisp/scenario-driver.lisp')],
                           input=json.dumps(request),text=True,capture_output=True,cwd=ROOT)
    if process.returncode:
        sys.stderr.write(process.stderr)
        raise RuntimeError('SBCL driver failed with exit '+str(process.returncode))
    raw=json.loads(process.stdout)
    decoder=Runtime();data=decoder.decode(raw['data'])
    rows=[{'step':'s0','status':raw['setup']},
          {'step':'s1','status':raw['run'],'data':data,
           'evaluation':{'scope':'frontend-scenario','form_sha256':hashlib.sha256(form.encode()).hexdigest()}},
          {'step':'s2','status':raw['cleanup']}]
    files=sorted((ROOT/'py4cl3').glob('*.py'))+sorted((ROOT/'common-lisp').glob('*.lisp'))
    source=hashlib.sha256()
    for file in files:source.update(str(file.relative_to(ROOT)).encode());source.update(file.read_bytes())
    response={'completed':True,'observations':rows,'diagnostic':raw['diagnostic'],
              'infrastructure':decoder.decode(raw['infrastructure']),
              'provenance':{'kind':'production','scope':'frontend-scenario','contract_version':payload['protocol'],
               'backend':configuration['backend'],'waiting':configuration['waiting'],'oracle_imported':False,
               'silent_fallbacks':0,'source_sha256':source.hexdigest(),
               'trace_sha256':hashlib.sha256(json.dumps(raw['trace'],sort_keys=True).encode()).hexdigest(),
               'participants':[{'language':'cl','pid':raw['cl_pid']},{'language':'python','pid':raw['python_pid']}]}}
    print(json.dumps(response,allow_nan=False))


if __name__=='__main__':main()
