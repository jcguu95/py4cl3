# Preparing the pinned baselines

This optional step downloads 18 fixed Quicklisp source archives and two pinned
baseline repositories, totalling 5,501,175 bytes. It verifies their exact sizes
and SHA-256 hashes, extracts regular files as non-executable data, and generates
local configuration. It does not install packages, compile code, load ASDF
systems, or run tests. The later benchmark command explicitly compiles and loads
these dependencies.

Install Python 3.9.25, SBCL, GCC, and matching Python development headers first.
The locked reproduction targets Linux x86_64. Use an existing Python environment
containing the application dependencies from the main README. Nothing here
installs Python packages or models. The pinned upstream configuration requires
paths without whitespace or shell punctuation; unsupported paths produce an error.

Review the complete URLs, sizes, hashes, actions, and approval digest:

```sh
python3 performance/prepare_baselines.py --plan
```

If you accept that plan, copy its `approval_digest` and prepare a **new** directory:

```sh
python3 performance/prepare_baselines.py --prepare \
  --approve DIGEST_FROM_THE_PLAN \
  --dest ./benchmark-env \
  --python /path/to/existing/venv/bin/python \
  --sbcl /path/to/existing/sbcl \
  --headers /path/to/matching/python/include
```

A missing or mismatched approval digest fails before any preparation effects.
An existing destination is refused. `--cache DIRECTORY` can reuse already
verified archives without downloading them. The generated receipt records every
source and whether it came from the declared download or verified cache.

If matching headers are unavailable, the helper can extract only `Include/`
from a separately supplied official CPython source archive, then copy the
**installed interpreter's** generated configuration header. It never runs
CPython's configure or build scripts. The fixed official source is
[Python/cpython v3.9.25](https://api.github.com/repos/Python/cpython/tarball/v3.9.25),
with archive SHA-256
`750c5da6ab703912fa6558f011cecf681422177daf0cfc1909978974bf7d9237`.
Obtain that archive as data, then replace `--headers` above with:

```sh
--header-archive /path/to/cpython-v3.9.25.tar.gz \
--pyconfig /path/to/installed/python/pyconfig.h
```

The supplied archive's SHA-256 must match. The configuration header must match
that existing Python library; do not substitute another interpreter's header.
You can explicitly select the existing library with `--libpython`.

Load the generated environment before starting Common Lisp:

```sh
. ./benchmark-env/env.sh
"$SBCL"
```

Run the benchmarks from the repository root in Common Lisp:

```lisp
(load "performance/run.lisp")
(py4cl3.benchmarks:run-all
 :output "/tmp/py4cl3-benchmark-new-attempt/"
 :python (uiop:getenv "PY4CL3_PYTHON")
 :lisp (uiop:getenv "SBCL")
 :baseline-root (uiop:getenv "PY4CL3_BENCH_BASELINES")
 :dependency-root (uiop:getenv "PY4CL3_BENCH_DEPENDENCIES"))
```

Each output directory is a new attempt. Preserve failed or UNKNOWN attempts;
never overwrite or retry their requests. See the performance README for the
workloads, current limitations, source snapshots, and interpretation of results.

The generated GCC shim selects an existing native compiler. It bypasses compiler-cache wrappers such as ccache to avoid recursion through the generated PATH. Pass `--gcc /path/to/native/gcc` to select a specific compiler.
