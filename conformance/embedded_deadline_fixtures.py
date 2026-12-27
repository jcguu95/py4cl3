"""Deterministic deadline side effects; no network or dependency installation."""
import time
_calls=0
def slow(seconds):
    global _calls
    _calls+=1
    time.sleep(seconds)
    return 7
def count(): return _calls
def identity(value): return value
def fail(): raise ValueError('deadline recovery')
