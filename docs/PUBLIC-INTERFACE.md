# Public interface v1: executable source of truth

`conformance/interface_contract.py` defines the normative rules and exported
symbols. `conformance/interface_catalog.py` supplies executable Common Lisp
forms and controller-owned assertions. Together they are the source of truth
for the proposed API. Changing behavior requires revising the contract and its
tests; a backend cannot redefine these rules to match an implementation shortcut.
This delivery implements **tests and fixtures only**, not the public API.

The older component/protocol catalogs remain useful regressions. Their abstract
driver operations are not public API specifications. Where their workflow setup
assumes independent processes, that assumption applies to socket/SHM; the new
embedded public workflow explicitly uses a shared process. The existing P4J1
implementation is retained unchanged and is not relabeled as this new API.

## Public surface

- Sessions: `start-session`, `using-session`, `with-session`, `close-session`.
- Python operations: `import`, `attr`, `item`, `call`, `call*`, `method`, `slice`.
  `attr`, `item` and `buffer-ref` support `setf`.
- Values: `none`, `list`, `tuple`, `to-cl`.
- Arrays: `array`, `make-buffer`, `buffer-ref`, `array-view`, `describe-storage`.
- Lifetimes: `callback`, `release`.
- Conditions: `python-error`, `unknown-outcome`, `wrong-session`,
  `released-handle`, `closed-session`, `no-active-session`, `invalid-argument`,
  `copy-required`, `unsupported-backend`, `busy-session`.
- Error inspection: `error-type`, `error-message`, `error-traceback`,
  `unknown-request`.

All symbols belong to package `PY`. The API manifest distinguishes functions,
macros, constants, conditions and setf functions. In particular, `py:none` is a
constant value, not a function. Keyword names for Python calls lowercase and
replace hyphens with underscores. Explicit string names in `call*` are exact.
Keyword collisions, malformed pairs and duplicate names fail before invocation.
Python performs signature binding after these local checks.

```lisp
(defparameter *python* (py:start-session :mode :socket))

(py:using-session (*python*)
  (let ((np (py:import "numpy")))
    (py:method np "linspace" :start 0d0 :stop 1d0 :num 100)))

(py:call* callable
          :args '(20)
          :kwargs '(("some_Name" . 42)))
```

The SHM session option is `:waiting :semaphore`, `:spin` or `:hybrid`;
`:hybrid` is the default. Socket/embedded permit omitted or NIL waiting only.
`with-session` accepts the same start options. `using-session` binds an existing
session without closing it, and restores the previous binding after a throw or
condition. No API operation silently starts a default session.

A session is a logical handle/routing boundary. Embedded sessions are not a
process security boundary, and the interface does not promise isolation of
arbitrary Python module globals or native-library state within a shared
interpreter. Distinct handles still reject cross-session use. Applications
requiring process isolation use socket or SHM; embedded must not silently switch
to either. Multiple-session workflow tests check routing and lifetime, not a
claim that every scientific extension supports isolated Python subinterpreters.

## Values, proxies and explicit copying

CL T/NIL are Python True/False. Python None is `py:none`. Nonempty CL lists and
general vectors become Python lists; `(py:list)` explicitly constructs an empty
Python list, and `(py:tuple)` an empty tuple. Unsigned-byte-8 vectors are bytes.
Unsupported symbols and cyclic copied containers fail explicitly.

Returned Python containers, arrays and models normally remain proxies. Indexing,
calling `len` or printing a large proxy does not download its data. Proxy printing
is bounded and uses cached descriptive information; it does not run foreign
`repr` or properties. An ordinary Python exception does not poison the session.

`to-cl` explicitly authorizes copying. Python list/tuple become general CL
vectors, so an empty sequence is `#()` rather than being confused with NIL/False.
Nested None remains `py:none`. Primitive-key dictionaries become EQUAL hash
tables, keeping integer and string keys distinct. Bytes become specialized byte
vectors. Complex and supported NumPy numeric scalars preserve their CL value
and component/dtype width. Supported
ndarrays preserve rank, shape and element type. Cyclic/unsupported copies and
copy-budget violations fail explicitly, before unbounded transfer/allocation.
This is a conversion API, not a universal roundtrip of every Python type.

## Arrays and lifetime

```lisp
(py:array #2A((1 2) (3 4)) :dtype :float64 :copy t)

(py:using-session (*python*)
  (let* ((buffer (py:make-buffer :shape '(2 3) :dtype :float64))
         (array (py:array-view buffer)))
    (setf (py:buffer-ref buffer 1 2) 42d0)
    (py:item array (py:tuple 1 2))))
```

An explicit copy is independent of CL source storage. `:copy NIL` cannot silently
copy ordinary moving CL storage: ineligible storage signals `copy-required`.
Stable buffers and ndarray views share actual bytes. Socket may pass mapping
handles over its control connection; that does not turn it into the SHM ring
backend. Integer dtype conversions reject out-of-range/nonintegral values.

`describe-storage` returns a CL plist with `:dtype`, `:shape`, `:strides`, `:owner`,
`:shared-p` and `:writable-p`; dtype and owner are keyword descriptors and strides
are bytes. It obtains current supported storage metadata without materializing
bulk data. Scalar shape is NIL and an empty dimension is explicit. Python-side
read-only changes must be reflected when it is queried.

