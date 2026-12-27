# Reproducing the performance baseline

These instructions reproduce the workloads and statistics, not identical timings
on a different machine. Use a new output directory for every attempt. Keep failed
and UNKNOWN attempts; do not overwrite them or replay their unfinished requests.

## Exact sources

Use `c6194d51682cd951a5533207eb0648a3756ac286` for the preparation tool and
current reproduction commands. Its timed paired benchmark files are byte-identical
to measured snapshot `7d8d64bbdd787606761ab75da9ce55d5593cdfb8`.
The later commit fixes compiler-cache wrapper recursion in preparation only.

- Full candidate corpus: `c0d7a2a57675d238fbacd1e82059c404885d9252`.
- Full baseline corpus: `51c72e25d3e7e1cb9f0170cb911d7a97c88008b4`.
- Paired calls, upstream adaptations and hostile tests: `7d8d64bbdd787606761ab75da9ce55d5593cdfb8`.
- Bridge production code throughout: `3514b73c903c7d44b64e6c15756942b6477f6c4e`.
- py4cl2: `bc495041b490163537df7c8112dbad20cfc40fbe`.
- py4cl2-cffi: `f5c1f0c0792c5fe127a8b58cfa6632540e3d9416`.

The Git snapshots were created after the measurements. Relevant file SHA-256
hashes match the preserved execution manifests; this is not a claim that those
snapshot commits existed before measurement. See [source-revisions.json](source-revisions.json)
for the complete mapping, including the exact-str follow-up's weaker provenance.

Start with this layout (the `publish` name also supports unchanged archived scripts):

```sh
mkdir py4cl3-performance-work
cd py4cl3-performance-work
git clone https://github.com/jcguu95/py4cl3.git publish
cd publish
git checkout --detach c6194d51682cd951a5533207eb0648a3756ac286
```

The result folder was added in a later, results-only commit. Read these instructions
and the committed data there; use the fixed revisions above for execution.

## Environment and explicit dependency preparation

The measured environment was Linux x86_64, CentOS Stream 9, SBCL 2.2.9,
CPython 3.9.25 and GCC 11.5.0, on an AMD EPYC 9D64 with 88 cores / 176 logical
CPUs. [environment.json](environment.json) records application versions and settings.
The host had other workloads. This is one machine, not a platform-wide claim.

Provide existing Python, SBCL, native GCC, matching CPython development headers
and libpython. The locked setup targets Linux x86_64 CPython 3.9; other platforms
are not validated. NumPy 1.26.4 is sufficient for the paired calls. The full corpus
also needs pandas 2.2.3 and sentence-transformers 3.4.1, with the other versions
in environment.json. Nothing in a benchmark installs packages or downloads models.
The main README's optional setup plan lists all application downloads before an
explicit approval; alternatively use your own existing environment.

For CL baselines, inspect [the preparation instructions](../../performance/PREPARATION.md)
and the programmatic download plan:

```sh
python3 performance/prepare_baselines.py --plan
```

The fixed plan contains 18 Quicklisp source archives plus two baseline archives,
5,501,175 bytes total. If you approve those sources and their later compilation,
prepare a new directory with existing tools (replace the three example paths):

```sh
python3 performance/prepare_baselines.py --prepare \
  --approve 2716aaeaaa623344fb01db448571228831d6d9ed06688a6a7a6afa5891494e54 \
  --dest ../benchmark-env \
  --python /path/to/existing/venv/bin/python \
  --sbcl /path/to/existing/sbcl \
  --headers /path/to/matching/python/include
. ../benchmark-env/env.sh
```

Missing or mismatched approval fails before preparation effects. The helper only
verifies/extracts sources and writes local configuration; the explicit benchmark
commands below compile and load them. No global Git or toolchain settings change.
`--cache DIRECTORY` can reuse verified archives. The optional official CPython
header-only archive and installed configuration header are documented separately
in PREPARATION.md; no CPython configure/build is run. Use a native compiler,
not a compiler-cache shim. Supply `--libpython` if automatic discovery is unsuitable.

For the full corpus, provide the already downloaded CPU model
`sentence-transformers/all-MiniLM-L6-v2`, revision
`1110a243fdf4706b3f48f1d95db1a4f5529b4d41`, then set its path:

```sh
export PY4CL3_ASSET_TEXT_EMBEDDING_MODEL="$PWD/assets/text-embedding"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
export PYTHONHASHSEED=0
```

Do not replace a virtual environment's Python path by its resolved system symlink.
If your SBCL distribution needs `SBCL_HOME`, set it to that installation's runtime
directory. Preparation validates existing tools rather than fetching them.

A fresh source-only preparation was exercised with two balanced pairs each of
SHM spin / py4cl2 and embedded / CFFI: all eight new processes completed and all
24 measurements were correct. See [reproduction-check.json](reproduction-check.json).
This small check validates the preparation/execution route, not the published speed ratios.

