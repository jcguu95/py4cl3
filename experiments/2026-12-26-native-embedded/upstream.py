import os,json,pathlib,subprocess,time,hashlib
root=pathlib.Path('publish').resolve();out=pathlib.Path('receipts/performance/native-upstream-001').resolve();out.mkdir(exist_ok=False)
files=['common-lisp/py4cl3.lisp','common-lisp/embedded-native.lisp','common-lisp/py4c.lisp','performance/upstream.lisp']
hashes={f:hashlib.sha256((root/f).read_bytes()).hexdigest() for f in files}
manifest={'source_commit':subprocess.check_output(['git','-C',str(root),'rev-parse','HEAD']).decode().strip(),'source_sha256':hashes,'rounds':3,'samples_per_array_variant':3,'array_n':1000000,'string_calls':10000,'attempts':[]}
orders=[['embedded','py4cl2-cffi','py4cl2-cffi-gil'],['py4cl2-cffi','py4cl2-cffi-gil','embedded'],['py4cl2-cffi-gil','embedded','py4cl2-cffi']];manifest['order']=orders
for round,order in enumerate(orders):
 for backend in order:
  for f,h in hashes.items():assert hashlib.sha256((root/f).read_bytes()).hexdigest()==h
  stem=f'round-{round}-{backend}';data=out/(stem+'.jsonl');log=out/(stem+'.log')
  env=dict(os.environ,PY4CL3_BENCH_BACKEND=backend,PY4CL3_BENCH_OUTPUT=str(data),PY4CL3_UPSTREAM_CALLS='10000',PY4CL3_UPSTREAM_ARRAY_N='1000000',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',MKL_NUM_THREADS='1',NUMEXPR_NUM_THREADS='1')
  cmd=[env['SBCL'],'--noinform','--disable-debugger','--script','performance/upstream.lisp']
  with log.open('wb') as stream:
   p=subprocess.Popen(cmd,cwd=root,env=env,stdout=stream,stderr=subprocess.STDOUT);start=time.monotonic()
   a={'round':round,'backend':backend,'pid':p.pid,'command':cmd,'data':data.name,'log':log.name};manifest['attempts'].append(a);(out/'manifest.json').write_text(json.dumps(manifest,indent=2))
   try:a['exit_code']=p.wait(timeout=120);a['status']='EXITED'
   except subprocess.TimeoutExpired:a['status']='UNKNOWN';(out/'manifest.json').write_text(json.dumps(manifest,indent=2));raise
   a['elapsed_s']=time.monotonic()-start
  rows=[json.loads(l) for l in data.read_text().splitlines()]
  a['array_results']=[r for r in rows if r['workload'].startswith('upstream/numpy-add-sum')]
  print(stem,a['exit_code'],[(r['status'],r.get('wall_s'),r.get('result')) for r in a['array_results']],flush=True)
  (out/'manifest.json').write_text(json.dumps(manifest,indent=2))
