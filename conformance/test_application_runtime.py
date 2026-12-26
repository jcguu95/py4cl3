"""Real backend regressions for the application bridge; standard library only."""
import json
import os
import pathlib
import subprocess
import tempfile
import unittest
from py4cl3.owner import Runtime

ROOT=pathlib.Path(__file__).resolve().parents[1]


class OwnerTests(unittest.TestCase):
    def test_retired_requests_never_reexecute(self):
        owner=Runtime()
        first={'sequence':1,'operation':'pid','arguments':[]}
        self.assertTrue(json.loads(owner.dispatch_json(json.dumps(first)))['ok'])
        with self.assertRaises(ValueError):owner.dispatch_json(json.dumps(first))
        self.assertEqual(owner.sequence,1)
    def test_python_exception_does_not_poison_next_request(self):
        owner=Runtime()
        bad=json.loads(owner.dispatch_json(json.dumps({'sequence':1,'operation':'import',
                        'arguments':[{'t':'str','v':'py4cl3_missing_test_module'}]})))
        self.assertEqual(bad['error'],'ModuleNotFoundError')
        self.assertTrue(json.loads(owner.dispatch_json(json.dumps({'sequence':2,'operation':'pid','arguments':[]})))['ok'])


class NativeBackendTests(unittest.TestCase):
    def test_long_lived_calls_errors_handles_and_mode_placement(self):
        sbcl=os.environ.get('SBCL')
        if not sbcl:self.skipTest('explicit trusted SBCL required')
        for mode,waiting in [('socket',None),('embedded',None),('shm','semaphore'),('shm','spin'),('shm','hybrid')]:
            with self.subTest(mode=mode,waiting=waiting),tempfile.TemporaryDirectory() as temp:
                file=pathlib.Path(temp)/'run.lisp'
                file.write_text('''(load "common-lisp/frontends.lisp")
(let* ((session (py:start-session :mode :MODE :waiting WAITING)) (sqrt nil) (pid nil))
  (py:using-session (session)
    (setf pid (py::rpc "pid") sqrt (py:attr (py:import "math") "sqrt"))
    (dotimes (i 300) (assert (= (py:call sqrt (* i i)) i)))
    (handler-case (progn (py:call sqrt -1) (error "missing Python failure"))
      (py:python-error (e) (assert (string= (py:error-type e) "ValueError"))))
    (assert (= (py:call sqrt 81) 9))
    (py:release sqrt)
    (handler-case (progn (py:call sqrt 1) (error "released handle accepted")) (py:released-handle () nil))
    (let ((other (py:start-session :mode :socket)))
      (unwind-protect
        (py:using-session (other)
          (handler-case (progn (py:call (py:import "math") sqrt) (error "foreign handle accepted")) (py:wrong-session () nil)))
        (py:close-session other))))
  (assert (if (eq :MODE :embedded) (= pid (sb-posix:getpid)) (/= pid (sb-posix:getpid))))
  (py:close-session session)
  (py:close-session session)
  (format t "BACKEND-PASS~%"))
'''.replace(':MODE',':'+mode).replace('WAITING',(':'+waiting) if waiting else 'nil'))
                result=subprocess.run([sbcl,'--script',str(file)],cwd=ROOT,capture_output=True,text=True,timeout=60)
                self.assertEqual(result.returncode,0,result.stderr[-8000:]);self.assertIn('BACKEND-PASS',result.stdout)
    def test_driver_failure_emits_valid_trace_and_preserves_cleanup(self):
        sbcl=os.environ.get('SBCL')
        if not sbcl:self.skipTest('explicit trusted SBCL required')
        request={'mode':'socket','waiting':'','fixtures':{},'form':'(error "intentional native error")'}
        result=subprocess.run([sbcl,'--script','common-lisp/scenario-driver.lisp'],cwd=ROOT,
                input=json.dumps(request),capture_output=True,text=True,timeout=40)
        self.assertEqual(result.returncode,0,result.stderr)
        reply=json.loads(result.stdout);self.assertEqual(reply['run'],'error');self.assertEqual(reply['cleanup'],'ok')
        self.assertTrue(reply['trace']);self.assertTrue(all(isinstance(pair,list) and len(pair)==2 for pair in reply['trace']))
        self.assertIn('intentional native error',reply['diagnostic'])


if __name__=='__main__':unittest.main()
