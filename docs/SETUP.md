# Explicit application test setup

The checked setup lock targets **Linux x86_64, SBCL and CPython 3.9**. Use the
matching CPython shared library. Other platforms require a separately generated
and reviewed wheel lock. The CL runner starts an owned Xvfb display when DISPLAY
is unset. Have Xvfb, the usual X11/GL runtime, and a matching CPython shared
library available before setup. Setup does not install these host prerequisites.

Setup is optional. You may install dependencies yourself; this read-only check
names missing packages, tools and asset paths:

```lisp
(load "common-lisp/run-tests.lisp")
(py4cl3.tests:check-dependencies)
(py4cl3.tests:check-dependencies :text-embedding)
```

Put SBCL on PATH or set `SBCL`, configure your Python with `configure`, and set
the trusted model/engine paths listed below. The current application runner is
Linux-only; unsupported platforms receive an explicit error and must not install
this Linux lock. Cross-platform adapters are future work.

Alternatively, review our suggested setup from the repository root, in Lisp:

```lisp
(load "common-lisp/run-tests.lisp")
(py4cl3.tests:setup-plan)
```

This command performs no network access or installation. It displays every
artifact's name, version, publisher, HTTPS source, byte size and SHA-256, the
allowed redirect hosts, the extracted executable's size/hash, generated config
and the complete plan digest. Review the list, then explicitly approve it:

```lisp
(py4cl3.tests:setup :approve "<the exact digest printed by setup-plan>")
(py4cl3.tests:run-all)
```

Setup rejects an absent, wrong or stale digest before creating files, downloading
or executing anything. It downloads only artifacts listed in
[setup-lock.json](../setup-lock.json), checks every size/hash, and rejects
undeclared HTTPS redirect hosts. Installation uses the approved local wheels
with `--no-index --no-deps`: there is no hidden dependency resolution, source
build or package download. It creates only project-local `.venv`, download/cache
folders and `assets/`; an unrelated existing `.venv` is not overwritten.

The lock includes scientific, PDF, database, Matrix and Qt libraries, a CPU
PyTorch wheel, the official `sentence-transformers/all-MiniLM-L6-v2` model at
revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41` using safetensors, and the
official KataGo v1.15.3 CPU engine plus a compatible official release model.
The lock also declares Canonical Ubuntu runtime libraries for Qt and KataGo,
including each extracted library and symlink. These go in `assets/lib/`; setup
never runs Debian maintainer scripts or modifies system libraries.
No pickle model or remote model code is loaded. The local engine config uses a
bounded thread count. A checksum identifies bytes; approval establishes whether
you trust their publisher.

The runner automatically uses the approved `.venv` and local assets. Test commands
never invoke setup, download or install. Text embedding runs offline; Matrix uses only
an owned loopback fixture with fake credentials. Reports go to `test-results/`.
For a different trusted Python/SBCL installation, configure them explicitly:

```lisp
(py4cl3.tests:configure :python "/path/to/python" :sbcl "/path/to/sbcl")
```

`PY4CL3_LIBPYTHON` selects the matching trusted CPython library when
`libpython3.so` cannot be resolved. Advanced users can supply explicitly trusted
assets with `PY4CL3_ASSET_TEXT_EMBEDDING_MODEL`, `PY4CL3_ASSET_KATAGO`,
`PY4CL3_ASSET_KATAGO_MODEL` and `PY4CL3_ASSET_KATAGO_ANALYSIS_CFG`.

## ASDF loading

With the repository in ASDF's source registry, load the library with
`(asdf:load-system "py4cl3")`. This currently requires SBCL on Linux.
Loading the library starts no Python session and installs no dependencies.
Python and application dependencies are needed when you use those facilities;
the setup instructions above describe them.

Load the test entrypoints with `(asdf:load-system "py4cl3/tests")`, then use
`(py4cl3.tests:run-all)` or `(asdf:test-system "py4cl3")` to run the tests
explicitly. Missing prerequisites produce an error; tests do not install them.

Contribution aided by Muse Spark, Codex, and Claude.
