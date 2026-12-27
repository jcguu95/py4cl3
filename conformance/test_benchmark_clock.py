"""A real monotonic clock with bounded allocation and independent thread storage."""
import hashlib,json,os,pathlib,shutil,subprocess,tempfile,unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
class BenchmarkClockAcceptance(unittest.TestCase):
    def test_low_allocation_monotonic_reentrant_clock(self):
        out=pathlib.Path(os.environ.get('PY4CL3_CLOCK_RECEIPTS',tempfile.mkdtemp(prefix='py4cl3-clock-'))).resolve()
        out.mkdir(parents=True,exist_ok=True)
        self.assertFalse((out/'attempt.json').exists(),'Refusing to replay an existing clock attempt.')
        sbcl=os.environ.get('SBCL') or shutil.which('sbcl')
        self.assertTrue(sbcl,'Install SBCL or set SBCL. No downloads are performed.')
        driver=ROOT/'conformance/benchmark_clock_contract.lisp'
        command=[sbcl,'--noinform','--disable-debugger','--script',str(driver)]
        record={'command':command,'status':'RUNNING','source_sha256':{
            str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (driver,ROOT/'performance/clock.lisp',ROOT/'performance/subject.lisp')}}
        with (out/'driver.log').open('wb') as stream:
            process=subprocess.Popen(command,cwd=ROOT,stdout=stream,stderr=subprocess.STDOUT)
            record['pid']=process.pid;(out/'attempt.json').write_text(json.dumps(record,indent=2))
            try:code=process.wait(timeout=30)
            except subprocess.TimeoutExpired:
                record['status']='UNKNOWN';(out/'attempt.json').write_text(json.dumps(record,indent=2))
                self.fail('UNKNOWN clock process retained, no replay: '+str(out))
        record.update(status='EXITED',exit_code=code);(out/'attempt.json').write_text(json.dumps(record,indent=2))
        self.assertEqual(code,0,'Clock contract failure: '+str(out/'driver.log'))
        text=(out/'driver.log').read_text()
        for marker in ('PASS clock-allocation','PASS monotonic-nanoseconds','PASS concurrent-stack-local-clocks'):
            self.assertIn(marker,text)

if __name__=='__main__':unittest.main()
