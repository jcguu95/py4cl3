"""Hostile regression contracts for real public runtimes.

These tests intentionally fail until the known limits are fixed. They do not
download dependencies, replace production behavior, skip failures, or use
wall-time thresholds. See docs/PERFORMANCE-REGRESSION-CONTRACTS.md.
"""
import ctypes
import hashlib
import json
import math
import os
import pathlib
import resource
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid

ROOT = pathlib.Path(__file__).resolve().parents[1]
PROFILES = ('socket', 'embedded', 'shm-sem', 'shm-spin', 'shm-hybrid')
DRIVER = ROOT / 'conformance/performance_regression_driver.lisp'


class PerformanceRegressionContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.receipts = pathlib.Path(os.environ.get('PY4CL3_HOSTILE_RECEIPTS',
                              tempfile.mkdtemp(prefix='py4cl3-hostile-'))).resolve()
        cls.receipts.mkdir(parents=True, exist_ok=True)
        cls.python = os.environ.get('PY4CL3_PYTHON', sys.executable)
        cls.sbcl = os.environ.get('SBCL') or shutil.which('sbcl')
        if not cls.sbcl:
            raise RuntimeError('Install SBCL and put it on PATH, or set SBCL to its executable. No download is attempted.')
        paths = [pathlib.Path(__file__), DRIVER, ROOT/'conformance/performance_socket_worker.py',
                 ROOT/'common-lisp/py4cl3.lisp', ROOT/'common-lisp/py4c.lisp',
                 ROOT/'py4cl3/owner.py', ROOT/'py4cl3/owner_worker.py', ROOT/'conformance/performance_sleep_observer.c']
        (cls.receipts/'source-manifest.json').write_text(json.dumps({
            'source_sha256': {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},
            'profiles': PROFILES, 'python': cls.python, 'sbcl': cls.sbcl,
            'policy': 'real production; no replay; no downloads; desired behavior, visible failures'
        }, indent=2))

    def cl_case(self, case, profile):
        stem = case+'-'+profile+'-'+uuid.uuid4().hex[:8]
        output = self.receipts/(stem+'.jsonl')
        log = self.receipts/(stem+'.log')
        command = [self.sbcl]
        if case == 'input-million':
            command += ['--dynamic-space-size','512']
        command += ['--noinform', '--disable-debugger', '--script', str(DRIVER)]
        env = dict(os.environ, PY4CL3_HOSTILE_CASE=case, PY4CL3_HOSTILE_PROFILE=profile,
                   PY4CL3_HOSTILE_OUTPUT=str(output), PY4CL3_PYTHON=self.python,
                   PYTHONPATH=str(ROOT))
        sleep_output = self.receipts/(stem+'-native-sleeps.jsonl')
        if case == 'wait':
            compiler = os.environ.get('CC') or shutil.which('cc') or shutil.which('gcc')
            self.assertTrue(compiler, 'Install a C compiler on PATH; the test compiles only its own observer, never downloads.')
            observer = self.receipts/'sleep-observer.so'
            if not observer.exists():
                subprocess.run([compiler,'-shared','-fPIC',str(ROOT/'conformance/performance_sleep_observer.c'),
                                '-ldl','-o',str(observer)],check=True,timeout=30)
            env['LD_PRELOAD'] = str(observer)
            env['PY4CL3_HOSTILE_SLEEP_OBSERVATIONS'] = str(sleep_output)
        with log.open('wb') as stream:
            # The owned heap-stress process must not leave a large core dump.
            def no_core_dump():
                resource.setrlimit(resource.RLIMIT_CORE,(0,0))
            process = subprocess.Popen(command, cwd=ROOT, env=env, stdout=stream, stderr=subprocess.STDOUT,
                                       preexec_fn=no_core_dump if case=='input-million' else None)
            attempt = {'case': case, 'profile': profile, 'pid': process.pid, 'command': command,
                       'output': output.name, 'log': log.name, 'status': 'RUNNING'}
            receipt = self.receipts/(stem+'-attempt.json')
            receipt.write_text(json.dumps(attempt, indent=2))
            try:
                code = process.wait(timeout=30 if case=='input-million' else 180)
            except subprocess.TimeoutExpired:
                attempt['status'] = 'UNKNOWN'
                receipt.write_text(json.dumps(attempt, indent=2))
                self.fail('UNKNOWN: owned process '+str(process.pid)+' retained; no replay; '+str(receipt))
            attempt.update(status='EXITED', exit_code=code)
            receipt.write_text(json.dumps(attempt, indent=2))
        rows = [json.loads(line) for line in output.read_text().splitlines()] if output.exists() else []
        self.assertEqual(code, 0, 'Driver failed; receipts: '+str(receipt)+'; '+str(rows[-1:]))
        self.assertTrue(rows, 'Driver emitted no observations: '+str(log))
        return rows, (sleep_output.read_text() if case == 'wait' and sleep_output.exists() else log.read_text())

    def test_arrays_materialize_across_profiles_and_old_node_boundary(self):
        for profile in PROFILES:
            with self.subTest(profile=profile):
                rows, _ = self.cl_case('array', profile)
                self.assertEqual(len(rows), 24)
                for row in rows:
                    with self.subTest(profile=profile, dtype=row.get('dtype'),
                                      elements=row.get('elements'), strided=row.get('strided')):
                        self.assertEqual(row['status'], 'PASS', str(row))

    def test_two_million_element_float32_inputs_fit_bounded_embedded_heap(self):
        rows, _ = self.cl_case('input-million','embedded')
        self.assertEqual(rows[0]['status'],'PASS')
        self.assertEqual(rows[0]['result'],4000000)
        self.assertEqual(rows[0]['raw-input-bytes'],8000000)

    def test_socket_reads_scale_with_frames_and_chunks_not_bytes(self):
        counts_file = self.receipts/('socket-counts-'+uuid.uuid4().hex+'.json')
        log = self.receipts/(counts_file.stem+'.log')
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        command = [self.python, str(ROOT/'conformance/performance_socket_worker.py'), str(counts_file)]
        with log.open('wb') as worker_stderr:
            process = subprocess.Popen(command, cwd=ROOT, env=env, stdout=subprocess.PIPE,
                                       stderr=worker_stderr, text=True)
        pid_receipt = self.receipts/(counts_file.stem+'-attempt.json')
        pid_receipt.write_text(json.dumps({'pid':process.pid,'command':command,'status':'RUNNING'},indent=2))
        frames = 0
        try:
            port = int(process.stdout.readline())
            with socket.create_connection(('127.0.0.1',port),timeout=10) as connection:
                stream = connection.makefile('rb')
                for sequence, padding in enumerate([201]*16+[2048,8192],1):
                    request = {'sequence':sequence,'operation':'pid','arguments':[],
                               'padding':'x'*padding}
                    connection.sendall(json.dumps(request).encode()+b'\n')
                    reply = json.loads(stream.readline())
                    self.assertEqual(reply['sequence'],sequence)
                    self.assertTrue(reply['ok'])
                    self.assertGreater(int(reply['value']['v']),0)
                    frames += 1
                connection.sendall(json.dumps({'sequence':frames+1,'operation':'close','arguments':[]}).encode()+b'\n')
                reply = json.loads(stream.readline())
                self.assertTrue(reply['ok'])
                frames += 1
                stream.close()
            process.wait(timeout=10)
        except Exception as e:
            pid_receipt.write_text(json.dumps({'pid':process.pid,'status':'UNKNOWN',
                                             'error':repr(e),'command':command},indent=2))
            self.fail('Socket attempt UNKNOWN, no replay: '+str(pid_receipt))
        finally:
            process.stdout.close()
        self.assertEqual(process.returncode,0,str(log))
        observed = json.loads(counts_file.read_text())
        pid_receipt.write_text(json.dumps({'pid':process.pid,'status':'EXITED','exit_code':process.returncode,
                                         'command':command},indent=2))
        # Generous chunk budget: two reads per frame plus one per 4 KiB received.
        budget = 2*frames+math.ceil(observed['bytes_read']/4096)
        self.assertLessEqual(observed['socket_readinto_calls'],budget,
            'Byte-wise recv amplification: '+str(observed)+', budget='+str(budget))

    def test_python_semaphore_notifications_do_not_poll_with_fixed_sleep(self):
        from py4cl3 import owner_worker
        libc = ctypes.CDLL(None,use_errno=True)
        libc.sem_open.restype = ctypes.c_void_p
        libc.sem_open.argtypes = [ctypes.c_char_p,ctypes.c_int,ctypes.c_uint,ctypes.c_uint]
        libc.sem_close.argtypes = [ctypes.c_void_p]
        libc.sem_unlink.argtypes = [ctypes.c_char_p]
        for profile in ('shm-sem','shm-hybrid'):
            with self.subTest(profile=profile):
                base = '/py4cl3-hostile-'+uuid.uuid4().hex
                names = [(base+x).encode() for x in ('-request','-reply')]
                handles=[]; sem=None; sleeper=owner_worker.time.sleep; sleeps=[]
                try:
                    for name in names:
                        handle=libc.sem_open(name,os.O_CREAT|os.O_EXCL,0o600,0)
                        self.assertNotIn(handle,(None,ctypes.c_void_p(-1).value))
                        handles.append(handle)
                    sem=owner_worker.Semaphores(base)
                    def observed_sleep(seconds):
                        sleeps.append(seconds)
                        return sleeper(seconds)
                    owner_worker.time.sleep=observed_sleep
                    def notify():
                        threading.Event().wait(.01)
                        sem.post(0)
                    thread=threading.Thread(target=notify)
                    thread.start()
                    sem.wait(0,time.monotonic()+2)
                    thread.join(timeout=2)
                    self.assertFalse(thread.is_alive())
                    with self.assertRaises(TimeoutError):
                        sem.wait(1,time.monotonic()+.01)
                finally:
                    owner_worker.time.sleep=sleeper
                    if sem:sem.close()
                    for handle in handles:libc.sem_close(handle)
                    for name in names:libc.sem_unlink(name)
                (self.receipts/('semaphore-'+profile+'.json')).write_text(json.dumps({'sleep_seconds':sleeps,'profile':profile},indent=2))
                self.assertEqual([s for s in sleeps if s>0],[],
                    'Production wait used fixed positive polling sleeps: '+str(sleeps))

    def test_cl_semaphore_notifications_do_not_poll_with_fixed_sleep(self):
        for profile in ('shm-sem','shm-hybrid'):
            with self.subTest(profile=profile):
                rows, log = self.cl_case('wait',profile)
                self.assertEqual(rows[0]['status'],'PASS')
                observed = [json.loads(line) for line in log.splitlines()]
                own = [row for row in observed if row['pid']==rows[0]['pid']]
                self.assertTrue(any(row['phase']=='probe' for row in own),
                                'Native observer did not see its probe; cannot validate wait behavior.')
                positive = [row for row in own if row['phase']=='production' and (row['seconds']>0 or row['nanos']>0)]
                self.assertEqual(positive,[],'Observed production CL polling sleeps: '+str(positive))

    def test_trace_retention_is_bounded_and_reachable_handles_survive_gc(self):
        for profile in PROFILES:
            with self.subTest(profile=profile):
                rows, _ = self.cl_case('trace',profile)
                self.assertEqual(rows[0]['reachable-handle-result'],42)
                self.assertLessEqual(rows[0]['entries'],256,
                    'Default retained trace budget is 256 entries, independent of lifetime requests: '+str(rows[0]))

    def test_closed_embedded_sessions_leave_no_runtime_registry_entries(self):
        rows, _ = self.cl_case('registry','embedded')
        self.assertEqual(rows[0]['after'],rows[0]['before'],
                         'Closed Runtime objects remain registered: '+str(rows[0]))


if __name__ == '__main__':
    unittest.main()

