# Reproduce the native embedded measurements

The measured implementation is commit
`d9a19517a653b7514bd4b5e3213fc06d2a578e92`. It existed before the benchmarks.
The result folder was added afterward. Read this document from the result commit;
execute the measured source revision. Use a new output directory for every attempt.

## Existing tools and approved source preparation

Use the same Linux x86_64 environment and versions as the
[original environment record](../2026-12-26-performance/environment.json):
CPython 3.9.25, SBCL 2.2.9, NumPy 1.26.4 and GCC 11.5.0. The machine had
other workloads. These measurements do not predict every platform or host.
Native dispatch itself uses SBCL's FFI, not a newly compiled extension.
The CFFI baseline needs matching Python development headers and libpython.

```sh
mkdir py4cl3-native-work
cd py4cl3-native-work
git clone https://github.com/jcguu95/py4cl3.git publish
cd publish
git checkout --detach d9a19517a653b7514bd4b5e3213fc06d2a578e92
python3 performance/prepare_baselines.py --plan
```

Review the 18 Quicklisp and two pinned repository sources before approving their
preparation and subsequent compilation. The fixed plan totals 5,501,175 bytes.
With existing tools, replace the three paths below:

```sh
python3 performance/prepare_baselines.py --prepare \
  --approve 2716aaeaaa623344fb01db448571228831d6d9ed06688a6a7a6afa5891494e54 \
  --dest ../benchmark-env \
  --python /path/to/existing/venv/bin/python \
  --sbcl /path/to/existing/sbcl \
  --headers /path/to/matching/python/include
. ../benchmark-env/env.sh
```

The helper verifies/extracts data and writes local configuration. The explicit
benchmark commands compile/load those reviewed dependencies. Missing or wrong
approval fails before preparation effects; an existing destination is refused.
Nothing installs Python packages or downloads models. See
[PREPARATION.md](../../performance/PREPARATION.md) for exact sources, cache reuse,
matching header alternatives and selecting an existing library/compiler.

## Native contracts and complete application regression

With the generated environment, start Common Lisp in `publish`:

```lisp
(load "performance/run.lisp")
(py4cl3.benchmarks:run-embedded-native)
```

This needs existing NumPy, SBCL and libpython. `PY4CL3_NATIVE_RECEIPTS` can select
a new receipt directory. By default the test creates a fresh temporary directory;
it refuses to reuse an observations file. It uses a 512 MiB CL heap and a
90-second process deadline. It preserves UNKNOWN rather than replaying it.
The guarded driver checks real values while CL/Python JSON and source eval raise.

The full accepted regression used the main CL entrypoint:

```lisp
(load "common-lisp/run-tests.lisp")
(py4cl3.tests:run-all)
```

That requires all application prerequisites and existing assets from
[SETUP.md](../../docs/SETUP.md). The main README's setup plan makes every optional
download explicit; using your own dependencies also works. The accepted run used
an existing approved environment and assets, with one BLAS/OpenMP thread.
All 193 regression tests and 55 cases over five application profiles passed.
The additional `conformance/native_no_wire_contract.lisp` checks complex buffers
and circular CL input rejection; run it with the same SBCL and Python library.

## Primary matched small calls

These are the exact measured parameters with private paths replaced by environment
variables. The two comparisons ran in parallel on disjoint affinity pairs.
Choose permitted CPU pairs if 164–167 are unavailable, and record that difference.
The supervisor sets the same affinity for both endpoints.

```sh
python3 performance/paired.py --candidate embedded --baseline py4cl2-cffi \
  --sbcl "$SBCL" --python "$PY4CL3_PYTHON" \
  --baseline-root "$PY4CL3_BENCH_BASELINES" --dependency-root "$PY4CL3_BENCH_DEPENDENCIES" \
  --output ../native-cffi-new-attempt --pairs 30 --operations 5000 \
  --cpus 164,165 --timeout 120
python3 performance/paired.py --candidate embedded --baseline py4cl2-cffi-gil \
  --sbcl "$SBCL" --python "$PY4CL3_PYTHON" \
  --baseline-root "$PY4CL3_BENCH_BASELINES" --dependency-root "$PY4CL3_BENCH_DEPENDENCIES" \
  --output ../native-cffi-gil-new-attempt --pairs 30 --operations 5000 \
  --cpus 166,167 --timeout 120
```

