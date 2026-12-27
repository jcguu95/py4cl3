# py4cl3

A bridge that lets Common Lisp use Python libraries through concise, native CL syntax.

This project was developed almost entirely by agents, aided by Muse Spark, Codex,
and Claude. In this agentic era, Common Lisp remains useful for components that
need frequent changes, interactive inspection and quick tests. When you would
rather borrow a library than write one, py4cl3 connects that CL code to Python.

- [pandas: query, group and summarize](scenarios/pandas-query.lisp)
- [Text embedding: encode and search](scenarios/text-embedding-nearest.lisp)
- [PDF: read page text](scenarios/pdf-page-text.lisp)
- [DuckDB: query Parquet with SQL](scenarios/duckdb-parquet-query.lisp)
- [Matrix: read room messages](scenarios/matrix-room-history.lisp)
- [ML: specify and batch experiments](scenarios/ml-experiment-spec.lisp)
- [Qt WebEngine: display live CL state](scenarios/qt-cl-state.lisp)

Use Linux, SBCL and CPython 3.9, with the application prerequisites in
[SETUP.md](docs/SETUP.md). Start Lisp in the repository root:

```lisp
(load "common-lisp/run-tests.lisp")
(py4cl3.tests:setup-plan) ; shows every download, source, size and SHA-256
(py4cl3.tests:setup :approve "<digest printed above>") ; explicit approval only
(py4cl3.tests:run-all)
```

Setup is optional: use your own dependencies and `(py4cl3.tests:check-dependencies)`
to see what is missing. Declining setup downloads nothing. The suggested lock
is for Linux x86_64 CPython 3.9; other platforms are not yet validated.

You can also test individual modules:

- Core: Contract, Endpoint, Ownership, Buffers, Codec, Transport, Runtime Adapter and GC Policy.
- Applications: NumPy, PDF, pandas, Seaborn, KataGo, Qt WebEngine, DuckDB, Matrix, Text embedding and ML.
- Modes: socket, embedded CPython, and SHM with semaphore, spin or hybrid waiting.

```lisp
(py4cl3.tests:run-component :codec)
(py4cl3.tests:run-application :pandas :mode :socket)
(py4cl3.tests:run-application :text-embedding :mode :embedded)
(py4cl3.tests:run-application :matrix :mode :shm :waiting :hybrid)
```

Tests write reports to `test-results/` and never install packages or download assets.

**Performance** On the tested Linux x86-64 host, py4cl3 embedded was faster than py4cl2-cffi, including its GIL-held mode, across all 44 reported timing metrics. Each comparison used 30 fresh-process pairs; all individual, unadjusted 95% bootstrap intervals favored py4cl3. [Methods, environment and reproduction](performance.md).
