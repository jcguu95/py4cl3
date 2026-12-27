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
    def test_deadlines_do_not_schedule_per_request(self):
        root=pathlib.Path(os.environ.get('PY4CL3_NATIVE_RECEIPTS',
                            tempfile.mkdtemp(prefix='py4cl3-deadline-'))).resolve()
        receipts=root/'deadline'
        receipts.mkdir(parents=True,exist_ok=False)
        sbcl=os.environ.get('SBCL') or shutil.which('sbcl')
        self.assertTrue(sbcl,'Install SBCL and put it on PATH, or set SBCL. No downloads are performed.')
        driver=ROOT/'conformance/embedded_deadline_contract.lisp'
        command=[sbcl,'--noinform','--disable-debugger','--script',str(driver)]
        env=dict(os.environ,PY4CL3_PYTHON=os.environ.get('PY4CL3_PYTHON',sys.executable),PYTHONPATH=str(ROOT))
        manifest={'command':command,'status':'RUNNING','source_sha256':{
            str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (driver,ROOT/'conformance/embedded_deadline_fixtures.py',
                      ROOT/'common-lisp/py4cl3.lisp',ROOT/'common-lisp/embedded-native.lisp')}}
        log=receipts/'driver.log'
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
        self.assertEqual(code,0,'Deadline failure: '+str(log))
        self.assertEqual([line for line in log.read_text().splitlines() if line.startswith('PASS ')],
            ['PASS hot-calls-without-timer-scheduling',
             'PASS expiry-unknown-no-replay-session-isolation',
             'PASS completed-and-error-deadlines-disarmed'])

    def test_owned_array_aliases(self):
        root=pathlib.Path(os.environ.get('PY4CL3_NATIVE_RECEIPTS',
                            tempfile.mkdtemp(prefix='py4cl3-alias-'))).resolve()
        receipts=root/'alias'
        receipts.mkdir(parents=True,exist_ok=False)
        sbcl=os.environ.get('SBCL') or shutil.which('sbcl')
        self.assertTrue(sbcl,'Install SBCL and put it on PATH, or set SBCL. No downloads are performed.')
        driver=ROOT/'conformance/embedded_alias_contract.lisp'
        command=[sbcl,'--noinform','--disable-debugger','--script',str(driver)]
        env=dict(os.environ,PY4CL3_PYTHON=os.environ.get('PY4CL3_PYTHON',sys.executable),PYTHONPATH=str(ROOT))
        manifest={'command':command,'status':'RUNNING','source_sha256':{
            str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (driver,ROOT/'conformance/embedded_alias_fixtures.py',
                      ROOT/'common-lisp/py4cl3.lisp',ROOT/'common-lisp/embedded-native.lisp')}}
        log=receipts/'driver.log'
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
        self.assertEqual(code,0,'Array ownership failure: '+str(log))
        self.assertEqual([line for line in log.read_text().splitlines() if line.startswith('PASS ')],
            ['PASS same-call-array-alias-and-retained-copy'])

    def test_exact_ascii_unicode_nul_and_surrogate_text(self):
        root=pathlib.Path(os.environ.get('PY4CL3_NATIVE_RECEIPTS',
                            tempfile.mkdtemp(prefix='py4cl3-alias-'))).resolve()
        receipts=root/'text'
        receipts.mkdir(parents=True,exist_ok=False)
        sbcl=os.environ.get('SBCL') or shutil.which('sbcl')
        self.assertTrue(sbcl,'Install SBCL and put it on PATH, or set SBCL. No downloads are performed.')
        driver=ROOT/'conformance/embedded_text_contract.lisp'
        command=[sbcl,'--noinform','--disable-debugger','--script',str(driver)]
        env=dict(os.environ,PY4CL3_PYTHON=os.environ.get('PY4CL3_PYTHON',sys.executable),PYTHONPATH=str(ROOT))
        manifest={'command':command,'status':'RUNNING','source_sha256':{
            str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (driver,ROOT/'conformance/embedded_text_fixture.py',
                      ROOT/'common-lisp/py4cl3.lisp',ROOT/'common-lisp/embedded-native.lisp')}}
        log=receipts/'driver.log'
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
        self.assertEqual(code,0,'Array ownership failure: '+str(log))
        self.assertEqual([line for line in log.read_text().splitlines() if line.startswith('PASS ')],
            ['PASS exact-ascii-unicode-nul-surrogate-and-recovery'])

    def test_owned_buffers_reuse_without_new_allocations(self):
        root=pathlib.Path(os.environ.get('PY4CL3_NATIVE_RECEIPTS',
                            tempfile.mkdtemp(prefix='py4cl3-alias-'))).resolve()
        receipts=root/'pool'
        receipts.mkdir(parents=True,exist_ok=False)
        sbcl=os.environ.get('SBCL') or shutil.which('sbcl')
        self.assertTrue(sbcl,'Install SBCL and put it on PATH, or set SBCL. No downloads are performed.')
        driver=ROOT/'conformance/embedded_pool_contract.lisp'
        command=[sbcl,'--noinform','--disable-debugger','--script',str(driver)]
        env=dict(os.environ,PY4CL3_PYTHON=os.environ.get('PY4CL3_PYTHON',sys.executable),PYTHONPATH=str(ROOT))
        manifest={'command':command,'status':'RUNNING','source_sha256':{
            str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (driver,ROOT/'conformance/embedded_alias_fixtures.py',
                      ROOT/'common-lisp/py4cl3.lisp',ROOT/'common-lisp/embedded-native.lisp')}}
        log=receipts/'driver.log'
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
        self.assertEqual(code,0,'Array ownership failure: '+str(log))
        self.assertEqual([line for line in log.read_text().splitlines() if line.startswith('PASS ')],
            ['PASS reuse-free-owned-buffer-with-updated-values'])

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

