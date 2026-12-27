"""Balanced fresh-process NumPy comparisons; existing tools, no downloads/replay."""
import argparse,hashlib,json,os,pathlib,random,subprocess,sys

def main():
 p=argparse.ArgumentParser()
 p.add_argument('--baseline',choices=['py4cl2-cffi','py4cl2-cffi-gil'],required=True)
 for name in ['sbcl','python','baseline-root','dependency-root','output']:p.add_argument('--'+name,required=True)
 p.add_argument('--pairs',type=int,default=30);p.add_argument('--cpus',default='');p.add_argument('--timeout',type=int,default=120)
 a=p.parse_args()
 if a.pairs<=0 or a.pairs%2:p.error('Use a positive even number of pairs.')
 root=pathlib.Path(__file__).resolve().parent.parent;out=pathlib.Path(a.output).resolve()
 cpus={int(s) for s in a.cpus.split(',') if s}
 if cpus:
  if not cpus<=os.sched_getaffinity(0):p.error('CPU affinity is unavailable.')
  os.sched_setaffinity(0,cpus)
 out.mkdir(parents=True,exist_ok=False)
 sources=['performance/clock.lisp','performance/upstream-steady.lisp','performance/upstream.lisp','performance/paired_numpy.py','performance/analyze.py','common-lisp/py4cl3.lisp','common-lisp/embedded-native.lisp','common-lisp/py4c.lisp']
 hashes={f:hashlib.sha256((root/f).read_bytes()).hexdigest() for f in sources}
 orders=[['embedded',a.baseline] for _ in range(a.pairs//2)]+[[a.baseline,'embedded'] for _ in range(a.pairs//2)];random.Random(20261226).shuffle(orders)
 m={'source_commit':subprocess.check_output(['git','-C',str(root),'rev-parse','HEAD']).decode().strip(),'source_sha256':hashes,'arguments':vars(a),'order':orders,'attempts':[],'warmups':3,'operations_per_variant':30,'array_n':1000000,'cpu_affinity':sorted(os.sched_getaffinity(0))}
 env=dict(os.environ,PY4CL3_PYTHON=os.path.abspath(a.python),PYTHONPATH=str(root),PY4CL3_BENCH_BASELINES=str(pathlib.Path(a.baseline_root).resolve())+'/',PY4CL3_BENCH_DEPENDENCIES=str(pathlib.Path(a.dependency_root).resolve())+'/',PY4CL3_UPSTREAM_CALLS='10000',PY4CL3_UPSTREAM_ARRAY_N='1000000',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',MKL_NUM_THREADS='1',NUMEXPR_NUM_THREADS='1',PYTHONHASHSEED='0')
 derived=out/'analysis-input';derived.mkdir()
 for i,order in enumerate(orders):
  for backend in order:
   if any(hashlib.sha256((root/f).read_bytes()).hexdigest()!=h for f,h in hashes.items()):raise RuntimeError('Measured source changed.')
   stem=f'round-{i}-{backend}';data=out/(stem+'.jsonl');log=out/(stem+'.log')
   cmd=[a.sbcl,'--noinform','--disable-debugger','--script',str(root/'performance/upstream-steady.lisp')]
   with log.open('wb') as stream:
    process=subprocess.Popen(cmd,cwd=root,env=dict(env,PY4CL3_BENCH_BACKEND=backend,PY4CL3_BENCH_OUTPUT=str(data)),stdout=stream,stderr=subprocess.STDOUT)
    attempt={'round':i,'backend':backend,'pid':process.pid,'command':cmd,'jsonl':data.name,'log':log.name,'status':'RUNNING'};m['attempts'].append(attempt);(out/'manifest.json').write_text(json.dumps(m,indent=2))
    try:attempt.update(exit_code=process.wait(timeout=a.timeout),status='completed')
    except subprocess.TimeoutExpired:
     attempt['status']='UNKNOWN';(out/'manifest.json').write_text(json.dumps(m,indent=2));raise RuntimeError('UNKNOWN process retained; do not replay.')
   rows=[json.loads(s) for s in data.read_text().splitlines()]
   arrays=[r for r in rows if r['workload'].startswith('upstream/numpy-add-sum/')]
   if attempt['exit_code']!=0 or len(arrays)!=2 or any(r['status']!='PASS' or r['operations']!=30 or float(r['result'].replace('d','e'))!=4000000 for r in arrays):raise RuntimeError('Incorrect or incomplete NumPy result: '+stem)
   for r in arrays:r.update(original_result=r['result'],result='4000000')
   (derived/data.name).write_text(''.join(json.dumps(r)+'\n' for r in arrays))
   (out/'manifest.json').write_text(json.dumps(m,indent=2));print(stem,[(r['workload'],r['wall_s']/30*1000) for r in arrays],flush=True)
 (derived/'manifest.json').write_text(json.dumps(m,indent=2))
 import analyze
 analyze.METRICS={k:v for k,v in analyze.METRICS.items() if k in ('wall_s_per_op','cpu_s_per_op')}
 report=analyze.analyze([derived],a.baseline,'embedded',10000)
 report['method']='30 verified timed operations per variant after3verified warmups; balanced randomized fresh-process pairs. p99 not measured. Raw float-result formatting preserved; numeric4M equivalence validated before canonical analysis formatting.'
 (out/'comparison.json').write_text(json.dumps(report,indent=2))
 m['status']='PASS';(out/'manifest.json').write_text(json.dumps(m,indent=2))

if __name__=='__main__':main()
