# Embedded native acceptance

`conformance.test_embedded_native` checks actual embedded CPython operations
through the public `py` API. It installs raising sentinels after the first
session is initialized: CL JSON serialization/parsing and Python source-eval
entrypoints are forbidden. The fixture also makes Python `json.loads`,
`json.dumps`, and `Runtime.dispatch_json` raise. Passing these tests requires
native operations; a faster JSON transport does not satisfy the contract.

The checks cover exact large integers, finite and non-finite floats, signed
zero, Unicode and embedded NUL, arbitrary bytes, complex values, None and
booleans; positional and keyword calls, imports, Unicode attributes and indexed
objects; ValueError, ZeroDivisionError, KeyboardInterrupt and SystemExit followed
by successful recovery; explicit mapping/list copy, shared children and rejected
cycles; wrong sessions, released handles, thread ownership, retained objects
across CL/Python GC, repeated releases and reference counts across 64 closes.

Real NumPy checks include float64/float32/int64 data above the old JSON node
boundary, 131072-element strided copies, negative strides, dtype and shape,
a retained Python-owned array after CL GC, and the original million-element
float32 add-and-sum workflow. There is no speed threshold. A 512 MiB Lisp heap
and 90-second process deadline bound test resources. Uncertain outcomes are
recorded and never replayed. Nothing installs packages or downloads assets.

Run with an existing configured Python environment, SBCL and CPython library:

```lisp
(load "performance/run.lisp")
(py4cl3.benchmarks:run-embedded-native)
```

The Python entrypoint is `python -m unittest conformance.test_embedded_native -v`.

Use `SBCL`, `PY4CL3_PYTHON`, and `PY4CL3_LIBPYTHON` to select existing tools.
`PY4CL3_NATIVE_RECEIPTS` chooses a new receipt directory. Its source hashes,
command, process ID, raw log and per-contract observations make each attempt
reviewable. The test refuses to reuse an existing observations file.

The supplemental `conformance/native_no_wire_contract.lisp` also forbids both
CL/Python JSON and source eval while checking complex buffers, circular CL lists,
empty/scalar arrays, float16 and non-native-endian numeric arrays. Numeric formats
without a native CL storage representation preserve values through a direct
Python-object copy into a general CL array; there is no JSON fallback. Extended
precision formats that cannot be converted safely signal an error instead of
recursing or silently reducing precision.

Embedded deadlines use one periodic monitor per session; ordinary calls do not
create, schedule, or cancel timers. Expiry marks the current request token; at a safe boundary the request becomes
UNKNOWN, and the
session refuses further requests or automatic replay. Completed requests disarm
the deadline; Python exceptions remain recoverable.

A deadline does not safely preempt arbitrary Python or extension code. The monitor
can record expiry while a native call runs, but the caller reports UNKNOWN after
CPython returns to a safe boundary. Lisp interrupts are deferred while native
references and GIL ownership are active: unwinding through a Python function that
has temporarily released the GIL can corrupt CPython. A permanently blocked native
call can therefore keep its calling thread blocked. Use a process backend when
process isolation and termination are required.

`conformance/embedded_deadline_contract.lisp` verifies timer-free normal requests,
expiry without replay, isolation between sessions, and disarming after success or
Python exceptions. It runs through the default regression suite.

Direct calls share the request sequence, deadline, bounded trace and exception
handling of other native operations. Keyword caches retain at most 256 entries.
Primitive results avoid cycle-table allocation. Unicode uses a direct wide-character
copy when CPython reports four-byte wchar_t; the UTF-8 path remains available.

Within one call, repeated references to the same CL numeric array share one
Python-owned input array. Across calls, retained Python arrays keep their original
storage. A session reuses an owned buffer only when CPython's reference count shows
that the pool is its sole owner. The pool retains at most four buffers, each at
most 16 MiB; closing a session releases its pool references. Retained Python objects
still own their buffers. The alias and buffer-pool contracts run in the default suite.

The internal diagnostic trace is a 256-entry metadata ring. Entries are overwritten
and reused; copy metadata when retaining a diagnostic snapshot. Request deadline
tokens remain distinct objects so a late monitor cannot expire a later request.
