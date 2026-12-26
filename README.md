# py4cl3

Experimental bidirectional Common Lisp/Python interoperability with a shared
bounded message contract. Python components are independently testable; an
explicit composition layer connects them over direct queues or Unix sockets.
The native Common Lisp endpoint speaks the same P4J1 socket protocol without
third-party Lisp dependencies. Work aided by Muse Spark and Codex.

The Python package is `py4c_components` and the Common Lisp package is `py4c`;
these API names carry forward the existing component implementation.

## Status

The Python implementation includes Contract, Endpoint, Ownership, Buffers,
Codec, Transport, Runtime Adapter, and an optional GC planning policy.
Common Lisp integration adds native values, registered callables, nested
callbacks, bounded request retention, duplicate suppression, and invocation roots.
This is an initial interoperability implementation, not a complete multi-runtime
framework. Node, embedded CPython in Lisp, shared-memory delivery, reconnect,
authenticated networking, and distributed cycle reclamation remain future work.

Each endpoint currently uses one connection and epoch 1. Request records are
retained for the connection lifetime, up to 64 records including incoming calls
and outgoing callbacks. When the window fills, admission fails; records are not
silently evicted and old requests are not re-executed. Create a new endpoint for
a new session. Registered Lisp callables are strongly retained until explicit
unregistration; there is no distributed object-handle protocol yet.

## Run

Use Python 3.9+ and SBCL with its bundled `sb-bsd-sockets` and `sb-posix` modules.
There are no pip or Quicklisp dependencies for these integration tests.
From this directory:

```sh
python3 -m unittest -v conformance.test_integration.DirectFlowTests conformance.test_integration.ProcessFlowTests conformance.test_integration.EnvelopeTests
python3 -m unittest -v conformance.test_implementation conformance.test_harness conformance.test_hostile
SBCL=/path/to/sbcl python3 -m unittest -v conformance.test_common_lisp
```

`SBCL` names an executable or a wrapper for a privately installed SBCL.
The test fixtures start and terminate only their own Lisp/Python child processes.
The multi-instance test starts two separate Python interpreters, each paired with
an independent Lisp process, and verifies real process IDs and nested callbacks.
It establishes two independent pairs, not a fully connected four-runtime router.

## Common Lisp API

```lisp
(load "common-lisp/py4c.lisp")
(let ((peer (py4c:connect-peer "/tmp/application.sock" "cl-client")))
  (py4c:register-callable peer "double" (lambda (x) (* 2 x)))
  (py4c:call-peer peer "add" '(20 22)))
```

The Python application supplies a private Unix socket listener and constructs
`py4c_components.composition.Peer` from the accepted connection. Register local
callables through `peer.runtime.register_callable`, and drive `peer.step()` on
the owning runtime thread. `common-lisp/worker.lisp` is a test/example service.
It only invokes explicitly registered functions; messages never evaluate code.

Boolean false is `py4c:+false+`, Python None is `py4c:+none+`, and empty Lisp
lists represent empty typed lists. Tuples use `py4c:make-tuple`; byte vectors
use specialized `(unsigned-byte 8)` arrays. Integers are arbitrary precision.
Strings preserve Unicode and NUL, and float64 values use exact hexadecimal bits.
Unsupported capabilities fail explicitly.

## Lifetimes and failures

Outgoing request arguments and active incoming callables remain strongly rooted
until a terminal reply is observed or confirmed peer death is explicitly supplied.
A timeout or disconnection reports UNKNOWN and never causes automatic replay.
Callers must retain uncertainty about side effects. Confirmation requires actual
process termination evidence; a socket closure alone does not prove death.
Unregister retained callables and resolve invocation roots before closing a Lisp
peer. Garbage collection does not revoke live registered callbacks.

The Lisp endpoint is single-threaded and synchronous. Nested waits dispatch
incoming calls on the same runtime thread. A partial-frame read timeout poisons
the connection, because this implementation does not resume partial frames.
Socket writes are synchronous; general-purpose write deadlines, asynchronous
execution cancellation, multi-connection routing and transport fairness remain
limitations. Unix socket access control is the application's responsibility.

## Verification

The conformance corpus separates implemented profiles, pending capabilities,
and controller/oracle tests. A written scenario or a passing controller is not
evidence that an unimplemented backend works. See `docs/PROTOCOL.md` and
`docs/VALIDATION.md` for the implemented scope and recorded validation.

## Next phase: tests before implementation

The next phase adds independent component contracts and hostile stress tests for
long-lived sessions, module/keyword calls, proxies, arrays, embedded dispatch,
shared memory and the README scientific workflow. No new production capability
is implemented in this phase. The new scenarios remain PENDING; controller
mutation passes do not establish functionality or benchmark superiority.
See [the test-first plan](docs/TEST-FIRST.md) for boundaries, commands, coverage
and the predeclared acceptance gate.

The proposed public CL API now has a versioned
[source-of-truth contract](docs/PUBLIC-INTERFACE.md), executable CL forms and one
shared acceptance corpus for socket, embedded and every SHM wait policy.
These tests remain PENDING until the real public API passes; the superiority
judge also requires the complete public case/mode matrix.

Proposed CL-native application entrypoints are now available as
[one syntax test per scenario](scenarios/README.md), including Pandas, embedding,
Qt WebEngine, KataGo, databases and Matrix. These files are for syntax review;
no application frontend or live service is implemented by those tests.

## Initial application implementation

The CL-native application frontends now have an initial implementation over
socket, embedded CPython and serialized SHM sessions. The legacy API above is
unchanged; this new path is experimental and does not yet satisfy the entire
public contract or performance gates. See
[implementation and limitations](docs/APPLICATION-IMPLEMENTATION.md).
