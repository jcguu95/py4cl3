# Published observations

Each round JSONL contains the original metrics and validated results. Source/order/outcome manifests accompany each dataset. Private paths and process identifiers were removed; raw backtraces are not included. The original and public file hashes are in ../raw-data-manifest.json.

candidate-full-1 and baseline-full-authorized-1 are the broad corpus, run in separate blocks. Their three independent sessions per mode must not be counted as thirty independent runs. paired-30-* are the later balanced randomized independent pairs and are the primary small-call comparisons.

upstream-authorized-1 adapts the documented NumPy workload and checked string calls. upstream-million-authorized-1 uses the upstream CFFI million-call count with validation in the timed loop. baseline-exact-str-authorized-1 moves validation outside the timed loop and includes only the completed baseline systems; its safe string benchmark follows the original timing method. The original low-level pystr's pointer error was not executed.

hostile/observations.jsonl records driver observations. A driver PASS means an individual operation returned; the enclosing resource/efficiency contract may still fail. hostile-summary.json at the experiment root explains the initial suite, observer correction and added bounded-heap test separately.
