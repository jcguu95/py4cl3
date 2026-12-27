"""Embedded acceptance tests with real CPython and raising wire sentinels."""
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
CASES=('python-json-guard-activation','scalars','interface','exception-recovery',
       'explicit-copy','lifetime','closed-sessions','arrays',
       'python-json-guard-restoration','close-with-wire-guards')

class EmbeddedNativeAcceptance(unittest.TestCase):
    def test_all_public_operations_avoid_json_and_eval(self):
        receipts=pathlib.Path(os.environ.get('PY4CL3_NATIVE_RECEIPTS',
                        tempfile.mkdtemp(prefix='py4cl3-native-'))).resolve()
        receipts.mkdir(parents=True,exist_ok=True)
        sbcl=os.environ.get('SBCL') or shutil.which('sbcl')
        self.assertTrue(sbcl,'Install SBCL and put it on PATH, or set SBCL. No downloads are performed.')
        output=receipts/'observations.tsv'
        log=receipts/'driver.log'
        self.assertFalse(output.exists(),'Refusing to replay an existing attempt: '+str(output))
        paths=[ROOT/'conformance/embedded_native_driver.lisp',
               ROOT/'conformance/embedded_native_fixtures.py',pathlib.Path(__file__),
               ROOT/'common-lisp/py4cl3.lisp',ROOT/'common-lisp/embedded-native.lisp',ROOT/'py4cl3/owner.py']
        command=[sbcl,'--dynamic-space-size','512','--noinform','--disable-debugger','--script',str(paths[0])]
        env=dict(os.environ,PY4CL3_NATIVE_OUTPUT=str(output),
                 PY4CL3_PYTHON=os.environ.get('PY4CL3_PYTHON',sys.executable),PYTHONPATH=str(ROOT))
        manifest={'command':command,'source_sha256':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},
                  'cases':CASES,'status':'RUNNING','policy':'real embedded runtime, guards after initialization, no replay or dependency downloads'}
        with log.open('wb') as stream:
            process=subprocess.Popen(command,cwd=ROOT,env=env,stdout=stream,stderr=subprocess.STDOUT)
            manifest['pid']=process.pid
            (receipts/'attempt.json').write_text(json.dumps(manifest,indent=2))
            try: code=process.wait(timeout=90)
            except subprocess.TimeoutExpired:
                manifest['status']='UNKNOWN'
                (receipts/'attempt.json').write_text(json.dumps(manifest,indent=2))
                self.fail('UNKNOWN process retained, no replay: '+str(receipts/'attempt.json'))
        manifest.update(status='EXITED',exit_code=code)
        (receipts/'attempt.json').write_text(json.dumps(manifest,indent=2))
        self.assertEqual(code,0,'Driver fatal failure: '+str(log))
        rows=[line.split('\t',2) for line in output.read_text().splitlines()] if output.exists() else []
        self.assertEqual([r[0] for r in rows],list(CASES),'Missing observations: '+str(log))
        for name,status,*detail in rows:
            with self.subTest(case=name):
                self.assertEqual(status,'PASS',' '.join(detail))

if __name__=='__main__':
    unittest.main()

