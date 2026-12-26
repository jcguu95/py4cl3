"""Session object owner and typed RPC; never imports conformance expectations."""
import importlib
import json
import os
import struct
import traceback
from collections import Counter


class Runtime:
    def __init__(self):
        self.objects={};self.next_handle=0;self.sequence=0;self.events=Counter();self.details={}
        self.closed=False;self.fixture_owner=None
        self.details["implicit_result_copies"]=0
    def keep(self,value):
        self.next_handle+=1;self.objects[self.next_handle]=value
        return {'t':'ref','id':self.next_handle,'class':type(value).__name__}
    def encode(self,value,copy=False,seen=None):
        if value is None:return {'t':'none'}
        if isinstance(value,bool):return {'t':'bool','v':value}
        if isinstance(value,int):return {'t':'int','v':str(value)}
        if isinstance(value,float):return {'t':'float','v':struct.pack('>d',value).hex()}
        if isinstance(value,str):return {'t':'str','v':value}
        if isinstance(value,bytes):return {'t':'bytes','v':value.hex()}
        if isinstance(value,complex):return {'t':'complex','v':[self.encode(value.real),self.encode(value.imag)]}
        if type(value).__module__.startswith('numpy') and hasattr(value,'item') and not hasattr(value,'__len__'):
            return self.encode(value.item(),copy)
        if not copy:return self.keep(value)
        seen=set() if seen is None else seen
        if id(value) in seen:raise ValueError('cyclic explicit copy')
        seen.add(id(value))
        try:
            if isinstance(value,(list,tuple)):return {'t':'seq','v':[self.encode(v,True,seen) for v in value]}
            if isinstance(value,dict):return {'t':'map','v':[[self.encode(k,True,seen),self.encode(v,True,seen)] for k,v in value.items()]}
            if type(value).__module__.startswith('numpy') and hasattr(value,'shape'):
                if value.dtype.kind not in 'biufc':raise ValueError('unsupported array dtype')
                return {'t':'array','shape':list(value.shape),'dtype':str(value.dtype),
                        'v':[self.encode(v.item(),True,seen) for v in value.flat]}
            raise TypeError('unsupported explicit copy: '+type(value).__name__)
        finally:seen.remove(id(value))
    def decode(self,value):
        tag=value['t']
        if tag=='ref':return self.objects[value['id']]
        if tag=='none':return None
        if tag in ('str','bool'):return value['v']
        if tag=='int':return int(value['v'])
        if tag=='float':return struct.unpack('>d',bytes.fromhex(value['v']))[0]
        if tag=='bytes':return bytes.fromhex(value['v'])
        if tag=='complex':return complex(*(self.decode(v) for v in value['v']))
        if tag in ('seq','tuple'):
            result=[self.decode(v) for v in value['v']];return tuple(result) if tag=='tuple' else result
        if tag=='map':return {self.decode(k):self.decode(v) for k,v in value['v']}
        if tag=='array':
            values=[self.decode(v) for v in value['v']]
            def reshape(dimensions,offset):
                if not dimensions:return values[offset],offset+1
                out=[]
                for _ in range(dimensions[0]):
                    child,offset=reshape(dimensions[1:],offset);out.append(child)
                return out,offset
            result,end=reshape(value['shape'],0)
            if end!=len(values):raise ValueError('array shape mismatch')
            return result
        raise ValueError('unknown value tag '+tag)
    def invoke(self,operation,args):
        if operation=='pid':return os.getpid(),True
        if operation=='import':return importlib.import_module(args[0]),False
        if operation=='attr':return getattr(args[0],args[1]),False
        if operation=='setattr':setattr(*args);return args[2],False
        if operation=='item':return args[0][args[1]],False
        if operation=='setitem':args[0][args[1]]=args[2];return args[2],False
        if operation=='call':return args[0](*args[1],**args[2]),False
        if operation=='copy':return args[0],True
        if operation=='array':
            import numpy as np
            return np.array(args[0],dtype=args[1],copy=True),False
        if operation=='slice':return slice(*args),False
        if operation=='release':self.objects.pop(args[0],None);return None,True
        if operation=='stats':return dict(self.events,**self.details),True
        if operation=='fixtures':
            from .fixtures import FixtureOwner
            self.fixture_owner=FixtureOwner(args[0]);return self.fixture_owner.prepare(),True
        if operation=='close':
            if self.fixture_owner:self.fixture_owner.close()
            self.objects.clear();self.closed=True;return None,True
        from .libraries import invoke
        return invoke(self,operation,args)
    def dispatch_json(self,text):
        request=json.loads(text);sequence=request['sequence']
        if type(sequence) is not int or sequence!=self.sequence+1:raise ValueError('stale/out-of-order request; no replay')
        self.sequence=sequence
        try:
            if self.closed:raise RuntimeError('closed session')
            value,copy=self.invoke(request['operation'],[self.decode(v) for v in request['arguments']])
            reply={'sequence':sequence,'ok':True,'value':self.encode(value,copy)}
        except Exception as error:
            reply={'sequence':sequence,'ok':False,'error':type(error).__name__,'message':str(error),
                   'traceback':traceback.format_exc()[-12000:]}
        return json.dumps(reply,ensure_ascii=True,allow_nan=False)
