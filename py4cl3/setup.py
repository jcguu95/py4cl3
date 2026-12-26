"""Explicit, digest-approved setup. Test commands never invoke this module."""
import argparse
import concurrent.futures
import hashlib
import io
import tarfile
import json
import os
import pathlib
import platform
import re
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
import zipfile

ROOT=pathlib.Path(__file__).resolve().parents[1]


class ApprovalRequired(RuntimeError):pass


def canonical(plan):return json.dumps(plan,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode()
def digest(plan):return hashlib.sha256(canonical(plan)).hexdigest()
def sha256(path):
    hasher=hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):hasher.update(chunk)
    return hasher.hexdigest()


def load_plan(root=ROOT):
    plan=json.loads((root/'setup-lock.json').read_text())
    if plan.get('schema')!='py4cl3-setup-v1':raise ValueError('Unknown setup schema')
    identities=set()
    for item in plan['artifacts']:
        if item['kind'] not in ('wheel','text-embedding-file','engine-zip','engine-model','system-deb'):raise ValueError('Unknown artifact kind')
        name=pathlib.PurePosixPath(item['filename'])
        if name.is_absolute() or '..' in name.parts or not name.parts:raise ValueError('Unsafe artifact filename')
        if item['kind']!='text-embedding-file' and len(name.parts)!=1:raise ValueError('Unexpected nested filename')
        identity=(item['kind'],item['filename'])
        if identity in identities:raise ValueError('Duplicate artifact')
        identities.add(identity)
        if type(item['size']) is not int or not 0<item['size']<2*1024**3:raise ValueError('Invalid artifact size')
        if not re.fullmatch('[0-9a-f]{64}',item['sha256']):raise ValueError('Invalid artifact hash')
        check_url(item['url'],plan)
        if item['kind']=='engine-zip':
            member=item.get('archive_member',{})
            if member.get('filename')!='katago' or type(member.get('size')) is not int or not 0<member['size']<1024**3 or not re.fullmatch('[0-9a-f]{64}',member.get('sha256','')):
                raise ValueError('Executable extraction must have declared name, size and hash')
        if item['kind']=='system-deb':
            declared=set()
            for member in item.get('archive_members',[]):
                path=pathlib.PurePosixPath(member['filename'])
                if path.is_absolute() or '..' in path.parts or '.so' not in path.name or path.name in declared:
                    raise ValueError('Unsafe or duplicate library member')
                declared.add(path.name)
                if 'linkname' in member:
                    if pathlib.PurePosixPath(member['linkname']).name!=member['linkname']:
                        raise ValueError('Unsafe library symlink')
                elif type(member.get('size')) is not int or not 0<member['size']<100*1024**2 or not re.fullmatch('[0-9a-f]{64}',member.get('sha256','')):
                    raise ValueError('Library member requires declared size and hash')
            if not declared:raise ValueError('Empty library archive declaration')
    for name,text in plan.get('generated_files',{}).items():
        path=pathlib.PurePosixPath(name)
        if path.is_absolute() or '..' in path.parts or path.parts[0]!='assets' or path.suffix!='.cfg' or not isinstance(text,str):
            raise ValueError('Unsafe generated configuration')
    return plan


def check_url(url,plan):
    parsed=urllib.parse.urlsplit(url)
    if parsed.scheme!='https' or parsed.hostname not in plan['redirect_hosts'] or parsed.username or parsed.password or parsed.port not in (None,443):
        raise ValueError('Undeclared download source: '+url)


class DeclaredRedirects(urllib.request.HTTPRedirectHandler):
    def __init__(self,plan):self.plan=plan
    def redirect_request(self,request,fp,code,message,headers,newurl):
        check_url(newurl,self.plan)
        return super().redirect_request(request,fp,code,message,headers,newurl)


