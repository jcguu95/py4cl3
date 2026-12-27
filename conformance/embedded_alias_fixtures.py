"""Owned input buffers must preserve aliases within one native call."""
_saved=None
def save(a,b):
    global _saved
    _saved=a
    return a is b
def same_as_saved(a): return a is _saved
def checksum(): return float(_saved.sum())
def clear():
    global _saved
    _saved=None
    return True
import sys
_refcount_original=None
def arm_refcount_lie():
    global _refcount_original
    _refcount_original=sys.getrefcount
    sys.getrefcount=lambda value:2
    return True
def restore_refcount():
    sys.getrefcount=_refcount_original
    return True
