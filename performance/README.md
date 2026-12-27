# Performance measurements

This suite uses identical Python operations and checks every result. It never installs dependencies or downloads models.

Run from Common Lisp with an existing Python environment and a new output directory:

```lisp
(load "performance/run.lisp")
(py4cl3.benchmarks:run-candidates
 :output "/tmp/py4cl3-benchmark-001/"
 :python "/path/to/existing/venv/bin/python"
 :lisp "/path/to/sbcl")
```

For comparisons, call `run-all` with the same options plus `:baseline-root` and `:dependency-root`, pointing to separately installed and reviewed source trees. The runner never fetches them.

Prerequisites: SBCL, existing NumPy/pandas/sentence-transformers, `PY4CL3_LIBPYTHON` for embedded CPython, and an existing local model in `PY4CL3_ASSET_TEXT_EMBEDDING_MODEL`. CFFI also needs matching CPython headers, gcc, and python3-config. Missing dependencies are errors.

Pinned baselines: py4cl2 `bc495041b490163537df7c8112dbad20cfc40fbe`; py4cl2-cffi `f5c1f0c0792c5fe127a8b58cfa6632540e3d9416`.

Workloads: small/keyword/string calls; directional array transfer, round trips and strided results with float64/float32/int64; retained Python arrays; pandas; local text embeddings; sustained calls. Required CL-array results are materialized and read. Round trips return distinct arrays to avoid input-alias shortcuts.

Defaults: three independent processes per backend, ten samples per process, randomized backend order, one BLAS/OpenMP/inference thread. Startup/model loading are separate. Wall time uses a monotonic nanosecond clock. CPU counts every participating process once, including embedded Python in its CL process. Linux worker CPU has 10 ms resolution; use enough operations for short samples.

Production tracing remains enabled. The harness clears previous traces before steady-state samples and retains them during sustained measurements, where memory growth is reported. It does not change production dispatch, serialization, or waiting.

Output includes raw JSONL, source hashes, process attempts, logs, exit codes, and summaries. Failures and UNKNOWN outcomes remain visible. Existing attempts are never replayed. Ten repeated samples in one process are not ten independent replications; use process-level paired statistics.

Compare socket with py4cl2 and embedded with py4cl2-cffi, including its GIL-held variant. Allow each baseline its supported large-array optimizations. Current SHM carries serialized messages.

`upstream.lisp` adapts the documented million-element single-float `np:add` → `np:sum` workload and string/GIL benchmarks with correctness checks. Original upstream sources remain separate: `run-py4cl.lisp` tests old py4cl, and the low-level `pystr` mistakes a PyObject pointer for a character pointer.

Hostile regression contracts for efficient transport, array boundaries and bounded lifetime diagnostics can be run explicitly:

```lisp
(py4cl3.benchmarks:run-hostile)
```

These are forward-looking acceptance tests. They preserve current failures and must not be marked expected failures to conceal defects.