def print_plan(plan):
    print('Setup plan '+digest(plan))
    print('Target: '+plan['platform'])
    for item in plan['artifacts']:
        print(f"{item['kind']} {item['name']} {item['version']} | {item['size']} bytes")
        print('  Source: '+item['url']);print('  Publisher: '+json.dumps(item['publisher'],sort_keys=True))
        print('  SHA256: '+item['sha256'])
        if 'archive_members' in item:print('  Extracted libraries: '+json.dumps(item['archive_members'],sort_keys=True))
        if 'archive_member' in item:print('  Extracted executable: '+json.dumps(item['archive_member'],sort_keys=True))
    print('Allowed HTTPS redirect hosts: '+', '.join(plan['redirect_hosts']))
    for name,text in plan.get('generated_files',{}).items():print('Generated locally: '+name+'\n'+text)
    print(f"Total: {len(plan['artifacts'])} artifacts, {sum(item['size'] for item in plan['artifacts'])} bytes")
    print('No download or installation occurred. Approve this exact plan digest to install.')


def fetch(item,plan,cache,approval=None):
    if approval!=digest(plan) or item not in plan['artifacts']:
        raise ApprovalRequired('Download requires approval of this exact plan and artifact')
    path=cache/(item['sha256']+'-'+pathlib.PurePosixPath(item['filename']).name)
    if path.exists():
        if path.stat().st_size==item['size'] and sha256(path)==item['sha256']:return path
        raise ValueError('Existing download failed integrity: '+item['filename'])
    temporary=path.with_suffix(path.suffix+'.part')
    opener=urllib.request.build_opener(DeclaredRedirects(plan));size=0;hasher=hashlib.sha256()
    try:
        with opener.open(item['url'],timeout=60) as response,temporary.open('wb') as stream:
            check_url(response.geturl(),plan)
            for chunk in iter(lambda:response.read(1024*1024),b''):
                size+=len(chunk)
                if size>item['size']:raise ValueError('Download exceeded declared size')
                hasher.update(chunk);stream.write(chunk)
        if size!=item['size'] or hasher.hexdigest()!=item['sha256']:raise ValueError('Download size/hash mismatch: '+item['filename'])
        temporary.chmod(0o600);temporary.replace(path);return path
    finally:
        if temporary.exists():temporary.unlink()


def deb_data(path):
    # Read the ar container as data; no dpkg, package hooks or arbitrary extraction.
    with path.open('rb') as stream:
        if stream.read(8)!=b'!<arch>\n':raise ValueError('Invalid Debian archive')
        while True:
            header=stream.read(60)
            if not header:break
            if len(header)!=60 or header[58:]!=b'`\n':raise ValueError('Invalid ar header')
            size=int(header[48:58]);name=header[:16].decode().strip().rstrip('/')
            if not 0<=size<512*1024**2:raise ValueError('Invalid ar member size')
            data=stream.read(size)
            if len(data)!=size:raise ValueError('Truncated ar member')
            if size%2:stream.read(1)
            if name in ('data.tar.xz','data.tar.gz','data.tar'):return data
    raise ValueError('Supported Debian data archive missing')


def extract_libraries(item,path,destination):
    with tarfile.open(fileobj=io.BytesIO(deb_data(path))) as archive:
        members=archive.getmembers()
        values=[];links=[]
        for expected in item['archive_members']:
            matches=[m for m in members if m.name==expected['filename']]
            if len(matches)!=1:raise ValueError('Missing/duplicate declared library')
            member=matches[0];name=pathlib.PurePosixPath(member.name).name
            if 'linkname' in expected:
                if not member.issym() or member.linkname!=expected['linkname']:raise ValueError('Library link mismatch')
                links.append((name,member.linkname))
            else:
                if not member.isfile() or member.size!=expected['size']:raise ValueError('Library size/type mismatch')
                data=archive.extractfile(member).read()
                if hashlib.sha256(data).hexdigest()!=expected['sha256']:raise ValueError('Library hash mismatch')
                values.append((name,data))
    destination.mkdir(exist_ok=True)
    for name,data in values:
        target=destination/name
        if target.is_symlink():raise ValueError('Refusing to write through library symlink')
        target.write_bytes(data);target.chmod(0o600)
    for name,link in links:
        if not (destination/link).is_file():raise ValueError('Undeclared library link target')
        target=destination/name
        if target.is_symlink():target.unlink()
        elif target.exists():raise ValueError('Library link collides with file')
        target.symlink_to(link)


