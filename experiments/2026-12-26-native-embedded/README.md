# Native embedded baseline — 2026-12-26

Embedded calls now pass CPython objects directly, with **no JSON or Python source eval** in ordinary dispatch. The native contracts and all application modes pass. **This implementation is still slower than CFFI** in the matched small-call and NumPy measurements below.

![Native embedded comparisons](comparison.svg)

| Baseline | Workload | Native median µs | Baseline median µs | Baseline / native | 95% interval |
|---|---|---:|---:|---:|---:|
| py4cl2-cffi | keyword-call | 9.191 | 5.248 | 0.572× | 0.566–0.580 |
| py4cl2-cffi | small-call | 7.535 | 3.486 | 0.448× | 0.425–0.466 |
| py4cl2-cffi | upstream-str | 8.857 | 3.277 | 0.378× | 0.372–0.384 |
| py4cl2-cffi-gil | keyword-call | 9.272 | 4.717 | 0.506× | 0.496–0.515 |
| py4cl2-cffi-gil | small-call | 11.965 | 3.227 | 0.296× | 0.275–0.321 |
| py4cl2-cffi-gil | upstream-str | 8.906 | 3.078 | 0.340× | 0.330–0.349 |

Ratios above 1 favor py4cl3. Each comparison has 30 independent balanced, randomized fresh-process pairs, 5,000 calls per workload and 10,000 bootstrap resamples. All 120 processes and 360 measured results were correct, with no failure or UNKNOWN. CPU and p99 also favor the baselines; their intervals and per-process metrics are in [comparisons.json](comparisons.json). Medians and geometric paired ratios are different summaries.

The matched scalar gap is about 2.23× against ordinary CFFI and 3.38× against its GIL-held variant. The [older JSON experiment](../2026-12-26-performance/README.md) had roughly 12–13× gaps. These experiments ran in different time blocks on a shared machine; this is not a controlled causal estimate of an exact old/new speedup.

The original million-element float32 add → sum case now returns the correct 4,000,000 in all three fresh processes per backend. Native median normal/resident times are 17.45/7.88 ms; CFFI is 8.27/2.12 ms. The earlier JSON heap failure is resolved for embedded, but this is not a performance win. Each process performs three operations per variant; these repeated blocks are exploratory, not the primary paired confidence intervals. [Upstream results](upstream-summary.json).

[Validation](validation.json): 193 regression tests, 55 application cases over all five profiles, and 10 native guarded observations passed. The native test forbids CL/Python JSON and source-eval entrypoints after initialization. It checks exact scalars, Unicode/NUL, exceptions and recovery, object references across GC/release/64 closes, explicit copies, strided arrays and a million-element float32 workflow under a 512 MiB CL heap. [Contracts](../../docs/EMBEDDED-NATIVE-CONTRACTS.md).

## What changed

The embedded backend uses CPython APIs for argument/result conversion, cached callable invocation, attributes, indexing and Python exceptions. Session-owned references keep proxies alive; release and close decref them. Diagnostic traces store bounded metadata. Typed float32/float64/int64/complex buffers copy into Python-owned storage, and explicit array returns copy through the buffer protocol with shape/dtype/stride handling. Typed CL arrays are NumPy arrays in native dispatch; ordinary sequences remain lists/tuples. This is an explicit-copy path, not CL-heap zero-copy.

All source files were fixed at `d9a19517a653b7514bd4b5e3213fc06d2a578e92` before these performance measurements. [Source hashes](source-revisions.json) and [raw observations](raw-data-manifest.json) identify what ran. The old result folder is unchanged. A later [compatibility patch](compatibility.json) at `820e3d56201c541fe2c10adb83eaad686bfc9442` preserves float16/non-native-endian numeric copies, empty/scalar arrays and safe precision errors. Its native contracts were verified separately; the performance table still measures d9a1951.

## Reproduce

Use [REPRODUCE.md](REPRODUCE.md), including the same pinned source preparation and the complete commands. To run the native tests from CL with existing dependencies:

```lisp
(load "performance/run.lisp")
(py4cl3.benchmarks:run-embedded-native)
```

The main README's `(py4cl3.tests:run-all)` now includes these native contracts. No benchmark or test silently downloads dependencies. [Recomputed statistics](statistics-reproduction-check.json) match the published intervals from sanitized data.

## Next

The remaining source-level costs include the generic outer argument tuple, repeated C API crossings, type conversion and session bookkeeping. Their individual time shares have not been profiled. Next isolate a direct cached-callable hot path that avoids the generic RPC envelope, then consider typed scalar specialization and a compiled C adapter if needed. Keep the current no-JSON, ownership, exception and array tests, and compare wall time and total CPU with the same paired operations. Retained Python arrays or explicit stable buffers can avoid repeated input copies; a zero-copy design requires its own lifetime contract.

This work was aided by Muse Spark, Codex, and Claude.
