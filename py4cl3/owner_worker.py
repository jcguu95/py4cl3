"""Dedicated per-session worker; SHM payloads never travel over the control socket."""
import argparse
import ctypes
import mmap
import socket
import struct
import time
from .owner import Runtime
LIMIT=8*1024*1024


class Semaphores:
    def __init__(self,base):
        self.lib=ctypes.CDLL(None,use_errno=True)
        self.lib.sem_open.restype=ctypes.c_void_p;self.lib.sem_open.argtypes=[ctypes.c_char_p,ctypes.c_int]
        for name in ['sem_post','sem_trywait','sem_close']:getattr(self.lib,name).argtypes=[ctypes.c_void_p]
        self.handles=[self.lib.sem_open((base+suffix).encode(),0) for suffix in ['-request','-reply']]
        if any(h in (None,ctypes.c_void_p(-1).value) for h in self.handles):raise OSError(ctypes.get_errno(),'sem_open')
    def wait(self,index,deadline):
        while self.lib.sem_trywait(self.handles[index]):
            if time.monotonic()>=deadline:raise TimeoutError('SHM semaphore deadline; no replay')
            time.sleep(.001)
    def post(self,index):
        if self.lib.sem_post(self.handles[index]):raise OSError(ctypes.get_errno(),'sem_post')
    def close(self):
        for handle in self.handles:self.lib.sem_close(handle)


def serve(mode,path,waiting,base):
    owner=Runtime()
    with socket.socket() as listener:
        listener.bind(('127.0.0.1',0));listener.listen(1);listener.settimeout(30)
        print(listener.getsockname()[1],flush=True);connection,_=listener.accept()
        with connection:
            connection.settimeout(120)
            if mode=='socket':
                stream=connection.makefile('rwb',buffering=0)
                while not owner.closed:
                    line=stream.readline(LIMIT+1)
                    if not line:break
                    if len(line)>LIMIT or not line.endswith(b'\n'):raise ValueError('RPC frame limit')
                    reply=owner.dispatch_json(line.decode()).encode()
                    if len(reply)>LIMIT:raise ValueError('RPC response limit')
                    stream.write(reply+b'\n')
            else:
                connection.setblocking(False)
                with open(path,'r+b') as file,mmap.mmap(file.fileno(),LIMIT+16) as storage:
                    sem=Semaphores(base) if waiting!='spin' else None
                    try:
                        while not owner.closed:
                            deadline=time.monotonic()+120
                            if sem:sem.wait(0,deadline)
                            else:
                                while storage[0]!=1:
                                    if time.monotonic()>=deadline:raise TimeoutError('SHM request deadline')
                                    try:
                                        if connection.recv(1,socket.MSG_PEEK|socket.MSG_DONTWAIT)==b'':return
                                    except (BlockingIOError,TimeoutError):pass
                                    time.sleep(0)
                            if storage[0]!=1:raise ValueError('SHM request state mismatch; no replay')
                            generation=struct.unpack('>Q',storage[8:16])[0]
                            if generation!=owner.sequence+1:raise ValueError('SHM request generation mismatch; no replay')
                            size=struct.unpack('>I',storage[4:8])[0]
                            if size>LIMIT:raise ValueError('SHM frame limit')
                            reply=owner.dispatch_json(storage[16:16+size].decode()).encode()
                            if len(reply)>LIMIT:raise ValueError('SHM response limit')
                            storage[16:16+len(reply)]=reply;storage[4:8]=struct.pack('>I',len(reply));storage[0]=2
                            if sem:sem.post(1)
                    finally:
                        if sem:sem.close()


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--mode',choices=['socket','shm'],default='socket')
    p.add_argument('--path');p.add_argument('--waiting',default='hybrid');p.add_argument('--sem-base')
    a=p.parse_args();serve(a.mode,a.path,a.waiting,a.sem_base)
