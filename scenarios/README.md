# CL-native application syntax: one scenario per file

These are **tests for syntax review**, not frontend implementations or live
showcases. The `NP`, `PDF`, `PD`, `SNS`, `GO`, `WEB`, `DB`, `MX`, `TEXT-EMBEDDING` and `ML`
packages are proposed thin CL frontends over the underlying libraries/tools.
Their draft exports and rules are in [frontends.json](frontends.json).
The existing public `py:` interface remains unchanged.

Each file has a short `:run` form and explicit `:checks`. Start with the `:run`
form when reviewing the syntax. Every case runs under the selected bridge
session; the harness supplies only fixtures, never substitutes frontend behavior.

- [numpy-linear-solve.lisp](numpy-linear-solve.lisp): solve a matrix equation.
- [pdf-page-text.lisp](pdf-page-text.lisp): scoped PDF lifetime and page text.
- [pandas-query.lisp](pandas-query.lisp): native query macro and CL records.
- [seaborn-summary-chart.lisp](seaborn-summary-chart.lisp): a statistical chart.
- [katago-position-analysis.lisp](katago-position-analysis.lisp): native position syntax and engine analysis.
- [qt-cl-state.lisp](qt-cl-state.lisp): refresh one view after redefining a CL method.
- [duckdb-parquet-query.lisp](duckdb-parquet-query.lisp): bound SQL parameters and CL rows.
- [matrix-room-history.lisp](matrix-room-history.lisp): native Matrix messages, read-only local fixture.
- [text-embedding-nearest.lisp](text-embedding-nearest.lisp): reusable encoder and Python-owned text embeddings.
- [ml-fit-predict.lisp](ml-fit-predict.lisp): a small classifier API.
- [ml-experiment-spec.lisp](ml-experiment-spec.lisp): one macro specification, six experiments, batches of four and two.

## Result and resource contracts

NP/TEXT-EMBEDDING/ML arrays remain Python-owned until explicit `to-array`. PD queries return
new dataframes; `to-records` produces a CL list of plists. Keyword column names
lowercase and map hyphens to underscores, while `pd:column` accepts an exact
string name. Normalized field-name collisions must fail explicitly. SUM ignores
missing values, ROW-COUNT counts selected rows, and descending ordering is stated
in the query. The sales fixture is deliberately small and deterministic.

SNS wraps Seaborn/Matplotlib; `:estimator :sum` and disabled error bars are explicit.
Its save operation closes the owned figure. DB rows are explicit small CL copies.
Connection/document/engine/view/client scoping macros close only their own safe
resources and retain unresolved UNKNOWN work.

TEXT-EMBEDDING matches expose `match-index` and `match-score`. MX message objects expose
`message-id`, `message-body`, `message-sender` and `message-time`; history order is
explicit. GO analysis exposes `candidates` and `winrate`, and ML reports expose
`report-runs`, `run-model`, `run-seed` and `run-metric`. These are native CL records
or objects, not opaque Python dictionaries requiring manual parsing.
The adapter normalizes actual accessor values for the independent assertions.

KataGo is an external engine, not an importable Python library. GO is a proposed
thin interface to its JSON analysis protocol, with engine/model/configuration
provided explicitly. No engine download, initialization or analysis runs in this
submission. GUI work requires a real Qt GUI thread/event loop; a parsed WEB macro
does not prove GUI integration. The Qt test retains its domain object in CL.

The text embedding test requires a pre-provisioned local model and prohibits downloads.
The exact-query match avoids relying on an unverified semantic ranking claim.
ML batches independent model/seed experiments, not training minibatches; Python
could also express this workflow. The CL macro is a reusable specification, not
a claim of faster numerical computation.

## Fixtures and all execution modes

[fixtures.json](fixtures.json) specifies deterministic data and resource plans.
The Matrix case uses only an owned loopback HTTP fixture with GET requests and
fake credentials; it performs no joins or message sends. It tests plaintext room
history, not encryption. Its fixture exposes a sync token and a reverse-order
history response; the frontend returns messages in requested chronological order.
`fixture-path` and `fixture-value` resolve only explicitly supplied test inputs.

KataGo and text embedding assets must have source/version/hash and execution
authorization before a future real run. Library availability is a prerequisite,
not permission to install, import or execute a newly acquired dependency.
All eleven cases are planned for socket, embedded, SHM semaphore, spin and hybrid.
Missing frontends, libraries, assets or GUI support remain PENDING before execution.
There is no silent backend fallback or NOT_APPLICABLE escape for these plans.

## Reader/controller verification

The `.lisp` files are data declarations for the test harness. `defscenario` is a
test declaration, not an application frontend macro. Do not `load` them expecting
an application to run. The provided reader creates empty namespace symbols,
reads source with `*read-eval*` NIL, and never defines or evaluates frontend code.
The controller keeps `:checks` and expected values out of adapter commands.

[manifest.json](manifest.json) is a generated portable cache of the source forms
and assertions. Source digests detect stale files, and the reader regression
checks it against the actual Lisp files. Edit the Lisp files, not the generated
manifest. Refresh using an explicitly trusted SBCL:

```sh
SBCL=/path/to/trusted/sbcl python3 -m conformance.scenarios --refresh
SBCL=/path/to/trusted/sbcl python3 -m unittest -v conformance.test_scenarios
python3 -m conformance.scenarios --profile socket --plan --report test-results/scenarios-socket.json
python3 -m conformance.scenarios --profile embedded --plan --report test-results/scenarios-embedded.json
python3 -m conformance.scenarios --profile shm-hybrid --plan --report test-results/scenarios-shm.json
```

The remaining profiles are `shm-sem` and `shm-spin`. Plans return zero with PENDING
rows; missing adapters without `--plan` return 2. A future authorized adapter
receives the real source form and fixture plan, evaluates it through the frontend
under the chosen session, records actual result/resource observations and emits
form/source/trace receipts. It must not implement a fake frontend in the harness.
The report also requires actual CL/Python process placement and SHM waiting policy.
Oracle witnesses mutation-test the controller only. No production pass is inferred
from those fixtures or from the reader's zero-evaluation syntax check.

Contribution aided by Muse Spark and Codex.

## Initial implementation attempt

The source forms and assertions above remain unchanged. Initial real frontends
are now in `common-lisp/frontends.lisp`; the broader public API remains incomplete.
The owner's single requested test round produced 55 failed application attempts,
including a driver serializer error and one SHM hybrid sequence/cleanup failure.
See [implementation](../docs/APPLICATION-IMPLEMENTATION.md) and
[validation](../docs/VALIDATION.md). No live showcase is established yet.
