"""Native embedded acceptance fixtures. No downloads or implementation hooks."""
import gc
import json
import math
import sys
import numpy as np
from py4cl3.owner import Runtime

_ORIGINAL_JSON = (json.loads, json.dumps, Runtime.dispatch_json)

def forbidden_json(*args, **kwargs):
    raise AssertionError('embedded native operations must not use JSON dispatch')

def arm_json_guards():
    json.loads = forbidden_json
    json.dumps = forbidden_json
    Runtime.dispatch_json = forbidden_json
    return True

def restore_json_guards():
    json.loads, json.dumps, Runtime.dispatch_json = _ORIGINAL_JSON
    return True

def identity(value): return value
def classify(value): return type(value).__name__
def classify_float(value):
    if math.isnan(value): return 'nan'
    if math.isinf(value): return '+inf' if value > 0 else '-inf'
    if value == 0: return '-zero' if math.copysign(1, value)<0 else '+zero'
    return 'finite'
def keyword_call(value, *, scale=1, my_key=''):
    return {'value':value*scale, 'my_key':my_key}
def fail(kind):
    errors={'ValueError':ValueError,'ZeroDivisionError':ZeroDivisionError,
            'KeyboardInterrupt':KeyboardInterrupt,'SystemExit':SystemExit}
    raise errors[kind]('bad\x00suffix🙂')
class Box:
    def __init__(self, value=7): self.value=value
    def multiply(self, amount): return self.value*amount
def make_box(): return Box()
_TOKEN=Box(23)
def token(): return _TOKEN
def token_refcount(): return sys.getrefcount(_TOKEN)
def collect_python(): return gc.collect()
def mapping():
    return {'text':'中🙂\x00tail', 2**100:[1,None,False,True], 'nested':{'x':2.5}}
def shared_list():
    part=[1,2]
    return [part,part]
def cyclic_list():
    value=[]
    value.append(value)
    return value

