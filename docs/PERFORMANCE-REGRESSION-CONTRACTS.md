# Performance regression contracts

These hostile tests specify required behavior for the public runtime. They are
separate from the previously validated functional suite and are expected to
expose current defects. A passing benchmark does not replace these contracts.

Run from Common Lisp after configuring the existing Python environment and SBCL:

```lisp
(load "performance/run.lisp")
(py4cl3.benchmarks:run-hostile)
```

The Python entrypoint is `conformance.test_performance_regressions`. The runner
never installs packages or downloads assets. It requires SBCL, an existing Python
environment with NumPy, and the CPython shared library for embedded mode.
`SBCL`, `PY4CL3_PYTHON`, and `PY4CL3_LIBPYTHON` can select those existing tools.
The Linux CL wait test also uses an existing C compiler (`CC`, `cc`, or `gcc`) to
compile the repository's small sleep observer in the receipt directory. This is
test instrumentation, not a downloaded library or a production runtime change.

The seven test methods cover four groups:

- **Array materialization:** socket, embedded, and three SHM waiting profiles
  return 2727, 2728, 16384, and 131072 elements of float64, float32, and int64,
  both contiguous and strided. Every value and the final shape are checked in
  CL. The first two sizes straddle the current JSON value-node boundary;
  arrays that fit within the transport budget must not fail merely because
  each numeric element consumes several JSON nodes. A separate embedded input
  contract reproduces the original million-element float32 `np:add` → `np:sum`
  workload, including passing the same CL vector as both operands. It requires
  the correct result 4,000,000 under a 512 MiB SBCL dynamic-space budget. The
  logical raw input operands total 8,000,000 bytes; 512 MiB is an intentionally
  generous future acceptance budget, not a claim about the current feature.
  The owned process has a 30-second safety deadline and core dumps disabled.
  A fatal allocator/GC exit is a test failure, never a numeric speed result.
- **Socket reads:** a real owned loopback worker handles multiple small frames
  and larger frames. Its actual SocketIO read calls are counted. The generous
  budget permits two reads per frame plus one per 4 KiB received; it rejects a
  syscall for every byte. All replies and sequence numbers must remain correct.
- **Notifications:** real owned POSIX semaphores exercise successful wakeup and
  deadline expiration. Python's actual sleeps are observed. A separate native
  observer records the CL process's nanosleep and clock_nanosleep calls without
  changing their behavior. A positive control must be observed before the
  production result can be assessed. Notification waits must use bounded
  blocking or deliberate spinning rather than a fixed positive polling sleep.
  No assertion depends on a machine-specific wall-time threshold.
- **Lifetime:** after 1000 requests the default retained diagnostic trace must
  contain at most 256 entries. This is an explicit future default budget,
  approximately 50 KiB for these small request/reply pairs, rather than an
  allowance proportional to lifetime calls. A reachable callable must still
  work after full CL GC. Closing 64 embedded sessions must not add Runtime
  entries to the interpreter's session registry.

Driver JSON `status: PASS` means the observed operations produced correct
results; the enclosing unittest still checks the stronger regression contract.
The tests use neither skips nor expected failures to turn known defects green.
Failures remain failures until the runtime satisfies the contract.

Receipts record source SHA-256 values, exact commands, process IDs, per-case
observations and logs. Set `PY4CL3_HOSTILE_RECEIPTS` to retain them in a chosen
location. Uncertain requests are recorded as UNKNOWN and are never replayed.
No production fix is included with these test specifications.
