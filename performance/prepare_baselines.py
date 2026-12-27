"""Prepare pinned benchmark sources as data; never install, compile, or load them."""
import argparse, hashlib, io, json, os, platform, re, shlex, shutil, subprocess, sys, tarfile
from pathlib import Path, PurePosixPath
import urllib.parse, urllib.request

HOSTS = {'beta.quicklisp.org', 'api.github.com', 'codeload.github.com', 'github.com'}
ACTIONS = ['Download the 20 listed source archives, verify exact size and SHA-256.',
           'Extract regular files as non-executable data into a new directory.',
           'Use matching existing Python headers or a supplied verified header archive.',
           'Generate local environment, ASDF registry and project-authored tool shims.',
           'Do not install packages, compile, load ASDF systems, or run benchmarks.']

def canonical(value): return json.dumps(value, sort_keys=True, separators=(',', ':')).encode()
def check_url(url):
    p = urllib.parse.urlparse(url)
    if p.scheme != 'https' or p.hostname not in HOSTS or p.port not in (None, 443) or p.username or p.password:
        raise ValueError('Undeclared HTTPS publisher or credentials in URL')
class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)
def lock_data(path):
    value = json.loads(path.read_text())
    if value.get('schema') != 1 or len(value.get('artifacts', [])) != 20:
        raise ValueError('Expected 18 dependency archives and two baselines')
    names = set()
    for a in value['artifacts']:
        if not re.fullmatch(r'[A-Za-z0-9_-]+', a['name']) or a['name'] in names:
            raise ValueError('Invalid artifact name')
        names.add(a['name']); check_url(a['url'])
        if a['kind'] not in ('dependency', 'baseline') or not re.fullmatch('[0-9a-f]{64}', a['sha256']):
            raise ValueError('Invalid kind or digest')
        if not 0 < a['size'] < 32*1024*1024: raise ValueError('Invalid archive size')
    return value
def data(a, cache):
    choices = [] if cache is None else [cache/(a['name']+'.tgz'), cache/(a['name']+'.tar.gz'),
                                       cache/'dependencies'/(a['name']+'.tgz')]
    hit = next((p for p in choices if p.is_file()), None)
    if hit:
        if hit.stat().st_size != a['size']: raise ValueError('Cache size mismatch: '+a['name'])
        blob = hit.read_bytes()
    else:
        request = urllib.request.Request(a['url'], headers={'User-Agent':'py4cl3-explicit-source-preparation'})
        with urllib.request.build_opener(Redirect()).open(request, timeout=60) as response:
            check_url(response.geturl()); blob = response.read(a['size']+1)
    if len(blob) != a['size'] or hashlib.sha256(blob).hexdigest() != a['sha256']:
        raise ValueError('Archive verification failed: '+a['name'])
    return blob, 'verified-cache' if hit else 'declared-download'
def extract(blob, dest, headers=False):
    dest.mkdir(parents=True, exist_ok=False); total=0; count=0; skipped=0; prefix=None
    with tarfile.open(fileobj=io.BytesIO(blob), mode='r:gz') as archive:
        for m in archive:
            parts = PurePosixPath(m.name).parts
            if not parts or PurePosixPath(m.name).is_absolute() or '..' in parts:
                raise ValueError('Unsafe archive member')
            if prefix is None: prefix=parts[0]
            if parts[0] != prefix: raise ValueError('Multiple archive roots')
            parts=parts[1:]
            if headers:
                if not parts or parts[0] != 'Include': continue
                parts=parts[1:]
            if not parts or m.isdir(): continue
            if not m.isfile(): skipped+=1; continue
            count+=1; total+=m.size
            if count>100000 or total>512*1024*1024 or m.size<0:
                raise ValueError('Extraction budget exceeded')
            out=dest.joinpath(*parts)
            if out.exists(): raise ValueError('Duplicate archive output')
            out.parent.mkdir(parents=True, exist_ok=True)
            with out.open('xb') as stream: shutil.copyfileobj(archive.extractfile(m), stream)
            out.chmod(0o600)
    return {'files':count,'bytes':total,'skipped_nonregular':skipped}
def tool(value, name):
    result=shutil.which(value)
    if result is None: raise ValueError('Install '+name+' and put it in PATH, or pass its existing path')
    return Path(os.path.abspath(result))
