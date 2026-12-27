"""Run isolated bridge processes and preserve every attempt. Never downloads."""
import argparse, os, pathlib, subprocess, random, json, time, hashlib, sys, statistics

def main():
    p = argparse.ArgumentParser()
    p.add_argument('--sbcl', required=True)
    p.add_argument('--python', default=sys.executable)
    p.add_argument('--backends', nargs='+', default=['socket','embedded','shm-sem','shm-spin','shm-hybrid'])
    p.add_argument('--baseline-root')
    p.add_argument('--dependency-root')
    p.add_argument('--output', required=True)
    p.add_argument('--rounds', type=int, default=3)
    p.add_argument('--samples', type=int, default=10)
    p.add_argument('--small-n', type=int, default=1000)
    p.add_argument('--sizes', default='1024,16384,131072')
    p.add_argument('--timeout', type=int, default=1200)
    a = p.parse_args()
    repo = pathlib.Path(__file__).resolve().parent.parent
    out = pathlib.Path(a.output).resolve()
    out.mkdir(parents=True, exist_ok=False)
    if any(x.startswith('py4cl2') for x in a.backends) and not (a.baseline_root and a.dependency_root):
        p.error('Baseline source and authorized dependency paths are required')
    env = dict(os.environ, PY4CL3_PYTHON=os.path.abspath(a.python),
        PYTHONPATH=str(repo), PYTHONHASHSEED='0', OPENBLAS_NUM_THREADS='1',
        MKL_NUM_THREADS='1', OMP_NUM_THREADS='1', NUMEXPR_NUM_THREADS='1',
        TOKENIZERS_PARALLELISM='false', HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1',
        PY4CL3_BENCH_SAMPLES=str(a.samples), PY4CL3_BENCH_SMALL_N=str(a.small_n),
        PY4CL3_BENCH_SIZES='('+a.sizes.replace(',', ' ')+')')
    if a.baseline_root: env['PY4CL3_BENCH_BASELINES']=str(pathlib.Path(a.baseline_root).resolve())+'/'
    if a.dependency_root: env['PY4CL3_BENCH_DEPENDENCIES']=str(pathlib.Path(a.dependency_root).resolve())+'/'
    manifest = {'arguments': vars(a), 'python': sys.version, 'cpu_count': os.cpu_count(),
        'source_sha256': {str(f.relative_to(repo)): hashlib.sha256(f.read_bytes()).hexdigest()
            for f in sorted(repo.rglob('*')) if f.is_file() and f.suffix in ('.py','.lisp') and '.git' not in f.parts and '__pycache__' not in f.parts},
        'started_at': time.time(), 'order': [], 'attempts': []}
    rng = random.Random(20261226)
    for r in range(a.rounds):
        backends = list(a.backends); rng.shuffle(backends)
        manifest['order'].append(backends)
        for backend in backends:
            stem = f'round-{r}-{backend}'
            data = out/(stem+'.jsonl'); log = out/(stem+'.log')
            if data.exists() or log.exists(): raise RuntimeError('Refusing to replay an existing attempt')
            taskenv = dict(env, PY4CL3_BENCH_BACKEND=backend, PY4CL3_BENCH_OUTPUT=str(data))
            start = time.time()
            print('START', stem, flush=True)
            with log.open('wb') as stream:
                process = subprocess.Popen([a.sbcl, '--noinform', '--disable-debugger', '--script',
                    str(repo/'performance/subject.lisp')], env=taskenv, cwd=repo, stdout=stream, stderr=subprocess.STDOUT)
                try: code=process.wait(timeout=a.timeout); status='completed'
                except subprocess.TimeoutExpired:
                    # Only terminate this owned CL process. Preserve its worker/mapping state.
                    process.terminate()
                    try: process.wait(timeout=10)
                    except subprocess.TimeoutExpired: process.kill();process.wait()
                    code=process.returncode;status='UNKNOWN'
            attempt={'round':r,'backend':backend,'pid':process.pid,'exit_code':code,'status':status,
                     'elapsed_s':time.time()-start,'jsonl':data.name,'log':log.name}
            manifest['attempts'].append(attempt)
            (out/'manifest.json').write_text(json.dumps(manifest,indent=2))
            print('END', stem, code, status, attempt['elapsed_s'], flush=True)
    summarize(out)
    report=json.loads((out/'summary.json').read_text())
    if report['failures'] or report['attempt_failures']: sys.exit(1)

def summarize(out):
    rows=[]
    for f in sorted(out.glob('round-*.jsonl')):
        sample_index=None
        for line in f.read_text().splitlines():
            row=json.loads(line); row['attempt']=f.stem
            if row.get('workload') == 'sample': sample_index=row['index']
            row['sample_index']=sample_index
            rows.append(row)
    groups={}
    for row in rows:
        if row.get('status')=='PASS' and 'operations' in row:
            groups.setdefault((row['backend'],row['workload']),[]).append(row)
    result=[]
    for (backend,workload),rs in sorted(groups.items()):
        result.append({'backend':backend,'workload':workload,'samples':len(rs),
            'independent_sessions':len({r['attempt'] for r in rs}),
            'median_us_per_op':statistics.median(r['wall_s']/r['operations']*1e6 for r in rs),
            'mean_us_per_op':statistics.mean(r['wall_s']/r['operations']*1e6 for r in rs),
            'median_p50_us':statistics.median(r['p50_s']*1e6 for r in rs),
            'median_p95_us':statistics.median(r['p95_s']*1e6 for r in rs),
            'median_cpu_us_per_op':statistics.median(r['cpu_s']/r['operations']*1e6 for r in rs),
            'median_p99_us':statistics.median(r['p99_s']*1e6 for r in rs),
            'max_rss_bytes':max(r['rss_bytes'] for r in rs)})
    failures=[r for r in rows if r.get('status') in ('ERROR','UNKNOWN')]
    manifest=json.loads((out/'manifest.json').read_text())
    attempts=manifest['attempts']
    attempt_failures=[a for a in attempts if a.get('exit_code') != 0 or a.get('status') != 'completed' or not (out/a['jsonl']).exists()]
    (out/'summary.json').write_text(json.dumps({'measurements':result,'failures':failures,'attempt_failures':attempt_failures},indent=2))
    print('SUMMARY',len(result),'groups',len(failures),'failures',flush=True)

if __name__=='__main__': main()

