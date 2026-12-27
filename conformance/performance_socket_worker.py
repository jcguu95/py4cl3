"""Instrument a real production socket worker without changing its behavior."""
import json
import pathlib
import socket
import sys
from py4cl3 import owner_worker

receipt = pathlib.Path(sys.argv[1])
counts = {'socket_readinto_calls': 0, 'bytes_read': 0}
original = socket.SocketIO.readinto

def observed(self, buffer):
    counts['socket_readinto_calls'] += 1
    n = original(self, buffer)
    if n:
        counts['bytes_read'] += n
    return n

socket.SocketIO.readinto = observed
try:
    owner_worker.serve('socket', None, None, None)
finally:
    receipt.write_text(json.dumps(counts, indent=2))

