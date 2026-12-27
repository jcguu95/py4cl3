# Embedded performance report

This report compares py4cl3's native embedded backend with pinned py4cl2-cffi,
including its GIL-held variant, on five matched workloads. Every reported mean, CPU-time, P1, P50 and P99 time ratio favors py4cl3. All 44 individual 95% bootstrap intervals lie above 1.
These are results for this workload suite and environment, not a claim about
all Python libraries, platforms or transport modes.

Native implementation revision: [`9e5bdd3b7e6300301f964ced5d6eae5da2bf04a8`](https://github.com/jcguu95/py4cl3/commit/9e5bdd3b7e6300301f964ced5d6eae5da2bf04a8).
Reproduction harness revision: [`5ce35fc7d12d5f58134d175c256ae4fe587414c7`](https://github.com/jcguu95/py4cl3/commit/5ce35fc7d12d5f58134d175c256ae4fe587414c7). Its measured files are byte-identical to the original small-call source receipt `03d1b0fb49955f82db2cf7b84ce2492eeb2ed31e`; the latter is a private development revision. The reproduction commit consolidates those harness changes after measurement, without changing their bytes. NumPy was measured at the native implementation revision above.

Baseline: py4cl2-cffi `f5c1f0c0792c5fe127a8b58cfa6632540e3d9416`.
The GIL-held configuration acquires the baseline GIL around the entire timed loop;
py4cl3 uses its ordinary public call path, including per-call GIL handling.

## Results

Each absolute-time cell below is the median of 30 process-level statistics,
in µs; the mean column summarizes each process's arithmetic mean call latency.
It excludes result validation, matching the individual-call percentiles.

| Comparison | Backend | Workload | Mean call µs | P1 µs | P50 µs | P99 µs |
|---|---|---|---:|---:|---:|---:|
| py4cl2-cffi | embedded | Integer → integer | 0.756 | 0.671 | 0.731 | 1.142 |
| py4cl2-cffi | embedded | Two keyword arguments | 1.412 | 1.202 | 1.272 | 4.146 |
| py4cl2-cffi | embedded | Integer → short string | 1.064 | 0.887 | 0.942 | 2.329 |
| py4cl2-cffi | py4cl2-cffi | Integer → integer | 1.556 | 1.272 | 1.372 | 5.744 |
| py4cl2-cffi | py4cl2-cffi | Two keyword arguments | 4.460 | 3.796 | 3.986 | 14.542 |
| py4cl2-cffi | py4cl2-cffi | Integer → short string | 2.032 | 1.692 | 1.797 | 4.287 |
| py4cl2-cffi-gil | embedded | Integer → integer | 0.758 | 0.671 | 0.731 | 1.087 |
| py4cl2-cffi-gil | embedded | Two keyword arguments | 1.427 | 1.202 | 1.282 | 4.131 |
| py4cl2-cffi-gil | embedded | Integer → short string | 1.060 | 0.891 | 0.942 | 2.314 |
| py4cl2-cffi-gil | py4cl2-cffi-gil | Integer → integer | 1.294 | 1.062 | 1.147 | 3.385 |
| py4cl2-cffi-gil | py4cl2-cffi-gil | Two keyword arguments | 3.801 | 3.275 | 3.465 | 10.486 |
| py4cl2-cffi-gil | py4cl2-cffi-gil | Integer → short string | 1.746 | 1.462 | 1.572 | 3.886 |

Time ratios below are geometric means of paired baseline/py4cl3 statistics,
with individual 95% percentile-bootstrap intervals in brackets. Above 1 favors
py4cl3. They are not ratios of the medians in the absolute-time table.

| Baseline | Workload | Mean call ratio [95% CI] | P1 ratio [95% CI] | P50 ratio [95% CI] | P99 ratio [95% CI] |
|---|---|---:|---:|---:|---:|
| py4cl2-cffi | Two keyword arguments | 3.163 [3.115, 3.214] | 3.170 [3.147, 3.196] | 3.144 [3.109, 3.189] | 3.408 [3.282, 3.523] |
| py4cl2-cffi | Integer → integer | 2.110 [2.056, 2.186] | 1.953 [1.911, 2.022] | 1.914 [1.866, 1.982] | 5.037 [4.624, 5.495] |
| py4cl2-cffi | Integer → short string | 1.934 [1.897, 1.975] | 1.909 [1.894, 1.925] | 1.919 [1.898, 1.945] | 1.868 [1.709, 2.012] |
| py4cl2-cffi-gil | Two keyword arguments | 2.733 [2.651, 2.851] | 2.760 [2.710, 2.846] | 2.781 [2.689, 2.914] | 2.606 [2.505, 2.732] |
| py4cl2-cffi-gil | Integer → integer | 1.706 [1.627, 1.794] | 1.589 [1.529, 1.648] | 1.552 [1.472, 1.638] | 3.014 [2.716, 3.328] |
| py4cl2-cffi-gil | Integer → short string | 1.662 [1.625, 1.715] | 1.671 [1.643, 1.719] | 1.690 [1.655, 1.752] | 1.643 [1.521, 1.751] |

The validation loop's wall time and the hosting process's CPU time remain separate:

| Baseline | Workload | Mean loop wall ratio [95% CI] | CPU ratio [95% CI] |
|---|---|---:|---:|
| py4cl2-cffi | Two keyword arguments | 3.057 [3.011, 3.106] | 3.056 [3.012, 3.105] |
| py4cl2-cffi | Integer → integer | 1.913 [1.863, 1.981] | 1.916 [1.866, 1.986] |
| py4cl2-cffi | Integer → short string | 1.764 [1.730, 1.801] | 1.765 [1.730, 1.801] |
| py4cl2-cffi-gil | Two keyword arguments | 2.672 [2.589, 2.786] | 2.673 [2.589, 2.788] |
| py4cl2-cffi-gil | Integer → integer | 1.555 [1.487, 1.634] | 1.556 [1.485, 1.633] |
| py4cl2-cffi-gil | Integer → short string | 1.559 [1.524, 1.611] | 1.559 [1.524, 1.611] |

| Baseline | NumPy float32 add → sum, 1,000,000 elements | Mean wall | CPU |
|---|---|---:|---:|
| py4cl2-cffi | Materialize intermediate in CL | 1.314 [1.248, 1.400] | 1.315 [1.249, 1.400] |
| py4cl2-cffi | Keep intermediate in Python | 2.123 [1.920, 2.313] | 2.124 [1.921, 2.318] |
| py4cl2-cffi-gil | Materialize intermediate in CL | 1.354 [1.261, 1.464] | 1.355 [1.263, 1.462] |
| py4cl2-cffi-gil | Keep intermediate in Python | 1.933 [1.705, 2.167] | 1.934 [1.703, 2.167] |

NumPy call percentiles were not measured. The short-string workload covers decimal
strings, not general text throughput. The report summarizes every selected
metric; raw process outputs and individual call traces are kept outside the
repository. Reproduction creates new local observations and statistics.

## Method

Each reported comparison uses 30 independent, fresh-process pairs, with 15
AB and 15 BA orders shuffled using seed 20261226. Both endpoints in a pair use
the same allowed CPU affinity. No successful or unsuccessful measured attempt
was discarded within these final comparisons. All 120 extended small-call processes and the 120 retained NumPy processes completed with
correct results. Extended small calls used CPUs 168/172 and ran in a later time block than NumPy; no causal old/new speedup is inferred. Development experiments informed the implementation and workload
selection; these are exploratory measurements, not a preregistered study.

Small calls use 100 warmup invocations per workload, then 5,000 timed calls to
the same Python functions with identical inputs. Both cache callable handles
before timing. Every output is checked. Mean wall and CPU include the validation
loop; individual-call statistics exclude the assertion. P1, P50 and P99 use nearest ranks 50, 2500 and 4950 of 5000 sorted call times within each process, then are compared at the process-pair level. It is
not the maximum latency. Startup is recorded separately and excluded from tables.

NumPy follows the original upstream add → sum operations: an input of one million
float32 values equal to 2 is added to itself, then summed to 4,000,000. The normal
variant copies the intermediate into CL; the resident variant keeps it in Python.
Each variant has three verified warmups and 30 verified timed operations per
process. Input construction and required copies are included. Raw floating-point
result spellings are retained; numeric equivalence is checked before canonical
analysis. This warmed protocol extends the upstream three-operation test; it
is not presented as an unchanged upstream benchmark.

Both embedded backends count the hosting process's CPU once. The timestamp helper
uses reentrant stack-local POSIX storage. Its controls measured less than 0.002 amortized bytes per
read in the tested environment; monotonicity, ABI, allocation and concurrent-use
contracts are checked. Earlier instrumentation allocated approximately 0.9 KiB
per timestamp and distorted tails. The historical reports remain unchanged;
these tables use new measurements with the corrected clock for both endpoints.

Statistics resample independent process pairs, with 10,000 seeded hierarchical
bootstrap resamples. The 95% intervals are individual, exploratory intervals,
with no correction for 44 comparisons. Calls within one process are not treated
as independent experiments. Shared-host noise and process startup effects remain;
this is one machine, compiler, Python version and workload suite.

## What the confidence intervals mean

For each of the 30 process pairs, divide the baseline's statistic by py4cl3's
matching statistic. The point estimate is the geometric mean of these 30 ratios.
For each of 10000 resamples, draw 30 whole pairs with replacement and recompute
that geometric mean. The interval endpoints are the 2.5th and 97.5th percentiles
of the resampled estimates, using linear interpolation. Seed 20261226 and the
exact analyzer are recorded. The current one-observation-per-pair design makes
the analyzer's inner resampling step trivial.

These are paired percentile-bootstrap confidence intervals, not a t-test,
Wilcoxon test or computed p-value. A lower endpoint above 1 favors py4cl3 for that
individual metric. An interval containing 1 does not establish the direction.
The target is the geometric mean ratio of process-level statistics, not the
latency of a future call. Under the sampling assumptions, repeated intervals
have approximately 95% coverage; this is not a 95% probability that a fixed true
ratio lies inside the particular observed interval. With 30 pairs, one shared
machine and no multiplicity correction, the results remain exploratory.

The original 1.8 million call durations were independently checked against all
360 per-process mean/P1/P50/P99 summaries, and every bootstrap result reproduced
exactly from the original observations. Those raw records remain private and
are not bundled with this report. The commands below generate equivalent
records from fresh runs; host noise means new timings need not match these
published values exactly.

## Implementation and correctness

Native dispatch passes CPython objects directly, without steady-state JSON or
Python source evaluation. The optimized path avoids generic RPC envelopes and
per-call timer creation, reuses bounded diagnostic metadata, caches keyword
objects and reduces FFI wrapper allocations. ASCII strings use exact base-string
copies; Unicode, embedded NUL and unpaired surrogates retain their tested behavior.

Arrays use Python-owned copies, same-request alias reuse and a bounded free-buffer
pool. Retained Python views prevent storage reuse. This is not zero-copy from the
moving CL heap. A captured, verified builtin refcount function prevents later
monkeypatches from making a retained buffer appear free. The changes reduce work
on these paths; the speed ratios do not estimate each optimization's causal share.

The final revision passed 198 regression tests and all 55 application cases over
socket, embedded and the three SHM wait profiles. Native guards cover deadlines,
UNKNOWN without replay, exceptions, GC, release, close, retained arrays and exact
text. A deadline records expiry at a safe boundary; it does not promise to forcibly
preempt arbitrary Python extensions. The [native contracts](docs/EMBEDDED-NATIVE-CONTRACTS.md) describe those limits.

Socket and SHM performance are outside this update. Startup, memory superiority,
large non-ASCII text, callbacks and concurrent-session performance are not
established by these tables. The [original JSON report](experiments/2026-12-26-performance/README.md)
and [first native report](experiments/2026-12-26-native-embedded/README.md) remain
historical baselines; measurements made in different time blocks do not establish
an exact causal old/new speedup.

## Environment and measurement provenance

The shared Linux x86-64 host reported an AMD EPYC 9D64 88-Core Processor and
176 visible logical CPUs. The operating system was CentOS Stream 9, kernel
6.16.1; tools were SBCL 2.2.9, CPython 3.9.25, NumPy 1.26.4 and GCC 11.5.0.
Each comparison used one logical CPU for both endpoints. BLAS/OpenMP thread
counts were 1 and Python hash seed was 0. This identifies the relevant execution
capacity and software, without a hostname or infrastructure affiliation.

Measurement windows below use fixed UTC−6. Small-call windows come from the
supervisor's recorded Unix timestamps. NumPy windows come from the owned log's
creation time and completion-receipt timestamp; exact process start times were
not stored in its manifest. The two small-call comparisons ran concurrently;
the earlier two NumPy comparisons also ran concurrently.

| Comparison | First recorded time (UTC−6) | Completion receipt (UTC−6) | Logical CPU |
|---|---|---|---:|
| Small calls vs py4cl2-cffi | 2026-12-26T22:49:02-06:00 | 2026-12-26T22:50:34-06:00 | 168 |
| Small calls vs py4cl2-cffi-gil | 2026-12-26T22:49:02-06:00 | 2026-12-26T22:50:38-06:00 | 172 |
| NumPy vs py4cl2-cffi | 2026-12-26T22:40:17-06:00 | 2026-12-26T22:42:07-06:00 | 170 |
| NumPy vs py4cl2-cffi-gil | 2026-12-26T22:40:17-06:00 | 2026-12-26T22:42:05-06:00 | 171 |

The baseline source is pinned at `f5c1f0c0792c5fe127a8b58cfa6632540e3d9416`.
Timed small-call source SHA-256 values were checked before every process and
are identical in the reproduction revision:

```text
c96f37caab74731a62aef5c6f4532bf446c3bfd92573d4b1f73f3572b66bfa1b  performance/clock.lisp
faf03989c30cce4f6a91ed6df8f0071a586ddb2dcbfc9a646a0865ed4a749cb5  performance/subject.lisp
72d20b15b0f47906a178629e9641dd7bbd2b0d026c73085e05f8c4b2d0666d77  performance/workloads.py
b7df21cde162d8fcdee765ed2d47c376ba5008e3f78699e82ceeeff9967e8a83  performance/paired.py
8afd9be187ff427e6e7a5c4e34d1bf2524974c2b6855d8c0cd6d52a14049b74e  performance/analyze.py
64d78f6300ecadd5ea21970c89b5e619fb5527f539be48b2bf7ae54597c24269  common-lisp/py4cl3.lisp
ce8b473a3a9e789389fd1999ab09c8792bef02b67928d3539fbc7207ca581702  common-lisp/embedded-native.lisp
46f27824823aca51cbb8c31e7f24f6a57311b85faa1c3565f3505cd2352f9fd6  common-lisp/py4c.lisp
b1f4e5c1761aa5bc2e2ea689396ca5fa39be5c4e1560c130347cf66a0759397c  py4cl3/owner.py
42ddf4374579987377b15e443a118a3aa357a87bf81b8c7820ed70c07f35f133  py4cl3/owner_worker.py
```

The NumPy timed implementation is available at
`9e5bdd3b7e6300301f964ced5d6eae5da2bf04a8`; its supervisor freezes its own
source hashes in each new run's manifest. The extended harness does not alter
native dispatch. No failed or uncertain process was omitted from the reported
final comparisons; all 240 processes completed with correct results.

## Reproduce

Use existing reviewed SBCL, Python, NumPy, matching libpython and Python development
headers. [PREPARATION.md](performance/PREPARATION.md) lists all pinned sources and
explains the explicit approval required to obtain and prepare baseline dependencies.
No benchmark installs Python packages or downloads application assets. From a
clone of this repository, review the plan before preparing dependencies:

```sh
git checkout --detach 5ce35fc7d12d5f58134d175c256ae4fe587414c7
python3 performance/prepare_baselines.py --plan
python3 performance/prepare_baselines.py --prepare \
  --approve 2716aaeaaa623344fb01db448571228831d6d9ed06688a6a7a6afa5891494e54 \
  --dest ../benchmark-env \
  --python /path/to/existing/venv/bin/python \
  --sbcl /path/to/existing/sbcl \
  --headers /path/to/matching/python/include
. ../benchmark-env/env.sh
export PY4CL3_LIBPYTHON=/path/to/matching/libpython3.9.so
```

Use a new output directory for every command. Choose permitted CPU IDs when
those below are unavailable and record the change. These two commands used
the same reviewed environment and ran concurrently on separate logical CPUs:

```sh
python3 performance/paired.py --candidate embedded --baseline py4cl2-cffi \
  --sbcl "$SBCL" --python "$PY4CL3_PYTHON" \
  --baseline-root "$PY4CL3_BENCH_BASELINES" --dependency-root "$PY4CL3_BENCH_DEPENDENCIES" \
  --output ../percentiles-cffi-new --pairs 30 --operations 5000 --cpus 168 --timeout 120
python3 performance/paired.py --candidate embedded --baseline py4cl2-cffi-gil \
  --sbcl "$SBCL" --python "$PY4CL3_PYTHON" \
  --baseline-root "$PY4CL3_BENCH_BASELINES" --dependency-root "$PY4CL3_BENCH_DEPENDENCIES" \
  --output ../percentiles-cffi-gil-new --pairs 30 --operations 5000 --cpus 172 --timeout 120
```

Each command writes all per-process means and percentiles, raw nanosecond samples,
source hashes, randomized pair order, terminal process receipts, and
`comparison.json` with all six small-call time ratios and their confidence intervals.
The paired supervisor uses seed 20261226 and 10000 bootstrap resamples. P95 is also
recorded, but is not among the selected 44 reported metrics.

To repeat the NumPy measurements with their original supervisor, use a separate
checkout of the native revision and the same prepared environment:

```sh
git worktree add --detach ../numpy-native-source 9e5bdd3b7e6300301f964ced5d6eae5da2bf04a8
cd ../numpy-native-source
python3 performance/paired_numpy.py --baseline py4cl2-cffi \
  --sbcl "$SBCL" --python "$PY4CL3_PYTHON" \
  --baseline-root "$PY4CL3_BENCH_BASELINES" --dependency-root "$PY4CL3_BENCH_DEPENDENCIES" \
  --output ../numpy-cffi-new --pairs 30 --cpus 170 --timeout 120
python3 performance/paired_numpy.py --baseline py4cl2-cffi-gil \
  --sbcl "$SBCL" --python "$PY4CL3_PYTHON" \
  --baseline-root "$PY4CL3_BENCH_BASELINES" --dependency-root "$PY4CL3_BENCH_DEPENDENCIES" \
  --output ../numpy-cffi-gil-new --pairs 30 --cpus 171 --timeout 120
```

The NumPy supervisor validates every result as numeric 4000000 before canonical
analysis; raw result spellings remain in its outputs. It produces mean wall/CPU
intervals, not call percentiles. Start the two commands concurrently for the
original arrangement. Their output directories must not already exist.

From the extended-harness checkout, recompute small-call intervals from your
own completed observations without running another backend:

```sh
python3 performance/analyze.py ../percentiles-cffi-new \
  --candidate embedded --baseline py4cl2-cffi --resamples 10000 \
  --output ../percentiles-cffi-recomputed-new.json
python3 performance/analyze.py ../percentiles-cffi-gil-new \
  --candidate embedded --baseline py4cl2-cffi-gil --resamples 10000 \
  --output ../percentiles-cffi-gil-recomputed-new.json
```

The raw samples also allow independent verification of each process's arithmetic
mean and nearest-rank percentiles:

```sh
python3 - ../percentiles-cffi-new <<'VERIFY'
import json, pathlib, sys
root = pathlib.Path(sys.argv[1])
for file in root.glob('round-*.jsonl'):
    for line in file.read_text().splitlines():
        row = json.loads(line)
        if row.get('workload') not in ('small-call', 'keyword-call', 'upstream-str'):
            continue
        raw = root / (file.name + '.' + row['workload'] + '.latencies-ns')
        values = sorted(map(int, raw.read_text().splitlines()))
        assert len(values) == row['operations'] == 5000
        for field, rank in [('p1_s', 50), ('p50_s', 2500), ('p99_s', 4950)]:
            assert abs(values[rank-1] / 1e9 - row[field]) < 5.1e-13
        assert abs(sum(values) / len(values) / 1e9 - row['mean_call_s']) < 5.1e-13
print('PASS: raw means and percentiles match per-process observations')
VERIFY
```

Repeat with the GIL-held output directory. The 5.1 × 10⁻¹³-second tolerance accounts
for the result writer's 12-decimal rounding; seeded bootstrap recomputation from
the same completed observations should match exactly. A rerun on another host
will produce different observations, even when using the same pinned software.

With the existing application prerequisites from [SETUP.md](docs/SETUP.md),
run the regression suite from Common Lisp in the source root:

```lisp
(load "common-lisp/run-tests.lisp")
(py4cl3.tests:check-dependencies)
(py4cl3.tests:run-all)
```

This work was aided by Muse Spark, Codex, and Claude.
