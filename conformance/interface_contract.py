"""Normative public interface v1: tests and rules, no bridge implementation.

Changes to these rules require an explicit contract revision and corresponding
case changes. Older component catalogs retain their historical scope.
"""
VERSION = 'py4cl3-interface-v1'
API = {
    'start-session': 'function', 'close-session': 'function',
    'using-session': 'macro', 'with-session': 'macro',
    'import': 'function', 'attr': 'setf-function', 'item': 'setf-function',
    'call': 'function', 'call*': 'function', 'method': 'function', 'slice': 'function',
    'list': 'function', 'tuple': 'function', 'none': 'constant',
    'to-cl': 'function', 'array': 'function', 'make-buffer': 'function',
    'buffer-ref': 'setf-function', 'array-view': 'function', 'describe-storage': 'function',
    'callback': 'function', 'release': 'function',
    'error-type': 'function', 'error-message': 'function', 'error-traceback': 'function',
    'unknown-request': 'function',
    'python-error': 'condition', 'unknown-outcome': 'condition',
    'wrong-session': 'condition', 'released-handle': 'condition',
    'closed-session': 'condition', 'no-active-session': 'condition',
    'invalid-argument': 'condition', 'copy-required': 'condition',
    'unsupported-backend': 'condition', 'busy-session': 'condition',
}
RULES = {
    'S1': 'start-session accepts :socket, :embedded or :shm. SHM :waiting is :semaphore, :spin or :hybrid (default); other modes accept NIL only. No operation silently creates a session.',
    'S2': 'using-session dynamically binds an existing session; normal or nonlocal exit restores the previous binding and does not close it.',
    'S3': 'with-session starts and safely closes its session on normal/nonlocal exit. Cleanup never masks the original condition or discards UNKNOWN work.',
    'S4': 'Each proxy/buffer/callback belongs to one session generation. Foreign, closed and stale handles reject before owner execution; never recreate or copy them implicitly.',
    'S5': 'close-session is idempotent after safe close, rejects unresolved work with busy-session, and never treats transport loss as confirmed process death.',
    'C1': 'call accepts positional arguments before CL keyword/name pairs. Keywords lowercase and replace hyphen with underscore. Odd, duplicate, colliding or misplaced keywords reject before invocation.',
    'C2': 'call* :args is a CL list and :kwargs is an alist of exact case-sensitive string names. Keyword symbols in :args remain explicit data only through a supported conversion; unsupported symbols reject.',
    'C3': 'Python performs signature binding. Binding failures have Python TypeError details and no callable side effect. method equals calling the bound attr.',
    'P1': 'import/attr/item/method return a scalar or proxy under V1. Imports cache per session; Python identity/alias behavior is preserved without per-package generated wrappers.',
    'P2': 'setf attr/item performs exactly one owner mutation and returns the CL assigned value. slice arguments use py:none for Python None.',
    'P3': 'Proxies do not materialize containers on return, indexing or printing. Printing is bounded, uses cached descriptive information, and never calls foreign repr or descriptors.',
    'P4': 'release releases that handle only and is idempotent. Active calls retain roots until terminal resolution or authoritative death. Other live handles remain valid.',
    'V1': 'CL T/NIL map to Python True/False; py:none maps to None. Integers, strings and float bits preserve value; supported NumPy scalar counterparts preserve dtype width. CL complex values map to Python complex and back. Python scalar False returns NIL, None returns py:none.',
    'V2': 'Nonempty CL lists and general vectors map to Python lists. py:list and py:tuple are explicit constructors, including empty values. Unsigned-byte-8 vectors map to bytes. Bare unsupported symbols and cyclic copied containers reject.',
    'V3': 'Python containers/objects/ndarrays normally remain proxies. Explicit to-cl recursively copies acyclic data: Python list/tuple become general CL vectors, primitive-key dicts become EQUAL hash tables, bytes become unsigned-byte-8 vectors, ndarray preserves shape and supported dtype. Unsupported/cyclic copies reject explicitly; a configured copy budget rejects before bulk transfer.',
    'A1': 'array on ordinary CL storage with :copy T makes independent owner storage and preserves requested dtype/shape. Out-of-range or nonintegral integer conversions reject before copying. :copy NIL cannot silently fall back to a copy; it signals copy-required unless storage is eligible.',
    'A2': 'make-buffer creates stable storage; buffer-ref/setf and array-view expose the same bytes. Socket can transfer a buffer mapping handle, embedded can borrow stable storage, SHM can share it. Mutable CL heap arrays are never assumed stable.',
    'A3': 'describe-storage reports current dtype, shape, strides, owner, shared-p and writable-p without bulk materialization. Strides are bytes. Empty, scalar, negative-stride and read-only views are explicit; invalid spans reject before access.',
    'A4': 'Views, aliases, active calls and UNKNOWN work retain backing storage. Release/GC cannot unmap reachable bytes. Explicit copies never alias the source.',
    'B1': 'callback :lifetime :call survives nested invocation and GC but expires after its containing call resolves. Python retaining it must not make it callable later.',
    'B2': 'callback :lifetime :retained survives origin return and local GC until explicit release. Release during an active invocation is deferred for that invocation; later invocation rejects.',
    'B3': 'Callbacks run on the owning CL runtime thread; foreign Python threads enqueue them. Nested waits pump permitted callbacks, preserve GIL rules and enforce bounded admission.',
    'E1': 'Python errors become python-error with exact type, message and traceback. An ordinary Python exception preserves the session. Callback errors preserve both language contexts.',
    'E2': 'Uncertain accepted effects signal unknown-outcome with a request identity distinct from python-error. No automatic retry or transparent reconnect replay exists.',
    'M1': 'All public interface rules apply to socket, embedded and all SHM waits. Backend identity is verified from real participants and execution, not requested labels.',
    'M2': 'Socket has framing/backpressure/read-write deadlines; embedded respects owning-thread/GIL/interpreter lifetime; SHM respects publication/wakeup/generation/mapping lifetime. No backend silently falls back to another.',
    'W1': 'The scientific workflow uses exact public forms with import, keywords, CL callback, rank-2 result and plotting. Times/data remain Python-owned until explicit conversion; numeric/plot data is independently checked.',
}
PROFILES = {
    'socket': {'mode': 'socket', 'waiting': None, 'placement': 'separate-processes'},
    'embedded': {'mode': 'embedded', 'waiting': None, 'placement': 'same-process'},
    'shm-sem': {'mode': 'shm', 'waiting': 'semaphore', 'placement': 'separate-processes'},
    'shm-spin': {'mode': 'shm', 'waiting': 'spin', 'placement': 'separate-processes'},
    'shm-hybrid': {'mode': 'shm', 'waiting': 'hybrid', 'placement': 'separate-processes'},
}
for name, profile in PROFILES.items():
    profile.update(backend=name, contract_version=VERSION, capabilities=['core', 'public-interface'])
