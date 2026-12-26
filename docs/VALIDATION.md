# Validation scope

Historical Python integration checkpoint:

- 37 flow/protocol tests: 35 integration flows and 2 envelope checks.
- 40 common value/CALL cases per explicit Python profile: 80 executions.
- 143 isolated component regressions and 42 boundary/import-isolation checks.
- 31 controller/oracle tests counted separately from implementation tests.

These are scoped results, not completion of the full conformance corpus.
The remaining profiles and capabilities retain their pending status. Historical
benchmark and upstream bridge failures are separate targets; these results do
not claim that those failures have been fixed.

Current runtime validation passed 102 Python regression/controller tests and
9 Common Lisp interoperability tests using Python 3.9 and SBCL 2.2.9. Both suites
finished with exit code 0. Common Lisp coverage includes real process identity,
Unicode/NUL and native values, exception recovery, nested callbacks, retained
callback GC, duplicate delivery with reordered JSON keys, multiple outstanding
calls, malformed frames, stale epochs, and UNKNOWN after child-process termination.
An unanswered Lisp-originated request retains roots, rejects premature close,
and emits exactly one wire request without replay.
The publishable source directory itself passed the combined 111-test run in
7.185 seconds, with exit code 0, using Python 3.9.25 and SBCL 2.2.9.
Two independent Lisp/Python pairs are tested separately from routing or shared
multi-producer queue claims.

Test-first expansion validation passed 145 unittest methods with exit code 0:
the prior 111-test selection, 8 existing component-controller tests, 25 new
controller/data-validation methods and 1 real regression rejecting the new
malformed frames in the existing Python codec. The latter does not establish
new session, proxy, array, embedded or SHM behavior. Existing Python and Common
Lisp implementation files were verified byte-for-byte unchanged.

Every new case/profile plan remains PENDING, with zero new product conformance
passes. No long-run new-subject stress test or production benchmark was run.
See `TEST-FIRST.md` for the test-first scope and acceptance requirements.

Public interface v1 test validation passed 164 unittest methods in 12.517 seconds
with exit code 0: the prior 145-method selection, 18 public controller/fixture/
reader tests and one additional superiority-gate regression. SBCL read 764 test
forms with zero evaluations and no PY function implementations. This is a syntax
check, not execution of the proposed public API.

The public contract contains 154 scenarios, 2,316 assertions and 27 normative
rules. Its 144 common scenarios run unchanged across socket, embedded and all
three SHM wait profiles. All 737 applicable case/profile plan executions remain
PENDING, with zero new public API production passes. Existing Python/Common Lisp
implementation files remain byte-identical. See `PUBLIC-INTERFACE.md`.

Application syntax-review validation passed 176 unittest methods in 29.007 seconds
with exit code 0: the prior 164-method selection and 12 new scenario reader/
controller tests. Eleven independent Lisp source files cover NumPy, PDF, pandas,
Seaborn, KataGo, Qt WebEngine, DuckDB, Matrix, text embedding and two ML workflows.
The reader evaluates no frontend forms. All 55 application case/profile plans
remain PENDING; no frontend implementation, model download, engine analysis,
GUI run or real Matrix connection is included. See `../scenarios/README.md`.

Initial application implementation: exactly one validation round was executed.
The existing 176-method regression selection passed in 23.092 seconds, exit 0.
Each of eleven applications was attempted once under each of five profiles.
All 55 attempts failed: 54 encountered a driver trace JSON serialization error
(Lisp lists passed to the legacy vector-only writer); pandas-query under
shm-hybrid encountered stale/out-of-order request rejection followed by a
25-second cleanup timeout. All five profile runners returned 1.

Captured error traces include missing pandas, NumPy, scikit-learn, PyMuPDF,
Matrix SDK and PySide6 packages, and missing provisioned text embedding/KataGo assets.
For 54 attempts they also include an actual sqrt reply with float64 bits
4022000000000000. Those diagnostic replies are not passing application tests
or complete physical-provenance receipts. No application pass, performance
advantage or complete public API conformance is established.

Implementation sources were verified unchanged after the round. No failed case
was retried and no implementation fix was applied after inspecting failures.
The runner classified all cases FAIL (zero UNKNOWN); the hybrid transport's
uncertain in-flight state is still preserved rather than inferred safe from
that classification. Full raw logs remain private. Portable results are in
[implementation-one-round.json](implementation-one-round.json).

The archived initial-round JSON retains the identifiers used by its original
test run; current application names use `text-embedding`.