Views and active calls retain backing storage after the original buffer handle
is released. Release of one object handle does not revoke a different live alias.
`release` is idempotent; unsafe unmapping or premature root dropping is forbidden.
Safe session close revokes its remaining handles. Close with unresolved UNKNOWN
work signals `busy-session`; cleanup never fabricates resolution or masks the
original condition.

## Callbacks and uncertainty

```lisp
(py:callback (lambda (x) (* 2 x)) :lifetime :call)
(py:callback #'derivative :lifetime :retained)
```

Call-scoped callbacks survive nested invocation/GC and expire when their owning
call resolves. Python retaining their wrapper does not extend that lifetime.
Retained callbacks survive origin return and local GC until explicit release or
safe session close. A callback already executing remains pinned after release;
new invocations reject. Foreign Python threads enqueue work to the owning CL
thread, and nested waits must pump callbacks with correct GIL handling.

Python errors preserve exact type/message/traceback in `python-error`; callback
conditions preserve both language contexts. Uncertain accepted effects use the
distinct `unknown-outcome` condition and expose a request identity. A failed read,
write, interpreter operation or health query is not proof that the effect did
not happen. There is no generic automatic retry or transparent replay.

## Shared semantics, real physical modes

All common cases run unchanged in five profiles: `socket`, `embedded`, `shm-sem`,
`shm-spin`, `shm-hybrid`. These cover all three execution modes and every SHM wait
policy. Only explicitly labeled physical-fault cases have narrower selectors.
Every common case must pass in every profile; the mode matrix cannot quietly
mark an unsupported core operation NOT_APPLICABLE.

Socket tests cover fragmentation, blocked writers and deadlines. Embedded tests
require shared process identity, no socket frames/JSON encoding, correct GIL and
interpreter teardown. SHM tests require distinct processes, actual shared-memory
payloads, publication ordering, guards, wraparound and wakeup behavior. Backend
identity, selected wait policy and no silent fallback must be established from
actual participants and raw execution traces.

Scientific cases execute the public import/keyword/callback/array/plot forms for
the pinned py4cl2 harmonic oscillator. NumPy times/data stay Python-owned until
explicit conversion. An independent cos(t), −sin(t) oracle checks the 20 × 2
result and actual plotted curve values. Callback-error and uncertain-reply cases
assert their condition first, then create explicitly independent fixtures while
retaining original uncertainty. They never replay the original request.

## Test driver contract and honest results

The controller supplies a fresh case with `create_interface_harness`, `eval_cl`,
explicit fault/observation operations and safe teardown. Each `eval_cl` contains
the actual source form. The driver reads it with `*read-eval*` NIL in package
`PY4CL3-INTERFACE-FIXTURE` and evaluates it against the real exported PY API.
That package provides only test state/helpers (`mode`, `waiting`, `full-gc`,
`artifact-path`, and dynamically bound case variables). It must not implement
PY operations or bypass them through private runtime calls.

The ordinary `interface_python_fixture.py` module supplies real Python functions,
objects, signature errors, properties, weak references and callbacks. It contains
no bridge implementation. Fault drivers can reuse existing hostile input data,
but must retain raw evidence that each requested fault was actually exercised.
Counters measure the specified operation or phase; setup/import work is not
incorrectly charged to a rejected call. Transfer accounting distinguishes control
frames/scalars from bulk array/object data. `run_public_interface_churn` executes
the supplied public forms under the active session, not a substitute benchmark.

Observations include exact form digests and the public entrypoint. The summaries
are derived from actual CL results: `json-value` preserves scalar types and
array shape; `python-none` must verify identity with `py:none`; `numeric-array`
must verify rank/type and retain actual values for the independent oracle;
`storage-description` normalizes descriptor keywords to their lowercase names.
No summary may substitute an expected value for an observed result.

Expected values stay exclusively in the controller. Reports require every step,
exact source version, actual mode/participant identities and source/trace hashes.
These fields alone cannot prove an adapter is honest: inspect the trusted driver,
real PY entrypoint and raw traces before accepting production evidence.
Oracle witnesses are strictly controller self-tests.

```sh
python3 -m unittest -v conformance.test_interface
python3 -m conformance.interface_runner --profile socket --plan --report test-results/interface-socket.json
python3 -m conformance.interface_runner --profile embedded --plan --report test-results/interface-embedded.json
python3 -m conformance.interface_runner --profile shm-hybrid --plan --report test-results/interface-shm.json
```

Add a trusted real `--adapter executable arguments` last only when available.
Plans return zero with PENDING rows. Missing adapters without `--plan` return 2.
No production API pass is inferred from a passing plan or fixture. The optional
SBCL reader audit creates empty PY symbols and reads every form without defining
or executing any PY function; it proves syntax only. Controller, fixture, reader,
product conformance and performance results remain separate.

Contribution aided by Muse Spark and Codex.

The existing performance judge now additionally requires a production PASS for
every applicable public-interface case/mode pair. A pending API or one missing
mode cannot be hidden behind faster component measurements.

## Corpus inventory

154 scenarios and 2316 assertions cover 27 normative rules. 144 common scenarios run unchanged across all five profiles. The complete matrix has 737 applicable executions, all PENDING in this tests-only delivery.

- array: 37 scenarios.
- callback: 12 scenarios.
- calls: 19 scenarios.
- error: 8 scenarios.
- mode: 7 scenarios.
- proxy: 23 scenarios.
- session: 19 scenarios.
- values: 24 scenarios.
- workflow: 5 scenarios.