Both endpoints cache callable handles before timing, perform the same Python
operations and validate every output. Each pair starts two new processes and uses
balanced randomized AB/BA order. There are 100 warmup calls per workload.
Validation is inside the timed loop; the individual-call percentile excludes
its assertion. Startup is separate. The current native trace stores bounded
metadata. CPU clocks count each participating process once. The CFFI call harness
masks floating-point traps, matching native dispatch. None of these operations
serialize JSON in the embedded backend; JSONL is only the benchmark result file.

The supervisor hashes the new native source alongside the original timed files
and refuses source mutation or reused attempt files. Baseline revision:
`f5c1f0c0792c5fe127a8b58cfa6632540e3d9416`. Complete source hashes are in
[source-revisions.json](source-revisions.json).

## Documented upstream NumPy methods

From the measured source root, a single backend command is:

```sh
PY4CL3_BENCH_BACKEND=embedded \
PY4CL3_BENCH_OUTPUT="$PWD/../upstream-native-new.jsonl" \
PY4CL3_UPSTREAM_CALLS=10000 PY4CL3_UPSTREAM_ARRAY_N=1000000 \
  "$SBCL" --noinform --disable-debugger --script performance/upstream.lisp
```

Use `py4cl2-cffi` and `py4cl2-cffi-gil` in separate fresh processes and outputs.
The array methods perform three operations each. The normal variant materializes
the intermediate array in CL before summing; the resident variant keeps it in
Python. Both return and validate 4,000,000. The candidate's input buffers are
owned copies, not borrowed pointers into moving CL storage. Retained/buffer
lifetimes are covered by the native contracts. Every upstream variant has three
fresh processes, with rotating backend order between rounds.

The unchanged supervisor used for those nine processes is archived as
[upstream.py](upstream.py), with its SHA-256 in source-revisions.json. From a
workspace containing the `publish` checkout and the result folder, run:

```sh
cd ..
python3 publish/experiments/2026-12-26-native-embedded/upstream.py
```

This supervisor requires a fresh `receipts/performance/native-upstream-001`
directory and checks timed source hashes before each process. Its archived file
was committed after execution; the timed implementation/upstream script was
already committed. The source checkout at d9a1951 does not contain the result
folder: copy the archived supervisor from the result commit without modifying it.
There is no statistical superiority claim from these three repeated blocks.

## Recompute statistics from published observations

From the result checkout, use the exact analyzer at d9a1951. Its bytes are also
unchanged in the result commit:

```sh
python3 performance/analyze.py \
  experiments/2026-12-26-native-embedded/data/native-embedded-30-vs-cffi-001 \
  --candidate embedded --baseline py4cl2-cffi --resamples 10000 \
  --output ../native-cffi-recomputed-new.json
python3 performance/analyze.py \
  experiments/2026-12-26-native-embedded/data/native-embedded-30-vs-cffi-gil-001 \
  --candidate embedded --baseline py4cl2-cffi-gil --resamples 10000 \
  --output ../native-cffi-gil-recomputed-new.json
```

Ratios are baseline / candidate; values above 1 favor py4cl3. Bootstrap resampling
uses independent process pairs, not individual calls. The fixed seeded analysis
matches every published interval exactly from sanitized data. No backend runs
are needed for this check. With existing matplotlib, regenerate the figure:

```sh
python3 experiments/2026-12-26-native-embedded/plot.py
```

[raw-data-manifest.json](raw-data-manifest.json) maps original and public hashes.
Only private paths, process IDs and logs were removed; metrics, checked outputs,
source hashes and order are retained. Preserve this folder and the older JSON
baseline unchanged. Future optimizations should have a new source commit and
new results.

## Later dtype compatibility patch

The performance measurements above remain at d9a1951. For the later functional
patch only, checkout `820e3d56201c541fe2c10adb83eaad686bfc9442` after finishing
any measurements. Run the native CL entrypoint again in a new attempt, and run
`conformance/native_no_wire_contract.lisp` in a fresh SBCL process. The supplemental
guards also cover float16, endian conversion, complex, empty and scalar arrays.
[compatibility.json](compatibility.json) identifies the accepted source bytes.
No performance measurements are claimed for that later patch.