def native_compiler(value):
    chosen = tool(value, 'GCC')
    def native(path):
        target = path.resolve()
        if target.name in ('ccache', 'sccache'):
            return False
        try:
            with target.open('rb') as stream:
                return stream.read(4) == b'\x7fELF'
        except OSError:
            return False
    if native(chosen):
        return chosen
    # Upstream invokes the name gcc. Wrapping ccache under that same name can
    # recurse through our generated PATH; select an existing native compiler.
    for directory in os.environ.get('PATH', '').split(os.pathsep):
        candidate = Path(directory or '.') / 'gcc'
        if candidate.is_file() and os.access(candidate, os.X_OK) and native(candidate):
            return Path(os.path.abspath(candidate))
    raise ValueError('Pass --gcc with an existing native GCC executable; compiler-cache wrappers are not supported')

def safe_path(path):
    # Pinned upstream uses whitespace-splitting configuration and unquoted executable names.
    # Quote all generated shell code, and reject names upstream cannot safely represent.
    if any(not (c.isalnum() or c in '/._+-') for c in str(path)):
        raise ValueError('Pinned upstream requires paths without whitespace or shell punctuation')
def config(python):
    script=("import sys,sysconfig,json; print(json.dumps({'version':sys.version.split()[0],"
            "'include':sysconfig.get_config_var('INCLUDEPY'),'libdir':sysconfig.get_config_var('LIBDIR'),"
            "'library':sysconfig.get_config_var('LDLIBRARY')}))")
    return json.loads(subprocess.check_output([str(python),'-I','-c',script],text=True))
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--lock',type=Path,default=Path(__file__).with_name('baseline-sources.json'))
    mode=p.add_mutually_exclusive_group(required=True);mode.add_argument('--plan',action='store_true');mode.add_argument('--prepare',action='store_true')
    p.add_argument('--approve');p.add_argument('--dest',type=Path);p.add_argument('--python',default=sys.executable)
    p.add_argument('--sbcl',default='sbcl');p.add_argument('--gcc',default='gcc');p.add_argument('--headers')
    p.add_argument('--header-archive',type=Path);p.add_argument('--pyconfig',type=Path);p.add_argument('--libpython',type=Path)
    p.add_argument('--cache',type=Path);a=p.parse_args();lock=lock_data(a.lock)
    plan={'lock':lock,'actions':ACTIONS,'download_bytes':sum(x['size'] for x in lock['artifacts']),
          'requires':'existing Python 3.9.25, SBCL, GCC, matching libpython and development headers',
          'header_download':'manual only; a supplied official archive is checked against the declared SHA-256'}
    digest=hashlib.sha256(canonical(plan)).hexdigest()
    if a.plan: print(json.dumps(dict(plan,approval_digest=digest),indent=2));return
    # Check consent before probing executables, creating directories, or any other effect.
    if a.approve != digest: p.error('Approval digest does not match --plan; no preparation performed')
    if a.dest is None: p.error('--dest must name a new directory')
    dest=Path(os.path.abspath(a.dest))
    if dest.exists(): p.error('Destination exists; refusing to modify existing preparation')
    safe_path(dest)
    python=tool(a.python,'Python');sbcl=tool(a.sbcl,'SBCL');gcc=native_compiler(a.gcc);safe_path(python)
    c=config(python)
    if c['version'] != lock['python_version']: p.error('Locked reproduction requires Python '+lock['python_version'])
    if platform.system()!='Linux' or platform.machine() not in ('x86_64','AMD64'):
        p.error('Locked reproduction targets Linux x86_64; review dependencies manually elsewhere')
    library=a.libpython
    if library is None:
        base=Path(c['libdir'])/c['library'];library=next((f for f in (base,Path(str(base)+'.1.0')) if f.is_file()),None)
    if library is None or not library.is_file(): p.error('Matching existing libpython missing; pass --libpython')
    library=Path(os.path.abspath(library));safe_path(library)
    headers=Path(os.path.abspath(a.headers or c['include']));header_blob=None;pyconfig=None
    if a.header_archive:
        header_blob=a.header_archive.read_bytes()
        if hashlib.sha256(header_blob).hexdigest()!=lock['manual_headers']['sha256']:
            p.error('Official header archive SHA-256 mismatch')
        pyconfig=a.pyconfig or Path(c['include'])/'pyconfig.h'
        if not pyconfig.is_file(): pyconfig=Path(c['include'])/'pyconfig-64.h'
        if not pyconfig.is_file(): p.error('Supply installed matching generated configuration with --pyconfig')
    else:
        for name in ('Python.h','patchlevel.h','pyconfig.h'):
            if not (headers/name).is_file(): p.error('Missing '+name+'; supply matching --headers or --header-archive; no CPython download/build is automatic')
        if not re.search(r'#\s*define\s+PY_VERSION\s+"'+re.escape(c['version'])+'"',(headers/'patchlevel.h').read_text()):
            p.error('Development header version does not match Python')
        safe_path(headers)
    dest.mkdir(parents=True,exist_ok=False)
    for name in ('archives','dependencies','baselines','bin','lib','asdf-cache'): (dest/name).mkdir()
    receipt={'approval_digest':digest,'python_version':c['version'],'sources':[],
             'execution':'data preparation only; no installation, compilation, ASDF load or benchmark'}
    for item in lock['artifacts']:
        blob,origin=data(item,a.cache);directory=dest/('dependencies' if item['kind']=='dependency' else 'baselines')/item['name']
        result=extract(blob,directory);archive=dest/'archives'/(item['name']+'.tar.gz');archive.write_bytes(blob);archive.chmod(0o600)
        receipt['sources'].append(dict(item,origin=origin,extraction=result));(dest/'receipt.json').write_text(json.dumps(receipt,indent=2))
    if header_blob is not None:
        headers=dest/'python-headers';extract(header_blob,headers,True);(headers/'pyconfig.h').write_bytes(pyconfig.read_bytes());(headers/'pyconfig.h').chmod(0o600)
        receipt['headers']={'archive_sha256':lock['manual_headers']['sha256'],'generated_sha256':hashlib.sha256(pyconfig.read_bytes()).hexdigest()}
    binpath=dest/'bin';libpath=dest/'lib';(libpath/'libpython3.9.so').symlink_to(library)
    includes='-I'+str(headers);ldflags='-L'+str(libpath)+' -lpython3.9 -ldl -lm'
    shim='#!/bin/sh\ncase "$*" in\n'
    shim+="  --includes) printf '%s\\n' "+shlex.quote(includes)+" ;;\n"
    shim+="  --ldflags|--embed\\ --ldflags) printf '%s\\n' "+shlex.quote(ldflags)+" ;;\n"
    shim+="  --prefix|--exec-prefix) printf '%s\\n' /usr ;;\n"
    shim+="  --abiflags) printf '\\n' ;;\n  *) printf 'Unsupported python3-config arguments: %s\\n' \"$*\" >&2; exit 2 ;;\nesac\n"
    (binpath/'python3-config').write_text(shim)
    for name,executable in [('gcc',gcc),('sbcl',sbcl)]: (binpath/name).write_text('#!/bin/sh\nexec '+shlex.quote(str(executable))+' "$@"\n')
    for file in binpath.iterdir(): file.chmod(0o700)  # Only project-authored shims, never downloaded code.
    variables={'PY4CL3_PYTHON':str(python),'PY4CL2_CONFIG_PYTHON_EXECUTABLE_PATH':str(python),
               'PY4CL3_LIBPYTHON':str(library),'PY4CL3_BENCH_BASELINES':str(dest/'baselines')+'/',
               'PY4CL3_BENCH_DEPENDENCIES':str(dest/'dependencies')+'/','PY4CL3_BASELINE_HEADERS':str(headers),
               'SBCL':str(binpath/'sbcl'),'CC':str(binpath/'gcc'),'XDG_CACHE_HOME':str(dest/'asdf-cache'),
               'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','MKL_NUM_THREADS':'1','NUMEXPR_NUM_THREADS':'1',
               'PYTHONHASHSEED':'0','TOKENIZERS_PARALLELISM':'false','HF_HUB_OFFLINE':'1','TRANSFORMERS_OFFLINE':'1'}
    env='# Source before explicit Common Lisp benchmark commands.\n'
    for key,value in variables.items(): env+='export '+key+'='+shlex.quote(value)+'\n'
    env+='export PATH='+shlex.quote(str(binpath))+':"$PATH"\n'
    env+='export LD_LIBRARY_PATH='+shlex.quote(str(libpath))+':"${LD_LIBRARY_PATH:-}"\n'
    (dest/'env.sh').write_text(env)
    registry="(require :asdf)\n(asdf:initialize-source-registry '(:source-registry "
    registry+='(:tree '+json.dumps(str(dest/'dependencies')+'/')+') (:tree '+json.dumps(str(dest/'baselines')+'/')+') :ignore-inherited-configuration))\n'
    (dest/'source-registry.lisp').write_text(registry);receipt['environment']=variables
    (dest/'receipt.json').write_text(json.dumps(receipt,indent=2))
    print(json.dumps({'prepared':str(dest),'env':str(dest/'env.sh'),'receipt':str(dest/'receipt.json'),'automatic_execution':False},indent=2))
if __name__=='__main__':
    try: main()
    except (ValueError,OSError,subprocess.CalledProcessError,tarfile.TarError) as error:
        print('Preparation error: '+str(error),file=sys.stderr);sys.exit(1)

