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
