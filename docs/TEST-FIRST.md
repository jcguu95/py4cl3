# Test-first acceptance for a better CL / Python environment

This change adds tests, hostile input data and acceptance controllers only.
It does not implement sessions, proxies, array conversion, embedded dispatch or
shared-memory delivery. Existing implementation files remain unchanged. New
contracts are PENDING until real subjects produce independently audited traces.
Passing a controller mutation test is not passing a missing component.

The goal is functional coverage and clear practical improvement over py4cl2;
API and CFFI compatibility are not required. Rust remains deferred.

## The application comes first

The reference is the **Quick Demonstration** in
[digikar99/py4cl2 README at bc495041](https://github.com/digikar99/py4cl2/blob/bc495041b490163537df7c8112dbad20cfc40fbe/README.md#quick-demonstration).
The read README SHA-256 is
`3ff6bee3b505ef3395ec65a7433c2920874561a819088e4e362fc940059f67ed`.
Its model is dy₀/dt = y₁, dy₁/dt = −y₀, initial state [1, 0], with 20
NumPy linspace times from 0 to 2π. It calls SciPy odeint using a CL callback,
returns shape [20, 2], plots two columns, labels the x axis “Time”, saves a PDF
and shows the figure. The test uses cos(t), −sin(t) as an independent numerical
oracle; differentiating these two functions verifies the stated initial-value
problem. No bridge output supplies its own expected numeric values.

The automatic scenario uses a headless plotting backend, checks the actual
curve data and PDF signature, and separately solves a linear ODE with exact
sample values, keyword tolerances, a CL callback, a [4, 2] float64 result and
PNG output. Fault variants cover callback errors, retained callbacks, GC,
read-only and reversed inputs, two sessions and disconnect during integration.
After an uncertain effect, recovery uses a fresh fixture without replaying it.
A thousand-workflow scenario checks bounded resources across repeated REPL use.
Interactive window display and final public API ergonomics require a later real
REPL demonstration; headless image output does not establish either.

Scientific scenarios are workflow tests. They must never masquerade as isolated
component tests. Missing NumPy, SciPy or Matplotlib yields PENDING at the plan
stage; no package installation or upstream code execution is performed here.

## Components and boundaries

Each case starts and destroys exactly one subject. `next_catalog.DEPENDENCIES`
sets its allowed imports and required recording/manual interface substitutes.
A loaded full endpoint cannot pass as a proxy, allocator or ownership unit.
CL and Python runtime, scheduler, proxy and array profiles remain distinct;
socket, embedded, semaphore, spin and hybrid paths cannot substitute for one
another. The scientific workflow alone permits composed components.

The generated manifest provides case IDs, steps, assertions, dependency rules,
source hashes, profile selection and stress classification. It supplements the
existing catalogs rather than relabeling their historical passes. Coverage:

- **allocator**: 10 independent scenarios.
- **array**: 57 independent scenarios.
- **buffers**: 19 independent scenarios.
- **codec**: 14 independent scenarios.
- **contract**: 36 independent scenarios.
- **endpoint**: 14 independent scenarios.
- **gc-policy**: 14 independent scenarios.
- **ownership**: 19 independent scenarios.
- **proxy**: 19 independent scenarios.
- **runtime-adapter**: 27 independent scenarios.
- **scheduler**: 9 independent scenarios.
- **scientific-workflow**: 9 independent scenarios.
- **session**: 27 independent scenarios.
- **shm**: 15 independent scenarios.
- **transport**: 11 independent scenarios.
- **typed-dispatch**: 10 independent scenarios.

Total: 310 scenarios, 3753 assertions, 27 profiles; 25 stress scenarios.

## Required subject behavior and fault schedules

The operation names are a **test-driver interface**, not a proposed product API.
Drivers must translate commands into real calls to the selected component.
They must not import catalogs, read expected checks, manufacture observations,
or execute another component to cover a missing subject. `exercise_*` commands
must report `data.exercised_fault` and preserve a raw event trace showing the
specified fault, not merely return zero for every error counter.

- Contract: preserve scalar bits and identity types; reject invalid descriptors
  before invocation. Empty, boolean, negative and embedded-NUL identities are
  deliberately outside the new identity contract.
- Endpoint/session: pin acknowledgement precedes execution. Enumerated
  pin/timeout/completion permutations include impossible early completion,
  late completion and cancellation before invocation. Request retirement uses
  bounded live and dedup windows plus a monotone watermark; below-watermark
  requests reject instead of executing. Sequence wrap, gaps, conflicting
  duplicates, reused IDs, reconnect generations and foreign handles are tested.
  Unresolved UNKNOWN requests remain rooted and unretired; socket closure,
  timeout or failed health query is not authoritative process-death evidence.
- Multi-session stress: eight sessions, sixteen connections, deterministic seeds,
  slow and dead peers, reordering, duplicates and callbacks. Healthy sessions
  must progress with bounded scheduler rounds and without cross-session results.
- Ownership/buffers/allocator: all release-order permutations; aliases and
  in-flight calls retain storage. Late revision effects, resurrection, failures,
  finalizers and generations cannot cause premature frees or double drops.
  Raw invalid descriptors must fail before mapping. Drained fixture resources
  reach zero; externally reachable UNKNOWN work is never “drained” by eviction.
- Codec/transport: actual invalid P4J1 bytes, every frame split point, coalescing,
  short writes, EINTR/EAGAIN, partial EOF, oversized length, stalled readers and
  writers. Quoted reader/code strings remain literal data. A structurally valid
  stale epoch belongs to session validation, not the context-free codec.
  Manual clocks make deadline assertions deterministic. Zero counters alone do
  not demonstrate progress: drivers must retain the attempted I/O and outcome.
- Runtime/proxy: module imports, keyword binding, positional-only and keyword-only
  errors, bound methods, properties, indexing, slicing, mutation, iterator and
  context-manager errors, retained callbacks and recovery. Binding failures must
  precede side effects. Cross-session/stale/released handles cannot resolve to
  a different object. A property error cannot poison an independent proxy.
- Arrays: exact signed/unsigned integer, boolean, half/single/double float and
  complex bytes in both endian orders, negative zero and NaN payloads; scalar,
  empty, C/Fortran, transpose, reverse, broadcast and strided layouts. Shape,
  stride and span validation precedes access. Read-only/overlap writes, resize,
  GC and release while exported cannot invalidate reachable storage. Unsupported
  copied dtypes must reject explicitly; object/structured/Unicode/datetime
  arrays need an identity-preserving proxy fallback for owner-side operations.
- Scheduler/typed dispatch: owning-thread execution, reentrant callback waits,
  bounded queues, GIL acquisition, interpreter teardown and reference cleanup.
  Typed dispatch must match socket semantics while making zero JSON encodes and
  zero socket calls. It cannot “speed up” by omitting conversions or callbacks.
- SHM: acquire/release publication, slot generations and wraparound, lost and
  spurious wakeups, paused/dead producer or consumer, guard bytes and aliases.
  No torn read, double execution or premature unmap is permitted. Semaphore,
  spin and hybrid waits have separate profiles.
- Optional managed GC: rooted/unrooted cycles, immutable consistent snapshots,
  mutation epochs, missing participants and finalizer errors. Incomplete
  snapshots cannot authorize collection. Unsupported policies must reject
  explicitly, not silently drop reachable objects.

Million-operation churn fixtures use bounded live sets, injected allocation or
protocol failures, GC, duplicates and reproducible seeds. A 600-second **case**
timeout is an execution ceiling, not a performance target. Session/shm/ownership
fixtures also specify their own long-run trains or schedules. The test controller
bounds child output and stops only its newly created case process group on
failure. Deadline expiry is UNKNOWN, not FAIL-as-proof-of-no-effect; never retry
an UNKNOWN run. Preserve its receipt and start only separately identified work.

## Run and audit

No new dependency is required to test the controllers. From the repository root:

```sh
python3 -m unittest -v conformance.test_next conformance.test_benchmark_contract
python3 -m conformance.next_runner --profile session --plan --report test-results/session-plan.json
python3 -m conformance.next_runner --profile array-cl --plan --report test-results/array-plan.json
```

A plan returns zero with every applicable row PENDING. Without `--plan` and
without an adapter, exit code 2 signals pending work. With an explicitly selected,
trusted real subject, add `--adapter executable arguments` **last**. The existing
controller supplies commands without expected results, rejects missing/duplicate
observations and invalid JSON/UTF-8, and saves bounded reports atomically.
The new validator additionally checks subject, scope, backend, import boundaries,
interface substitution and source/trace SHA-256 evidence. These digests are
syntactic checks, not proof that a subject is honest: audit the real source,
loaded modules and retained raw trace before accepting product evidence.
A satisfying oracle fixture is used only to mutation-test the judge.

## Performance and superiority gate

`benchmark_contract.py` is a test-only judge. It runs no implementation and
contains no production benchmark result. Its predeclared workloads are small
calls, callbacks, large arrays, strided arrays and the ODE/plot workflow. Both
py4cl2 and the socket reference are required baselines. API differences are
handled by future workload drivers; operations, numerical results, conversion,
array access and callback work must match. Do not import or execute a downloaded
baseline or dependency merely to satisfy this plan.

Before any benchmark can unlock, every new case/profile pair must have a real
production PASS, with functionality and reliability accepted separately. Record
immutable candidate/baseline sources, exact runtime/dependency versions, machine
and affinity settings, actual process identities, raw traces and samples.
Timing includes conversions, data access and all CL/Python participant CPU;
embedded execution counts shared-process CPU once. Check returned data and
plot output before comparing time. Include tail latency, throughput and warmup
policy. Never compare copied access on one side to unread zero-copy storage on
the other, or exclude a server's CPU.

Use at least 20 balanced candidate-first/baseline-first pairs per workload,
baseline and repeat, across three independent repeats. Keep all measured pairs;
predeclare operations, payloads and sample policy before collection. Reject
missing, duplicate, non-finite, mismatched or censored samples. The seeded paired
log bootstrap computes a 95% interval with 2,000 resamples. Each workload and
repeat permits at most 5% regression in wall time, total CPU and p99, and no
throughput loss over 5%. Each repeat must demonstrate both an embedded and SHM
workload with at least 20% wall-time improvement, no CPU increase and at least
20% throughput improvement, using the conservative interval endpoints, against
**each** baseline. An aggregate average cannot hide a regressing workload or
one unsuccessful repeat.

These are preregistered practical thresholds, not a proof of universal dominance.
Noise, dependence among samples, startup amortization and the chosen workloads
must be assessed with the raw receipts. Functionality, reliability, controller
correctness, benchmark results and upstream acceptance remain separate claims.

Contribution aided by Muse Spark and Codex.

The proposed public API is now specified by the versioned contract and CL forms
in [PUBLIC-INTERFACE.md](PUBLIC-INTERFACE.md). Those rules are authoritative for
the public surface; this older catalog retains component/protocol scope. The
benchmark judge additionally requires every public case/mode pair to pass.
