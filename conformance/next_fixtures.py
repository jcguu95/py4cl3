"""Deterministic hostile test DATA, independent of every production component.

Nothing here imports a bridge, allocates shared memory, invokes foreign code or
returns a satisfying observation trace. These are commands for future drivers.
"""
import copy
import json
import struct

CALL = {'kind': 'CALL', 'request': 'r', 'target': 'constant', 'arguments': [], 'epoch': 1}


def frame(body):
    return b'P4J1' + struct.pack('!I', len(body)) + body


def codec_fixture(fault):
    message = copy.deepcopy(CALL)
    if fault == 'duplicate-json-key':
        body = b'{"kind":"CALL","kind":"RESULT","request":"r","epoch":1,"result":{"type":"integer","decimal":"42"}}'
    elif fault == 'invalid-utf8':
        body = b'{"kind":"CALL","request":"\xff","target":"constant","arguments":[],"epoch":1}'
    elif fault == 'reader-payload':
        # Payload outside a quoted value is invalid; quoted data is tested below.
        body = b'#.(error "never evaluate")'
    elif fault == 'nan-json':
        body = b'{"kind":"CALL","request":"r","target":"constant","arguments":[],"epoch":NaN}'
    elif fault == 'deep-value':
        body = b'['*37 + b'0' + b']'*37
    else:
        if fault == 'unknown-tag':
            message['arguments'] = [{'type': 'not-a-type'}]
        elif fault == 'extra-field':
            message['extra'] = 'not allowed'
        elif fault == 'float-width':
            message['arguments'] = [{'type': 'float64', 'bits': '00'}]
        elif fault == 'invalid-epoch':
            # Structurally invalid epoch belongs to codec. A valid stale epoch
            # belongs to session; codec cannot know which epoch is current.
            message['epoch'] = -1
        elif fault != 'huge-length':
            raise ValueError('unknown codec fixture: ' + fault)
        body = json.dumps(message, separators=(',', ':'), allow_nan=False).encode()
    wire = b'P4J1\xff\xff\xff\xff' if fault == 'huge-length' else frame(body)
    return {'wire_hex': wire.hex(), 'limits': {'frame_bytes': 4096, 'decoded_bytes': 8192, 'depth': 8}}


def transport_fixture(fault):
    wire = frame(json.dumps(CALL, separators=(',', ':')).encode())
    common = {'wire_hex': wire.hex(), 'clock': 'manual', 'deadline_ms': 50,
              'queue_capacity': 2, 'max_queued_bytes': 4096}
    if fault == 'every-byte-split':
        common['split_offsets'] = list(range(1, len(wire)))
    elif fault == 'two-coalesced-frames':
        common['wire_hex'] = (wire + wire).hex()
        common['read_chunks'] = [len(wire)*2]
    elif fault in ('eintr', 'eagain', 'short-write'):
        common['io_events'] = ['EINTR', 'EAGAIN', 1, 2, len(wire)-3]
    elif fault in ('slow-header', 'slow-body', 'blocked-writer'):
        common['io_events'] = [1 if fault == 'slow-header' else 8, {'advance_ms': 51}, 'EAGAIN']
    elif fault == 'eof-mid-frame':
        common['wire_hex'] = wire[:-1].hex()
        common['io_events'] = [len(wire)-1, 'EOF']
    elif fault == 'length-bomb':
        common['wire_hex'] = '50344a31ffffffff'
    elif fault != 'bounded-churn-million':
        raise ValueError('unknown transport fixture: ' + fault)
    return common


def buffer_fixture(fault):
    descriptor = {'size': 64, 'offset': 0, 'shape': [8], 'strides': [8], 'item_size': 8,
                  'generation': 1, 'session': 'S', 'readonly': False}
    changes = {'negative-dimension': {'shape': [-1]}, 'shape-overflow': {'shape': [2**63, 8], 'strides': [64, 8]},
               'offset-overflow': {'offset': 2**64-8}, 'stride-overflow': {'strides': [2**63]},
               'noninteger-shape': {'shape': [1.5]}, 'boolean-stride': {'strides': [True]},
               'stale-generation': {'generation': 0}, 'foreign-session': {'session': 'OTHER'},
               'negative-itemsize': {'item_size': -1}, 'rank-mismatch': {'strides': []},
               'undersized-mapping': {'size': 63}, 'write-readonly': {'readonly': True}}
    descriptor.update(changes[fault])
    return {'descriptor': descriptor, 'operation': 'write' if fault == 'write-readonly' else 'map',
            'allocation_generation': 1, 'allocation_session': 'S'}
