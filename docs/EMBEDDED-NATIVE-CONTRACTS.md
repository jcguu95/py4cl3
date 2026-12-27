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
