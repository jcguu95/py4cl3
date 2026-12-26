# Initial application frontend implementation

`common-lisp/frontends.lisp` defines the eleven application scenarios' native
entrypoints. It loads `py4cl3.lisp`, whose public package is `py`. Existing
`py4c_components` and the legacy `py4c` protocol are unchanged.

```lisp
(load "common-lisp/frontends.lisp")
(py:with-session (session :mode :socket)
  (np:to-array (np:solve #2A((3d0 1d0) (1d0 2d0)) #(9d0 8d0))))
```

Select `:embedded` to load an existing trusted CPython shared library into SBCL.
`PY4CL3_LIBPYTHON` or `:library` names that library. Logical sessions have separate
object registries but share the interpreter and module globals. No interpreter
finalization is performed during session cleanup. Calls belong to the creating
CL thread. This initial path uses the CPython C API and JSON, not typed fast
native dispatch; no speed advantage is claimed.

`:shm :waiting :semaphore`, `:spin` or `:hybrid` creates an owned memory-mapped
mailbox and, for semaphore/hybrid, owned named POSIX semaphores. Request/reply
payloads travel through mapped storage; a loopback control connection establishes
worker lifetime. This path serializes data and is not zero-copy ndarray storage.
There is one outstanding request per session and a bounded 8 MiB mailbox.

Socket sessions start one dedicated Python worker with a loopback TCP listener.
Arguments use explicit typed values; objects remain owner handles until explicit
copy. Monotonically increasing request IDs retire completed requests without the
legacy lifetime limit. A timeout poisons the session and retains uncertain
request arguments. No retry or reconnect is attempted. The protocol is local
and experimental; it has no authentication or general remote deployment support.

The library implementations are in `py4cl3/libraries.py`, separate from the test
fixtures and expected results. They call actual NumPy, PyMuPDF, pandas,
Seaborn/Matplotlib, KataGo, PySide6, DuckDB, Matrix SDK, sentence-transformers and
scikit-learn. Assets and dependencies must already be installed and authorized.
Nothing automatically installs packages or downloads models or engines.

The source-of-truth `.lisp` scenarios remain unchanged. The production subject
`conformance.scenario_subject` evaluates their actual source forms in SBCL and
reports results, resource observations, source/trace hashes and process IDs.
Fixtures are explicit test inputs provided through the selected real backend.
The Matrix fixture uses an owned loopback HTTP server with fake credentials.
It never joins rooms or sends messages.

The broader public-interface contract is not fully implemented. Callbacks,
stable buffers/views, copy budgets, distributed cycle reclamation, independent
native-library state, asynchronous dispatch and the performance gates remain
open. Automatic remote-handle reclamation is not present; explicitly release
handles or safely close the session. GUI same-object instrumentation also remains
open; a native object or successful render alone does not prove that assertion.

The owner requested exactly one validation round for this first implementation.
The round contains the existing 176-method regression selection and each of the
55 application/profile executions once. Failed cases are preserved without
post-failure implementation changes or reruns. See `VALIDATION.md` for results.

Contribution aided by Muse Spark and Codex.

## First-round failures retained

The first round has zero application passes. Fixing the driver trace serializer
is necessary before it can emit complete result/provenance responses. SHM hybrid
also exposed a stale/out-of-order request and cleanup timeout; request generation
and semaphore wakeup coordination require review. Initial sources are retained
unchanged, as the owner requested one test round to see the failures. Missing
application dependencies and assets are additional blockers.
