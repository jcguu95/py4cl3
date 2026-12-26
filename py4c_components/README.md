# Independently testable Python components

The implementation separates the value/message Contract, Endpoint state machine,
Ownership tokens and invocation pins, Buffer views and release rules, Codec,
Unix socket Transport, Python Runtime Adapter, and optional GC planning policy.
`composition.py` is the explicit assembly layer. `allocator.py` supplies bounded
owned byte storage for copied buffers; it is not a shared-memory allocator.

Ordinary components depend on contract interfaces and injected collaborators.
Tests exercise each component with interface substitutes before testing real
components together. Controller/oracle tests are tracked separately from
implementation evidence. Optional runtime/backend profiles remain pending until
their actual implementations are tested.

The current Python composition supports direct typed queues and framed Unix
sockets. Runtime calls and root changes execute on the adapter's owning thread;
finalizers enqueue bounded cleanup. Request completion, UNKNOWN outcomes,
deduplication, and ownership effects are distinct state transitions.

No garbage-collection policy can infer remote reachability from a closed socket.
The GC module produces plans over declared snapshots; distributed reclamation
is not implemented. Socket input is bounded, frames are versioned, and native
value conversion rejects unsupported capabilities and map-key collisions.

See the root README and protocol document for commands and supported limits.
