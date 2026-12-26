"""Read-only dependency checks; never download, import application code or install."""
import argparse
import ctypes.util
import importlib.metadata
import os
import pathlib
import platform
import shutil
import sys

ROOT=pathlib.Path(__file__).resolve().parents[1]
PACKAGES={'numpy':['numpy'],'pdf':['PyMuPDF'],'pandas':['pandas','pyarrow'],
 'seaborn':['seaborn','matplotlib','pandas'],'qt':['PySide6'], 'duckdb':['duckdb','pyarrow'],
 'matrix':['matrix-client'],'text-embedding':['sentence-transformers','torch'],'ml':['scikit-learn','numpy'],'katago':[]}
ASSETS={'text-embedding':[('PY4CL3_ASSET_TEXT_EMBEDDING_MODEL','text-embedding')],
 'katago':[('PY4CL3_ASSET_KATAGO','katago'),('PY4CL3_ASSET_KATAGO_MODEL','*.bin.gz'),('PY4CL3_ASSET_KATAGO_ANALYSIS_CFG','katago-analysis.cfg')]}


def library_exists(soname):
    directories=[ROOT/'assets/lib',pathlib.Path('/lib64'),pathlib.Path('/usr/lib64'),
                 pathlib.Path('/lib/x86_64-linux-gnu'),pathlib.Path('/usr/lib/x86_64-linux-gnu')]
    directories.extend(pathlib.Path(d) for d in os.environ.get('LD_LIBRARY_PATH','').split(':') if d)
    if any((directory/soname).is_file() for directory in directories):return True
    name=soname.split('.so')[0].removeprefix('lib')
    return ctypes.util.find_library(name)==soname


def check(application='all'):
    missing=[]
    if platform.system()!='Linux':
        missing.append('The current application runner supports Linux only. This setup lock must not be used on '+platform.system()+'. Other platform adapters are not yet validated.')
    names=list(PACKAGES) if application=='all' else [application]
    if application!='all' and application not in PACKAGES:raise ValueError('Unknown application '+application)
    sbcl=os.environ.get('SBCL','sbcl')
    if not shutil.which(sbcl):missing.append('Install SBCL and put sbcl on PATH, or set SBCL to its executable path.')
    if not (os.environ.get('PY4CL3_LIBPYTHON') or ctypes.util.find_library('python'+str(sys.version_info.major)+'.'+str(sys.version_info.minor))):
        missing.append('Install the shared library matching this Python; set PY4CL3_LIBPYTHON to its full path.')
    for name in names:
        for package in PACKAGES[name]:
            try:importlib.metadata.version(package)
            except importlib.metadata.PackageNotFoundError:missing.append('Install '+package+' into '+sys.executable+' (or configure a Python that already has it).')
        for variable,relative in ASSETS.get(name,[]):
            supplied=os.environ.get(variable)
            candidates=[pathlib.Path(supplied)] if supplied else list((ROOT/'assets').glob(relative))
            if not candidates or not all(path.exists() for path in candidates):
                missing.append('Provision trusted '+relative+' and set '+variable+' to its path (or use approved setup assets).')
        libraries=[]
        if name=='qt':libraries=['libxcb-cursor.so.0','libxcb-icccm.so.4','libxcb-image.so.0','libxcb-keysyms.so.1','libxcb-render-util.so.0','libxkbcommon-x11.so.0']
        if name=='katago' and (ROOT/'assets/katago').exists():libraries=['libzip.so.5','libssl.so.1.1','libcrypto.so.1.1','libbz2.so.1.0']
        for soname in libraries:
            if not library_exists(soname):missing.append('Install '+soname+' for '+name+' and make it visible to the loader (LD_LIBRARY_PATH), or approve the suggested project-local setup.')
        if name=='qt' and not os.environ.get('DISPLAY') and not pathlib.Path('/usr/bin/Xvfb').is_file():
            missing.append('Install Xvfb at /usr/bin/Xvfb, or provide a working DISPLAY. Also provide the usual X11/GL runtime libraries.')
    return list(dict.fromkeys(missing))


def main():
    parser=argparse.ArgumentParser();parser.add_argument('application',nargs='?',default='all');args=parser.parse_args()
    missing=check(args.application)
    if missing:
        print('Missing prerequisites; nothing was downloaded or installed:',file=sys.stderr)
        for message in missing:print(' - '+message,file=sys.stderr)
        print('You may install them yourself. Optional setup-plan shows a suggested Linux x86_64 CPython 3.9 plan; setup requires explicit digest approval. Declining it leaves your environment unchanged.',file=sys.stderr)
        raise SystemExit(2)
    print('Prerequisites found for '+args.application+'. No download or installation occurred.')


if __name__=='__main__':main()
