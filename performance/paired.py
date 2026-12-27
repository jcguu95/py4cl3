"""Balanced randomized pairs of fresh CL processes; explicit existing sources only."""
import argparse, hashlib, json, os, pathlib, random, subprocess, sys, time


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--candidate', required=True)
    p.add_argument('--baseline', required=True)
    p.add_argument('--sbcl', required=True)
    p.add_argument('--python', required=True)
    p.add_argument('--baseline-root', required=True)
    p.add_argument('--dependency-root', required=True)
    p.add_argument('--output', required=True)
    p.add_argument('--pairs', type=int, default=30)
    p.add_argument('--operations', type=int, default=5000)
    p.add_argument('--cpus', default='')
    p.add_argument('--timeout', type=int, default=120)
    a = p.parse_args()
    if a.pairs <= 0 or a.pairs % 2:
        p.error('Positive even pair count is required for balanced AB/BA')
    repo = pathlib.Path(__file__).resolve().parent.parent
    out = pathlib.Path(a.output).resolve()
    out.mkdir(parents=True, exist_ok=False)
    cpus = {int(v) for v in a.cpus.split(',') if v}
    if cpus:
        if not cpus <= os.sched_getaffinity(0): p.error('Requested CPU affinity is unavailable')
        os.sched_setaffinity(0, cpus)
    env = dict(os.environ, PY4CL3_PYTHON=os.path.abspath(a.python), PYTHONPATH=str(repo),
               PY4CL3_BENCH_SCOPE='small', PY4CL3_BENCH_RECORD_LATENCIES='1', PY4CL3_BENCH_SAMPLES='1',
               PY4CL3_BENCH_SMALL_N=str(a.operations), PY4CL3_BENCH_SIZES='(1024)',
               PY4CL3_BENCH_BASELINES=str(pathlib.Path(a.baseline_root).resolve())+'/',
               PY4CL3_BENCH_DEPENDENCIES=str(pathlib.Path(a.dependency_root).resolve())+'/',
               PYTHONHASHSEED='0', OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1', MKL_NUM_THREADS='1',
               NUMEXPR_NUM_THREADS='1', TOKENIZERS_PARALLELISM='false', HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1')
    sources = ['performance/clock.lisp','performance/subject.lisp','performance/workloads.py','performance/paired.py','performance/analyze.py',
               'common-lisp/py4cl3.lisp','common-lisp/embedded-native.lisp','common-lisp/py4c.lisp','py4cl3/owner.py','py4cl3/owner_worker.py']
    hashes = {f:hashlib.sha256((repo/f).read_bytes()).hexdigest() for f in sources}
    orders = [[a.candidate,a.baseline] for _ in range(a.pairs//2)] + [[a.baseline,a.candidate] for _ in range(a.pairs//2)]
    random.Random(20261226).shuffle(orders)
    manifest = {'design':'balanced randomized AB/BA; both endpoints are fresh processes in each independent pair',
                'arguments':vars(a),'cpu_affinity':sorted(os.sched_getaffinity(0)),
                'python':sys.version,'started_at':time.time(),'source_sha256':hashes,
                'order':orders,'attempts':[],'pair_results':[]}
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2))
    any_failed = False
    for index, order in enumerate(orders):
        endpoints = {}
        print('START PAIR', index, order, flush=True)
        for backend in order:
            for f,expected in hashes.items():
                if hashlib.sha256((repo/f).read_bytes()).hexdigest()!=expected:
                    raise RuntimeError('Measured source changed during paired experiment: '+f)
            stem=f'round-{index}-{backend}'
            data=out/(stem+'.jsonl');log=out/(stem+'.log')
            if data.exists() or log.exists(): raise RuntimeError('Refusing to replay an existing attempt')
            taskenv=dict(env,PY4CL3_BENCH_BACKEND=backend,PY4CL3_BENCH_OUTPUT=str(data))
            start=time.time()
            with log.open('wb') as stream:
                process=subprocess.Popen([a.sbcl,'--noinform','--disable-debugger','--script',str(repo/'performance/subject.lisp')],
                    env=taskenv,cwd=repo,stdout=stream,stderr=subprocess.STDOUT)
                try:code=process.wait(timeout=a.timeout);status='completed'
                except subprocess.TimeoutExpired:
                    process.terminate()
                    try:process.wait(timeout=10)
                    except subprocess.TimeoutExpired:process.kill();process.wait()
                    code=process.returncode;status='UNKNOWN'
            attempt=dict(round=index,backend=backend,pid=process.pid,exit_code=code,status=status,
                         elapsed_s=time.time()-start,jsonl=data.name,log=log.name)
            manifest['attempts'].append(attempt)
            rows=[json.loads(line) for line in data.read_text().splitlines()] if data.exists() else []
            endpoints[backend]={r['workload']:r for r in rows if r.get('status')=='PASS' and 'operations'in r}
            good=code==0 and status=='completed' and set(endpoints[backend])=={'small-call','keyword-call','upstream-str'}
            any_failed |= not good
            (out/'manifest.json').write_text(json.dumps(manifest,indent=2))
            print('END',index,backend,code,status,round(attempt['elapsed_s'],3),flush=True)
        paired = {}
        for workload in sorted(set(endpoints.get(a.candidate,{})) & set(endpoints.get(a.baseline,{}))):
            c=endpoints[a.candidate][workload];b=endpoints[a.baseline][workload]
            if c['operations']!=b['operations'] or c['result']!=b['result']:
                raise RuntimeError('Mismatched operations or validated results in pair')
            paired[workload]=dict(candidate_us=c['wall_s']/c['operations']*1e6,
                                 baseline_us=b['wall_s']/b['operations']*1e6,
                                 speedup=b['wall_s']/c['wall_s'])
        manifest['pair_results'].append({'pair':index,'metrics':paired})
        (out/'manifest.json').write_text(json.dumps(manifest,indent=2))
        print('PAIR RESULTS',index,json.dumps(paired),flush=True)
    manifest['finished_at']=time.time();manifest['status']='FAIL' if any_failed else 'PASS'
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2))
    from analyze import analyze
    report=analyze([out],a.baseline,a.candidate,10000)
    report['ordering']='30 balanced randomized AB/BA independent pairs; common CPU affinity within each comparison'
    (out/'comparison.json').write_text(json.dumps(report,indent=2))
    sys.exit(1 if any_failed else 0)


if __name__=='__main__':main()
