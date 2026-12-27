# Why embedded small calls are slower

Both implementations embed CPython. The observed gap is in our call path, not an
inherent limitation of embedding or of Common Lisp FFI. The paired scalar test
puts current py4cl3 at about 12.1 times the CFFI wall time (12.9 times with the
baseline GIL held). These are whole-path measurements, not a component profile.

Our steady-state path is:

```text
CL values → tagged objects → JSON request
  → JSON-quoted Python source expression → PyRun_StringFlags
  → Python json.loads → typed argument decoding → callable invocation
  → typed result encoding → Python json.dumps
  → UTF-8 string conversion/copy → CL JSON parsing → typed value decoding
```

For an integer, the protocol constructs an object such as
`{"t":"int","v":"1"}` instead of passing a Python integer directly.
`%embedded-exchange` generates
`_py4cl3_sessions[id].dispatch_json(request_string)` on every call and invokes
`PyRun_StringFlags` in expression mode. CPython parses and compiles that generated
source on each invocation. The embedded route also obtains the main module's
dictionary, copies the returned string, retains request/reply strings in the
session trace, and runs request ordering and timeout checks.

The baseline's corresponding cached-callable path converts CL arguments to
Python objects, calls `PyObject_CallObject` or `PyObject_Call`, and converts the
result to CL. It does not serialize this request/reply JSON or compile a generated
Python expression for each cached callable invocation.

Source evidence:

- [CL encoding and dispatch](https://github.com/jcguu95/py4cl3/blob/3514b73c903c7d44b64e6c15756942b6477f6c4e/common-lisp/py4cl3.lisp#L54): tagged value encoding, `%embedded-exchange` at line 144 and `rpc` at line 232.
- [Python JSON dispatcher](https://github.com/jcguu95/py4cl3/blob/3514b73c903c7d44b64e6c15756942b6477f6c4e/py4cl3/owner.py#L88): parsing, decoding, invocation, result encoding and reply serialization.
- [CFFI direct callable path](https://github.com/digikar99/py4cl2-cffi/blob/f5c1f0c0792c5fe127a8b58cfa6632540e3d9416/src/callpython.lisp#L143): Python argument conversion and direct CPython calls.
- [Matched harness](https://github.com/jcguu95/py4cl3/blob/7d8d64bbdd787606761ab75da9ce55d5593cdfb8/performance/subject.lisp#L52): both sides cache callable handles before timing and execute the same checked Python operations.

The baseline also has compiler optimizations, but the paired harness invokes a
dynamic cached callable through `apply`; the measured difference should not be
attributed to a constant-call compiler macro without further evidence. Neither
model loading nor subprocess startup is inside these small-call timings. There
is no socket wait or SHM polling in the embedded path. Both ordinary CFFI and
GIL-held CFFI beat us, so GIL acquisition alone does not explain the gap.

The source establishes several avoidable costs. It does not establish how many
microseconds each cost contributes. In particular, we should not claim that
JSON alone or tracing alone explains a specified fraction of the 12-times gap.

After the tests-only phase, isolate changes in this order: call a cached Python
dispatcher through the C API while retaining the JSON contract; then replace
scalar argument/result JSON with typed C API conversion; then measure tracing
and dispatch bookkeeping separately. Keep the same operations, validation,
paired order and CPU accounting. Array buffers require a separate dtype/shape/
stride/ownership design and the existing hostile array contracts.
