# Performance baseline — 2026-12-26

**Current py4cl3 is substantially slower than the matched py4cl2 and py4cl2-cffi baselines in small calls.** SHM spin has some latency wins, with higher CPU use. Large-array transfer and bounded diagnostics also need work. This experiment is our North Star for improving those results.

![Latency and CPU comparisons](comparison.svg)

Ratios above 1 favor py4cl3. CPU in the last column is candidate / baseline; lower is better.

| Comparison | Workload | Wall speedup | 95% interval | Candidate CPU / baseline |
|---|---|---:|---:|---:|
| socket / py4cl2 | small-call | 0.078× | 0.073–0.084 | 10.18× |
| embedded / py4cl2-cffi | small-call | 0.083× | 0.079–0.086 | 12.08× |
| embedded / py4cl2-cffi-gil | small-call | 0.077× | 0.074–0.081 | 12.92× |
| shm-spin / py4cl2 | small-call | 1.043× | 0.959–1.139 | 1.50× |
| shm-spin / py4cl2 | keyword-call | 1.450× | 1.337–1.570 | 1.14× |
| shm-spin / py4cl2 | upstream-str | 1.282× | 1.127–1.412 | 1.20× |

Each comparison uses 30 independent fresh-process pairs, balanced and randomized between candidate-first and baseline-first. Intervals use 10,000 bootstrap resamples. All 720 measured results in these pairs were correct. Scalar SHM spin's interval includes 1, so it does not establish a win. Keyword/string latency wins use about 14%/20% more CPU. The machine had other workloads; CPU affinity and paired ordering control some variation, and the measurements remain specific to this environment.

The full corpus separately exercised five candidate profiles and three baseline profiles, with three sessions and ten repeated samples per profile. The candidate produced 2,919 successful measurement records, 2,172 ERROR records and three UNKNOWN records. The ERROR count includes terminal summaries and is not a count of independent defects. All nine baseline sessions completed, with 129 successful metric groups and no failures. Samples within a session are not independent replications. Socket stopped on the large-array timeout, so its later workloads have no measurements.

The original documented million-element float32 `np:add` → `np:sum` workload returned the correct 4,000,000 in both baselines. Average normal/resident times were approximately 196/87 ms for py4cl2 and 5.6/4.0 ms for CFFI. All five candidate modes exhausted the default 1 GiB CL heap while encoding the two inputs; they have **no valid array timing**. Python-to-CL array copying also reaches the old JSON parser's node limit at 2,728 elements. Failures are preserved, not converted into infinite speed ratios.

Seven hostile test methods now cover array boundaries and bounded heap use, socket reads, notification waiting, trace retention, and embedded-session cleanup. The observed union is 85 failing assertions across the initial suite, a corrected native wait observer, and the added heap test. This is not a claim that the final seven-method file was run once as a single passing suite. No failures are skipped or marked expected. [Contracts](../../docs/PERFORMANCE-REGRESSION-CONTRACTS.md) and [observations](hostile-summary.json) describe the evidence.

## Reproduce

Follow [REPRODUCE.md](REPRODUCE.md) for exact immutable source revisions, commands, fixed dependency sources and environment. [source-revisions.json](source-revisions.json) maps each experiment to the source bytes actually executed. The source snapshots were committed after measurement; their relevant file hashes were checked against the run manifests. The bridge production code is unchanged from commit `3514b73c903c7d44b64e6c15756942b6477f6c4e`.

- [Environment](environment.json)
- [Raw observations and original/public checksums](raw-data-manifest.json)
- [Paired results](paired-public-summary.json)
- [Recomputed statistics check](statistics-reproduction-check.json)
- [Why embedded small calls are slower](ROOT-CAUSE.md)
- [Next improvements and acceptance criteria](NORTH-STAR.md)

Metrics, validated outputs, source hashes and order are preserved. Machine-private paths, process IDs, work handles and raw backtraces were removed. Original private receipts remain available to the owner. Published observations should stay immutable; future improvements belong in a new dated experiment with new source commits.

This work was aided by Muse Spark, Codex, and Claude.