## Primary paired small-call measurements

Run from the `publish` root after loading env.sh. Choose a new OUT directory,
and preserve it. The four commands below are the measured parameters with
machine-private paths replaced by the environment variables above. The original
CPU pairs were 160–167; if unavailable, select permitted CPUs and record the change.
Each endpoint uses the same affinity and operation count. We ran the four
comparisons in parallel on disjoint pairs.

```sh
OUT="$PWD/../paired-new-attempt"
mkdir "$OUT"
python3 performance/paired.py --candidate socket --baseline py4cl2 \
  --sbcl "$SBCL" --python "$PY4CL3_PYTHON" \
  --baseline-root "$PY4CL3_BENCH_BASELINES" --dependency-root "$PY4CL3_BENCH_DEPENDENCIES" \
  --output "$OUT/socket-vs-py4cl2" --pairs 30 --operations 1000 --cpus 160,161
python3 performance/paired.py --candidate shm-spin --baseline py4cl2 \
  --sbcl "$SBCL" --python "$PY4CL3_PYTHON" \
  --baseline-root "$PY4CL3_BENCH_BASELINES" --dependency-root "$PY4CL3_BENCH_DEPENDENCIES" \
  --output "$OUT/shm-spin-vs-py4cl2" --pairs 30 --operations 5000 --cpus 162,163
python3 performance/paired.py --candidate embedded --baseline py4cl2-cffi \
  --sbcl "$SBCL" --python "$PY4CL3_PYTHON" \
  --baseline-root "$PY4CL3_BENCH_BASELINES" --dependency-root "$PY4CL3_BENCH_DEPENDENCIES" \
  --output "$OUT/embedded-vs-py4cl2-cffi" --pairs 30 --operations 5000 --cpus 164,165
python3 performance/paired.py --candidate embedded --baseline py4cl2-cffi-gil \
  --sbcl "$SBCL" --python "$PY4CL3_PYTHON" \
  --baseline-root "$PY4CL3_BENCH_BASELINES" --dependency-root "$PY4CL3_BENCH_DEPENDENCIES" \
  --output "$OUT/embedded-vs-py4cl2-cffi-gil" --pairs 30 --operations 5000 --cpus 166,167
```

Each workload has 100 warmup calls. Every pair starts two fresh CL processes;
AB/BA order is balanced and randomized. Small, keyword and string conversion
calls use the same Python functions, inputs and checked outputs. Validation is
inside the timed loop; individual-call p99 excludes the assertion. Startup is
outside steady-state measurements. Production tracing remains enabled and is
cleared before steady-state samples, not during sustained-memory measurements.
The harness masks floating-point traps for CFFI calls, matching the existing
embedded path; production bridge code is unchanged.

Wall time uses a monotonic nanosecond clock. The paired suite uses Linux
process CPU clocks for CL plus a separate Python worker, counting each process
once; embedded Python is included in CL's CPU. Small spin-call latency can improve
while total CPU worsens, so both quantities are published.

## Broad corpus, with its original source versions

Create worktrees so each phase uses its own exact supervisor and subject:

```sh
git worktree add --detach ../candidate-source c0d7a2a57675d238fbacd1e82059c404885d9252
git worktree add --detach ../baseline-source 51c72e25d3e7e1cb9f0170cb911d7a97c88008b4
```

Use absolute interpreter, model and output paths. Run these from each worktree:

```sh
cd ../candidate-source
python3 performance/run.py --sbcl "$SBCL" --python "$PY4CL3_PYTHON" \
  --output "$PWD/../full-candidate-new-attempt" \
  --backends socket embedded shm-sem shm-spin shm-hybrid \
  --rounds 3 --samples 10 --small-n 1000 --sizes 1024,16384,131072
cd ../baseline-source
python3 performance/run.py --sbcl "$SBCL" --python "$PY4CL3_PYTHON" \
  --baseline-root "$PY4CL3_BENCH_BASELINES" --dependency-root "$PY4CL3_BENCH_DEPENDENCIES" \
  --output "$PWD/../full-baseline-new-attempt" \
  --backends py4cl2 py4cl2-cffi py4cl2-cffi-gil \
  --rounds 3 --samples 10 --small-n 1000 --sizes 1024,16384,131072
cd ../publish
```

This covers float64/float32/int64 in both transfer directions, distinct-array
round trips and strided results, retained arrays, pandas, text embeddings and
sustained calls. Returned CL arrays are materialized and read. Baselines retain
supported array optimizations; py4cl2 uses its default pickle policy and bound.
Current SHM transports serialized messages rather than zero-copy ndarray storage.
The broad corpus uses worker CPU counters with 10 ms resolution; short individual
samples do not support strong CPU conclusions. These separate blocks are exploratory,
not the primary paired confidence intervals. Inspect per-attempt statuses and
JSONL errors: an old supervisor exit code of zero does not imply all workloads passed.