def install(plan,approval,root=ROOT):
    # This guard precedes platform checks, directory creation, network and execution.
    if approval!=digest(plan):raise ApprovalRequired('Explicit approval of the exact setup plan digest is required')
    if platform.system()!='Linux' or platform.machine()!='x86_64' or sys.version_info[:2]!=(3,9):
        raise RuntimeError('This lock targets Linux x86_64 CPython 3.9; generate/review a separate lock for other platforms')
    print('Installing explicitly approved plan '+approval,flush=True)
    for item in plan['artifacts']:print('Download: '+item['filename']+' '+str(item['size'])+' bytes '+item['url'],flush=True)
    cache=root/'.setup-downloads';cache.mkdir(exist_ok=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        paths=list(pool.map(lambda item:fetch(item,plan,cache,approval),plan['artifacts']))
    environment=root/'.venv'
    if environment.exists() and not (environment/'py4cl3-setup-receipt.json').exists():
        raise RuntimeError('Existing .venv has no setup receipt; choose a fresh checkout, do not overwrite it')
    if not environment.exists():subprocess.run([sys.executable,'-m','venv','--without-pip',str(environment)],check=True)
    wheels=root/'.setup-wheels';wheels.mkdir(exist_ok=True)
    installed=[];pip_wheel=None
    for item,path in zip(plan['artifacts'],paths):
        if item['kind']=='wheel':
            target=wheels/item['filename'];shutil.copy2(path,target);installed.append(str(target))
            if item['name']=='pip':pip_wheel=target
    if not pip_wheel:raise RuntimeError('Approved pip wheel missing')
    python=environment/'bin/python'
    code='import sys,runpy; sys.path.insert(0,sys.argv.pop(1)); runpy.run_module("pip",run_name="__main__",alter_sys=True)'
    subprocess.run([str(python),'-I','-c',code,str(pip_wheel),'--isolated','install','--no-index','--no-deps',
                    '--no-cache-dir','--disable-pip-version-check','--only-binary=:all:',*installed],check=True)
    assets=root/'assets';assets.mkdir(exist_ok=True)
    for item,path in zip(plan['artifacts'],paths):
        if item['kind']=='system-deb':extract_libraries(item,path,assets/'lib')
        elif item['kind']=='text-embedding-file':
            destination=assets/'text-embedding'/item['filename'];destination.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(path,destination)
        elif item['kind']=='engine-model':shutil.copy2(path,assets/item['filename'])
        elif item['kind']=='engine-zip':
            with zipfile.ZipFile(path) as archive:
                entries=[entry for entry in archive.infolist() if pathlib.PurePosixPath(entry.filename).name=='katago' and not entry.is_dir()]
                member=item['archive_member']
                if len(entries)!=1 or entries[0].file_size!=member['size']:raise ValueError('Unexpected KataGo archive')
                data=archive.read(entries[0])
                if hashlib.sha256(data).hexdigest()!=member['sha256']:raise ValueError('KataGo executable hash mismatch')
                destination=assets/'katago';destination.write_bytes(data);destination.chmod(0o700)
    for name,text in plan.get('generated_files',{}).items():
        destination=root/name;destination.parent.mkdir(parents=True,exist_ok=True);destination.write_text(text)
    receipt={'plan_sha256':approval,'artifacts':[{k:item[k] for k in ('kind','name','version','sha256','size')} for item in plan['artifacts']]}
    (environment/'py4cl3-setup-receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
    print('Setup complete. Test commands never download or install.',flush=True)


def main(argv=None):
    parser=argparse.ArgumentParser();parser.add_argument('action',choices=['plan','install']);parser.add_argument('--approve-plan')
    args=parser.parse_args(argv);plan=load_plan()
    if args.action=='plan':print_plan(plan)
    else:install(plan,args.approve_plan)


if __name__=='__main__':main()
