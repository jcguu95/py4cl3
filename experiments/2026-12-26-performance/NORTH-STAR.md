# North Star

Keep this baseline immutable. Publish later measurements in new folders, retaining the same Python work, conversion endpoints, result checks and pinned baselines.

1. Make every valid array case correct, including the 2,728-element boundary, strided results, and million-element inputs within a bounded heap. Introduce bounded binary/buffer transport instead of expanding each element into JSON.
2. Make socket reads scale with frames/chunks rather than bytes. The current 14,745-byte test performs 14,745 read operations.
3. Use notification-driven waiting with deadlines. Remove the measured 1 ms polling sleep from both sides; avoid trading all idle CPU for latency.
4. Bound retained traces and release closed embedded session registrations. Reachable handles must survive GC; released resources must converge.
5. Remove expression parsing and JSON from the small embedded call path. Use cached callables and typed dispatch, then repeat the matched CFFI comparison.

First pass the hostile functional/resource contracts. Then improve per-workload latency, participant CPU and tail latency under the same paired experiment. A latency win with worse CPU is a tradeoff, not overall superiority. Missing or incorrect results remain failures. Never rewrite earlier observations to imply a stronger claim.