For a convenient new all-mode run from Common Lisp at the current revision:

```lisp
(load "performance/run.lisp")
(py4cl3.benchmarks:run-all
 :output "/tmp/py4cl3-full-new-attempt/"
 :python (uiop:getenv "PY4CL3_PYTHON")
 :lisp (uiop:getenv "SBCL")
 :baseline-root (uiop:getenv "PY4CL3_BENCH_BASELINES")
 :dependency-root (uiop:getenv "PY4CL3_BENCH_DEPENDENCIES"))
```

That convenience run uses the current subject; use the two historical worktrees
above to reproduce the published full-corpus phases exactly.

## Upstream methods

At reproduction revision c6194d5, from the repository root, use a new output file
for each backend. This example runs the documented NumPy workload and checked
string adaptations for py4cl2:

```sh
PY4CL3_BENCH_BACKEND=py4cl2 \
PY4CL3_BENCH_OUTPUT="$PWD/../upstream-py4cl2-new.jsonl" \
PY4CL3_UPSTREAM_CALLS=10000 PY4CL3_UPSTREAM_ARRAY_N=1000000 \
  "$SBCL" --script performance/upstream.lisp
```

Repeat with `py4cl2-cffi`, `py4cl2-cffi-gil`, or a candidate profile
(`socket`, `embedded`, `shm-sem`, `shm-spin`, `shm-hybrid`), always a new output.
The published CFFI million-call follow-up used `PY4CL3_UPSTREAM_CALLS=1000000`
for the two CFFI profiles. The array case is two million-element float32 arrays
initially 2.0, `np:add` followed by `np:sum`, with normal and resident variants
and a checked final scalar of 4,000,000. There are three samples per variant.
All five candidate profiles exhausted the default 1 GiB CL heap during encoding;
no valid timings are reported for those failures.

The separate exact-string follow-up places correctness checks outside the timed
`dotimes` loop. Preserve its archived scripts unchanged and their working layout:

```sh
mkdir -p ../receipts/performance-sources
cp performance/archived-upstream/upstream-definitions.lisp ../receipts/performance-sources/
cp performance/archived-upstream/baseline-exact-str.lisp ../receipts/performance-sources/
cd ..
PY4CL3_BENCH_BACKEND=py4cl2 \
PY4CL3_BENCH_OUTPUT="$PWD/exact-str-py4cl2-new.jsonl" \
  "$SBCL" --script receipts/performance-sources/baseline-exact-str.lisp
cd publish
```

Repeat for the two CFFI profiles with distinct files. The script uses 10,000
calls for py4cl2 and 1,000,000 for CFFI. Upstream `run-py4cl.lisp` benchmarks
old py4cl, not py4cl2. Its original low-level `pystr` converts a PyObject pointer
as a character pointer and was not executed. Our corrected low-level variant
uses `PyUnicode_AsUTF8` and is explicitly labeled `pystr-corrected`; it is not an
unchanged upstream result.

## Hostile regression contracts

From Common Lisp in the reproduction checkout:

```lisp
(load "performance/run.lisp")
(py4cl3.benchmarks:run-hostile :python (uiop:getenv "PY4CL3_PYTHON"))
```

Provide SBCL on PATH (the generated environment does) and existing native GCC.
See [the contracts](../../docs/PERFORMANCE-REGRESSION-CONTRACTS.md) for precise
boundaries, positive controls and resource limits. Failures are intentional
acceptance evidence, never skips or expected failures. The published 85 failing
assertions are the observed union across the initial run, a corrected native
wait observer and the added bounded-heap test; the final seven-method file was
not run as one complete suite. Preserve any new timeout's handles without replay.

## Recompute the published statistics without running backends

Use `performance/analyze.py` from c6194d5, but point it at the data directory from
the results commit. For example, from that results checkout:

```sh
python3 performance/analyze.py \
  experiments/2026-12-26-performance/data/paired-30-embedded-vs-py4cl2-cffi \
  --baseline py4cl2-cffi --candidate embedded --resamples 10000 \
  --output ../recomputed-embedded-cffi-new.json
```

Repeat for the other three paired directories and their named endpoints. Ratio
is baseline / candidate, so values above 1 favor py4cl3. Confidence intervals
bootstrap independent process pairs, not individual calls or ten samples from
the same process. The fixed seeded resampling reproduced every published metric
and interval exactly from sanitized data:
[statistics-reproduction-check.json](statistics-reproduction-check.json).
Regenerate the figure with existing matplotlib via:

```sh
python3 experiments/2026-12-26-performance/plot.py
```

[raw-data-manifest.json](raw-data-manifest.json) records original and public file
checksums. Sanitization removes machine-private paths, IDs and backtraces while
preserving observations, source hashes, result validation and execution order.
New improvements should use a new source commit and dated result folder, leaving
this baseline immutable.
