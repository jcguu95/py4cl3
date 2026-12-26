"""Test-first acceptance contracts. No production implementation or adapter.

Operations describe an injectable subject interface, not the eventual public API.
Expected observations stay in the controller; subjects receive only commands.
"""
import copy
import itertools
import math
import random
import struct

from .component_catalog import ComponentCase, DEPENDENCIES as OLD_DEPENDENCIES
from .next_fixtures import codec_fixture, transport_fixture, buffer_fixture

DEPENDENCIES = copy.deepcopy(OLD_DEPENDENCIES)
DEPENDENCIES.update({
    "session": ({"endpoint": "recording", "transport": "recording", "clock": "manual"},
                ["contract", "session"]),
    "allocator": ({"platform": "counting-memory"}, ["contract", "allocator"]),
    "proxy": ({"session": "recording", "ownership": "recording"}, ["contract", "proxy"]),
    "array": ({"buffers": "recording", "allocator": "recording"}, ["contract", "array"]),
    "scheduler": ({"runtime": "thread-recording", "clock": "manual"}, ["contract", "scheduler"]),
    "typed-dispatch": ({"endpoint": "recording", "ownership": "recording"},
                       ["contract", "typed-dispatch", "runtime-library"]),
    "shm": ({"peer": "scripted-memory-peer", "clock": "manual"},
            ["contract", "shm", "platform"]),
    "scientific-workflow": ({}, list(OLD_DEPENDENCIES) + ["session", "proxy", "array", "allocator",
                              "scheduler", "typed-dispatch", "shm", "scientific-workflow", "runtime-library", "platform"]),
})

profiles = {}
for component, (injected, allowed) in DEPENDENCIES.items():
    backends = (["cl", "python"] if component in ("runtime-adapter", "scheduler", "proxy", "array")
                else ["socket", "embedded", "shm"] if component == "scientific-workflow"
                else ["socket", "shm-sem", "shm-spin", "shm-hybrid"] if component == "transport"
                else ["sem", "spin", "hybrid"] if component == "shm"
                else ["cpython"] if component == "typed-dispatch" else ["local"])
    for backend in backends:
        profiles[component + ("-" + backend if backend != "local" else "")] = {
            "component": component, "backend": backend, "capabilities": ["core", "next"],
            "injected_interfaces": injected, "allowed_real_components": allowed,
            "scope": "workflow" if component == "scientific-workflow" else "component",
        }


class NextCase(ComponentCase):
    def __init__(self, component, name, goal, *, stress=False):
        self.value = {"id": component + "/next/" + name, "area": component, "component": component,
                      "goal": goal, "requires": ["core", "next"], "stress": stress,
                      "timeout_seconds": 600 if stress else 20, "steps": [], "checks": []}
        injected, allowed = DEPENDENCIES[component]
        self.step("create_component", component=component, injected_interfaces=injected,
                  allowed_real_components=allowed)

    def step(self, operation, status="ok", **arguments):
        step = super().step(operation, status=status, **arguments)
        if operation.startswith(("exercise_", "decode_fault_")):
            fault = arguments.get("fault", arguments.get("defect"))
            if fault is not None:
                self.check(step, ["data", "exercised_fault"], fault)
        return step

    def result(self, op, result, **args):
        self.expect(self.step(op, **args), result)

    def error(self, op, error, **args):
        self.expect(self.step(op, status="error", **args), error, "error_code")

    def near(self, subject, field, expected, tolerance):
        step = self.step("observe", subject=subject, field=field)
        self.check(step, ["data", "value"], {"value": expected, "absolute_tolerance": tolerance}, "near")

    def bounded(self, subject, field, limit):
        step = self.step("observe", subject=subject, field=field)
        self.check(step, ["data", "value"], limit, "at-most")


cases = []


def save(c):
    cases.append(c.finish())


# Contract: identities are data, never runtime reader/evaluator input.
for field in ("session", "request", "object", "generation", "deadline"):
    for defect in (None, True, -1, "", "a\0b"):
        c = NextCase("contract", field + "-" + repr(defect), 2)
        c.error("validate_identity_field", "InvalidIdentity", field=field, value=defect)
        c.observe("contract", "runtime_calls", 0)
        save(c)
for width in (32, 64):
    for bits in (["00000000", "80000000", "00000001", "7f800000", "7fc00001"] if width == 32 else
                 ["0000000000000000", "8000000000000000", "0000000000000001",
                  "7ff0000000000000", "7ff8000000000001"]):
        c = NextCase("contract", "float-bits-" + bits, 1)
        c.result("roundtrip_typed_scalar", {"width": width, "bits": bits}, width=width, bits=bits)
        save(c)

# Endpoint: enumerate meaningful callback/pin/timeout races, not just happy paths.
for events in itertools.permutations(("pin_ack", "timeout", "completed")):
    c = NextCase("endpoint", "race-" + "-".join(events), 2)
    c.step("submit_request", request="r", target="side_effect", arguments=[], budget_ms=10)
    pinned = completed = False
    timeout_before_pin = False
    invocations = 0
    for event in events:
        if event == "pin_ack":
            pinned = True
            invocations = 0 if timeout_before_pin else 1
        elif event == "timeout" and not completed:
            timeout_before_pin = not pinned
        elif event == "completed" and invocations:
            completed = True
        c.step("inject_endpoint_event", request="r", event=event, result=42)
    c.observe("effects", "invoke_count", invocations)
    c.observe("r", "outcome", "VALUE" if completed else "CANCELLED" if timeout_before_pin else "UNKNOWN")
    c.observe("effects", "unpin_without_terminal_or_death", 0)
    save(c)
for defect in ("wrong-session", "wrong-generation", "wrong-request", "duplicate-terminal",
               "conflicting-terminal", "release-before-pin", "pin-ack-after-cancel"):
    c = NextCase("endpoint", defect, 2)
    c.step("exercise_endpoint_fault", defect=defect, request="r", target="counter", arguments=[])
    c.observe("effects", "wrong_request_completions", 0)
    c.observe("effects", "duplicate_invocations", 0)
    c.observe("effects", "unsafe_unpins", 0)
    c.result("fresh_request", 42, target="constant")
    save(c)

# Bounded long-lived sessions: retired sequences reject, UNKNOWN never retires.
for window in (1, 2, 64):
    for count in (65, 4097, 1000000):
        c = NextCase("session", "lifetime-%s-window-%s" % (count, window), 2, stress=count > 4097)
        c.step("configure_session", live_limit=window, dedup_limit=window,
               retired_rule="monotone-watermark", session="S", generation=1)
        c.step("run_request_train", count=count, max_outstanding=window, target="counter",
               acknowledge_each_terminal=True, duplicate_each=2, starting_sequence=1)
        c.observe("session", "completed_count", count)
        c.observe("session", "side_effect_count", count)
        c.bounded("session", "live_records", window)
        c.bounded("session", "dedup_records", window)
        c.error("deliver_retired_request", "RetiredRequest", sequence=1, session="S", generation=1)
        c.observe("session", "side_effect_count", count)
        c.observe("session", "pinned_after_drain", 0)
        save(c)
for event in ("disconnect", "read-timeout", "write-timeout", "heartbeat-miss", "owner-query-failed"):
    c = NextCase("session", "unknown-" + event, 2)
    c.step("submit_effectful", request="r", sequence=1)
    c.step("inject_session_event", event=event)
    c.observe("r", "outcome", "UNKNOWN")
    c.observe("session", "replay_count", 0)
    c.observe("r", "rooted", True)
    c.error("retire_request", "UnresolvedRequest", request="r")
    c.step("reconnect", session="S", generation=2, replay=False)
    c.observe("session", "replay_count", 0)
    c.step("confirm_original_process_death", evidence="fixture-wait-status")
    c.observe("r", "rooted", False)
    save(c)
for defect in ("old-generation-call", "old-generation-reply", "foreign-session-handle",
               "sequence-wrap", "ack-before-terminal", "ack-past-gap", "conflicting-duplicate",
               "unresolved-window-full", "two-peers-same-request-id", "two-connections-same-session"):
    c = NextCase("session", defect, 2)
    c.step("exercise_session_fault", defect=defect, sessions=["A", "B"], live_limit=2, dedup_limit=2)
    c.observe("session", "cross_session_deliveries", 0)
    c.observe("session", "unresolved_evictions", 0)
    c.observe("session", "duplicate_effects", 0)
    c.bounded("session", "live_records", 2)
    c.bounded("session", "dedup_records", 2)
    c.result("healthy_session_call", 42, session="B")
    save(c)
for seed in (7, 41, 20261226):
    c = NextCase("session", "fairness-seed-" + str(seed), 2, stress=True)
    c.step("run_session_stress", seed=seed, sessions=8, connections=16, calls_per_session=125000,
           max_outstanding=32, slow_session=0, kill_session=1, reorder=True, duplicate_rate=0.25,
           callback_depth=8, scheduler_quantum=32)
    c.observe("session", "healthy_completed", 750000)
    c.observe("session", "wrong_session_results", 0)
    c.observe("session", "unknown_replays", 0)
    c.bounded("session", "max_scheduler_rounds_waited", 16)
    c.bounded("session", "high_water_records_per_session", 64)
    save(c)

# Ownership: release and completion order, stale capabilities, true reachability.
for events in itertools.permutations(("release-a", "release-b", "complete")):
    c = NextCase("ownership", "holders-" + "-".join(events), 3)
    c.step("acquire", object="o", holder="a", token="a")
    c.step("acquire", object="o", holder="b", token="b")
    c.step("pin_call", object="o", request="r")
    for index, event in enumerate(events):
        if event == "complete":
            c.step("unpin_call", object="o", request="r")
        else:
            c.step("release_acquisition", object="o", token=event[-1])
        c.observe("o", "root_needed", index < 2)
    c.observe("effects", "root_drops", ["o"])
    save(c)
for fault in ("duplicate-acquire", "duplicate-release", "foreign-holder-release", "old-generation-release",
              "finalizer-during-call", "resurrection", "root-ack-failure", "lease-expiry-live-peer",
              "repl-history-root", "unknown-disconnect"):
    c = NextCase("ownership", fault, 3)
    c.step("exercise_ownership_fault", fault=fault, object="o", holders=["a", "b"], inflight=1)
    c.observe("effects", "premature_drops", 0)
    c.observe("effects", "foreign_releases_applied", 0)
    c.step("resolve_and_release_all", terminal=True)
    c.observe("ownership", "live_roots", 0)
    c.observe("ownership", "pending_effects", 0)
    save(c)
for seed in (7, 41):
    c = NextCase("ownership", "churn-" + str(seed), 3, stress=True)
    c.step("ownership_churn", seed=seed, objects=100000, holders=4, duplicate_rate=0.5,
           interleave_gc=True, max_inflight=64)
    c.observe("ownership", "premature_drops", 0)
    c.observe("ownership", "double_drops", 0)
    c.observe("ownership", "live_roots", 0)
    c.observe("ownership", "live_tokens", 0)
    save(c)

# Buffers/allocator: validate before mapping, then protect every reachable alias.
for defect in ("negative-dimension", "shape-overflow", "offset-overflow", "stride-overflow",
               "noninteger-shape", "boolean-stride", "stale-generation", "foreign-session",
               "negative-itemsize", "rank-mismatch", "undersized-mapping", "write-readonly"):
    c = NextCase("buffers", "descriptor-" + defect, 3)
    c.error("exercise_invalid_descriptor", "InvalidBuffer", defect=defect, fixture=buffer_fixture(defect), size=64)
    c.observe("allocator", "map_calls", 0)
    c.observe("allocator", "out_of_bounds_accesses", 0)
    save(c)
for release_order in itertools.permutations(("owner", "mapping", "inflight")):
    c = NextCase("buffers", "release-" + "-".join(release_order), 3)
    c.step("buffer_with_mapping_and_call", buffer="b", size=4096)
    for index, holder in enumerate(release_order):
        c.step("release_buffer_holder", holder=holder, buffer="b")
        c.observe("allocator", "free_calls", 1 if index == 2 else 0)
    save(c)
for fault in ("allocation-failure", "map-failure", "double-free", "generation-aba",
              "partial-allocation", "unaligned", "readonly", "resize-while-exported", "zero-size"):
    c = NextCase("allocator", fault, 3)
    c.step("exercise_allocator_fault", fault=fault, alignment=64, byte_limit=8192)
    c.observe("allocator", "invalid_accesses", 0)
    c.observe("allocator", "double_frees", 0)
    c.bounded("allocator", "peak_bytes", 8192)
    c.step("drain_allocator")
    c.observe("allocator", "live_allocations", 0)
    c.observe("allocator", "live_mappings", 0)
    save(c)

# Codec/transport: every split point, corruption before any runtime invocation.
for fault in ("duplicate-json-key", "invalid-utf8", "reader-payload", "unknown-tag", "nan-json",
              "huge-length", "deep-value", "extra-field", "float-width", "invalid-epoch"):
    c = NextCase("codec", fault, 2)
    c.error("decode_fault_fixture", "ProtocolError", fault=fault, fixture=codec_fixture(fault), frame_limit=4096, depth_limit=8)
    c.observe("codec", "evaluation_count", 0)
    c.bounded("codec", "allocated_bytes", 8192)
    save(c)
for fault in ("every-byte-split", "two-coalesced-frames", "eintr", "eagain", "short-write",
              "slow-header", "slow-body", "blocked-writer", "eof-mid-frame", "length-bomb"):
    c = NextCase("transport", fault, 2)
    c.step("exercise_transport_fault", fault=fault, fixture=transport_fixture(fault), deadline_ms=50,
           clock="manual", queue_capacity=2, max_bytes=4096)
    c.observe("transport", "corrupt_deliveries", 0)
    c.observe("transport", "busy_wait_after_deadline", 0)
    c.bounded("transport", "completion_or_error_ms", 50)
    c.bounded("transport", "queued_frames", 2)
    c.bounded("transport", "queued_bytes", 4096)
    c.observe("transport", "unknown_replays", 0)
    save(c)

for text in ('#.(error "must remain data")', "__import__('os').system('must remain data')", "a\0繁體🙂e\u0301"):
    c = NextCase("codec", "literal-data-" + str(len(cases)), 1)
    message = {"kind": "CALL", "request": "r", "target": "identity", "epoch": 1,
               "arguments": [{"type": "string", "value": text}]}
    c.result("codec_roundtrip", message, message=message)
    c.observe("codec", "evaluation_count", 0)
    save(c)

# Python runtime interface: real imports, call binding, exceptions and recovery.
for module, attr, arguments, keywords, result in (
        ("math", "isclose", [1.0, 1.00001], {"rel_tol": 0.001}, True),
        ("builtins", "pow", [2, 10], {}, 1024),
        ("builtins", "sorted", [[3, 1, 2]], {"reverse": True}, [3, 2, 1]),
        ("math", "comb", [100, 2], {}, 4950)):
    c = NextCase("runtime-adapter", "import-call-" + attr, 1)
    c.step("import_module", module=module, alias="m")
    c.result("invoke_attribute", result, module="m", attribute=attr,
             arguments=arguments, keywords=keywords)
    c.observe("runtime", "import_count", 1)
    save(c)
for fault, error in (("missing-module", "ImportError"), ("missing-attribute", "AttributeError"),
                     ("duplicate-positional-keyword", "TypeError"), ("positional-only-keyword", "TypeError"),
                     ("missing-keyword-only", "TypeError"), ("unexpected-keyword", "TypeError"),
                     ("keyword-not-string", "InvalidArgument"), ("callback-exception", "CallbackError"),
                     ("nested-python-exception", "RemoteError")):
    c = NextCase("runtime-adapter", fault, 1)
    c.error("exercise_call_binding", error, fault=fault)
    c.observe("runtime", "side_effects_before_binding", 0)
    c.result("fresh_request", 42, target="constant")
    save(c)
for depth in (1, 8, 32):
    c = NextCase("runtime-adapter", "callback-depth-" + str(depth), 1)
    c.result("nested_callback_chain", depth, depth=depth, originating_runtime="cl",
             alternate_runtime="python", collect_at_each_level=True)
    c.observe("runtime", "thread_violations", 0)
    c.observe("runtime", "leaked_roots", 0)
    save(c)

# Proxies exercise identity, capabilities, descriptors and indexing semantics.
for op, result, args in (
        ("get_attribute", 42, {"attribute": "answer"}),
        ("set_attribute_then_get", "a\0繁體", {"attribute": "label", "value": "a\0繁體"}),
        ("getitem", 30, {"index": -1}),
        ("getitem", [10, 30], {"index": {"slice": [None, None, 2]}}),
        ("setitem_then_get", 99, {"index": 1, "value": 99}),
        ("invoke_method", 60, {"method": "sum", "keywords": {"scale": 1}}),
        ("alias_identity", True, {})):
    c = NextCase("proxy", op + "-" + str(len(cases)), 3)
    c.step("create_python_proxy_fixture", object="o", items=[10, 20, 30], answer=42)
    c.result(op, result, object="o", **args)
    c.step("release_proxy", object="o")
    c.observe("proxy", "live_handles", 0)
    save(c)
for fault in ("released-handle", "foreign-session", "stale-generation", "missing-attribute",
              "property-raises", "index-out-of-range", "unhashable-key", "iterator-raises",
              "release-during-method", "finalizer-reenters", "disconnect-after-mutation"):
    c = NextCase("proxy", fault, 3)
    c.step("exercise_proxy_fault", fault=fault, retain_other_alias=True)
    c.observe("proxy", "unsafe_frees", 0)
    c.observe("proxy", "duplicate_mutations", 0)
    c.result("independent_proxy_call", 42)
    c.step("resolve_and_release_all", terminal=True)
    c.observe("proxy", "live_handles", 0)
    save(c)

# Array byte oracles are computed from scalars, not from the bridge under test.
for dtype, fmt, values in (
        ("int8", "b", [-128, 0, 127]), ("uint8", "B", [0, 1, 255]),
        ("int16", "h", [-32768, 0, 32767]), ("uint16", "H", [0, 1, 65535]),
        ("int32", "i", [-2147483648, 0, 2147483647]), ("uint32", "I", [0, 1, 4294967295]),
        ("int64", "q", [-2**63, 0, 2**63-1]), ("uint64", "Q", [0, 1, 2**64-1]),
        ("float32", "f", [-0.0, 1.25, float("inf")]),
        ("float64", "d", [-0.0, 1.25, float("inf")]), ("bool", "?", [False, True, False])):
    for endian in ("<", ">"):
        c = NextCase("array", dtype + "-" + ("little" if endian == "<" else "big"), 3)
        raw = struct.pack(endian + fmt * 3, *values).hex()
        c.result("roundtrip_array_bytes", {"dtype": dtype, "byte_order": endian, "shape": [1, 3],
                                          "hex": raw}, dtype=dtype, byte_order=endian, shape=[1, 3], hex=raw)
        c.observe("array", "live_exports_after_release", 0)
        save(c)
for layout, shape, strides, offset, result in (
        ("c", [2, 3], [24, 8], 0, [0, 1, 2, 3, 4, 5]),
        ("fortran", [3, 2], [8, 24], 0, [0, 3, 1, 4, 2, 5]),
        ("transpose", [3, 2], [8, 24], 0, [0, 3, 1, 4, 2, 5]),
        ("reverse", [6], [-8], 40, [5, 4, 3, 2, 1, 0]),
        ("broadcast", [2, 3], [0, 8], 0, [0, 1, 2, 0, 1, 2]),
        ("empty", [2, 0, 3], [0, 24, 8], 0, []),
        ("scalar", [], [], 0, [0]),
        ("strided", [3], [16], 0, [0, 2, 4])):
    c = NextCase("array", "layout-" + layout, 3)
    c.result("read_array_view", result, dtype="int64", backing=[0, 1, 2, 3, 4, 5],
             shape=shape, strides=strides, offset=offset, order="logical-c")
    c.observe("array", "out_of_bounds_reads", 0)
    save(c)
for fault in ("object-dtype", "structured-dtype", "dtype-size-mismatch", "shape-overflow",
              "negative-stride-underflow", "overlap-write", "readonly-write", "foreign-buffer",
              "resize-during-call", "gc-during-export", "empty-null-storage", "released-base"):
    c = NextCase("array", fault, 3)
    c.step("exercise_array_fault", fault=fault, reject_unsupported_explicitly=True)
    c.observe("array", "silent_lossy_conversions", 0)
    c.observe("array", "unsafe_accesses", 0)
    c.observe("array", "premature_frees", 0)
    c.step("resolve_and_release_all", terminal=True)
    c.observe("array", "live_exports", 0)
    save(c)

for dtype, little, big in (
        ("float16", "0080003d007c", "80003d007c00"),
        ("complex64", "0000803f000000400000008000000000", "3f800000400000008000000000000000"),
        ("complex128", "000000000000f03f000000000000004000000000000000800000000000000000",
                       "3ff0000000000000400000000000000080000000000000000000000000000000"),
        ("float32-nan-payload", "0100c07f0100c0ff", "7fc00001ffc00001"),
        ("float64-nan-payload", "010000000000f87f010000000000f8ff", "7ff8000000000001fff8000000000001")):
    for endian, raw in (("<", little), (">", big)):
        c = NextCase("array", dtype + "-bits-" + ("little" if endian == "<" else "big"), 3)
        shape = [3] if dtype == "float16" else [2]
        c.result("roundtrip_array_bytes", {"dtype": dtype, "byte_order": endian, "shape": shape, "hex": raw},
                 dtype=dtype, byte_order=endian, shape=shape, hex=raw)
        c.observe("array", "canonicalized_nan_payloads", 0)
        save(c)
for dtype in ("object", "structured", "unicode", "datetime64"):
    c = NextCase("array", "proxy-fallback-" + dtype, 3)
    c.step("array_proxy_fallback", dtype=dtype, reject_lossy_copy=True, retain_identity=True)
    c.observe("array", "proxy_identity_preserved", True)
    c.observe("array", "owner_method_matches_direct_python", True)
    c.observe("array", "silent_lossy_conversions", 0)
    c.step("resolve_and_release_all", terminal=True)
    c.observe("array", "live_exports", 0)
    save(c)

# Scheduling and embedded typed dispatch must respect owning threads and GIL.
for fault in ("callback-on-foreign-thread", "reentrant-wait", "cancel-before-run", "cancel-running",
              "queue-full", "callback-raises", "shutdown-with-unknown", "gc-finalizer-enqueue"):
    c = NextCase("scheduler", fault, 2)
    c.step("exercise_scheduler_fault", fault=fault, queue_capacity=2, callback_depth=8)
    c.observe("scheduler", "wrong_thread_calls", 0)
    c.observe("scheduler", "deadlocks", 0)
    c.observe("scheduler", "unknown_replays", 0)
    c.bounded("scheduler", "queued_tasks", 2)
    c.result("fresh_request", 42, target="constant")
    save(c)
for fault in ("scalar-bits", "integer-overflow", "kwargs-binding", "callback-reentry", "exception-cleanup",
              "gil-contention", "interpreter-teardown", "foreign-interpreter-handle", "unsupported-type"):
    c = NextCase("typed-dispatch", fault, 4)
    c.step("exercise_typed_dispatch", fault=fault, compare_reference="socket", calls=10000,
           conversions="identical", callback_depth=8)
    c.observe("dispatch", "semantic_mismatches", 0)
    c.observe("dispatch", "gil_violations", 0)
    c.observe("dispatch", "json_encodes", 0)
    c.observe("dispatch", "socket_syscalls", 0)
    c.observe("dispatch", "leaked_references", 0)
    save(c)

# SHM: publication ordering, missed wakeups, ABA and stable backing storage.
for fault in ("publish-before-payload", "wraparound", "lost-wakeup", "spurious-wakeup", "peer-dies-holding-slot",
              "stale-slot-generation", "duplicate-doorbell", "consumer-paused", "producer-paused",
              "readonly-mapping", "owner-released-alias-live", "unmap-during-call"):
    c = NextCase("shm", fault, 4)
    c.step("exercise_shm_schedule", fault=fault, slots=2, slot_bytes=4096, deadline_ms=50,
           memory_order="acquire-release", guard_bytes=64, clock="manual")
    c.observe("shm", "torn_reads", 0)
    c.observe("shm", "guard_corruptions", 0)
    c.observe("shm", "duplicate_effects", 0)
    c.observe("shm", "premature_unmaps", 0)
    c.bounded("shm", "slots_in_use", 2)
    c.bounded("shm", "completion_or_error_ms", 50)
    save(c)
for seed in (7, 41, 20261226):
    c = NextCase("shm", "million-exchanges-" + str(seed), 4, stress=True)
    c.step("shm_stress", seed=seed, requests=1000000, slots=2, payload_bytes=[0, 1, 63, 4096],
           duplicate_rate=0.25, yield_at_each_publication=True, guard_bytes=64)
    c.observe("shm", "verified_exchanges", 1000000)
    for field in ("torn_reads", "guard_corruptions", "lost_exchanges", "duplicate_effects", "live_mappings"):
        c.observe("shm", field, 0)
    save(c)

# Managed GC is optional: unsupported policy must reject, never silently collect.
for root in ("none", "repl-history", "retained-callback", "inflight", "exported-array", "unknown-call"):
    c = NextCase("gc-policy", "cycle-root-" + root, 3)
    c.step("managed_cycle", objects=["a", "b", "c"], edges=[["a", "b"], ["b", "c"], ["c", "a"]], root=root)
    c.step("collect_managed")
    c.observe("gc", "reachable_collected", 0)
    c.observe("gc", "collected", ["a", "b", "c"] if root == "none" else [])
    c.step("resolve_and_release_all", terminal=True)
    c.step("collect_managed")
    c.observe("gc", "live_objects", 0)
    save(c)
for fault in ("partial-snapshot", "mutation-during-snapshot", "epoch-mismatch", "missing-participant",
              "unmanaged-object", "resurrection", "finalizer-raises"):
    c = NextCase("gc-policy", fault, 3)
    c.step("exercise_gc_fault", fault=fault)
    c.observe("gc", "reachable_collected", 0)
    c.observe("gc", "collection_from_unconfirmed_snapshot", 0)
    save(c)

# End-to-end scientific tests are separate from isolated component acceptance.
# The reference README scenario is pinned in docs/TEST-FIRST.md; numeric oracle
# checks its harmonic oscillator and an independent linear ODE variant.
for fault in ("none", "callback-exception", "gc-between-callbacks", "retained-callback",
              "second-session", "reverse-array-input", "readonly-array", "disconnect-during-ode"):
    c = NextCase("scientific-workflow", "ode-plot-" + fault, 1)
    c.step("start_cl_python_workflow", isolation="independent-processes", sessions=2,
           modules=["numpy", "scipy.integrate", "matplotlib"], plotting_backend="Agg")
    c.step("run_readme_ode_workflow", reference="py4cl2-readme", fault=fault, callback_language="cl",
           use_keywords=True, return_rank=2, plot=True)
    times = [i * 2 * math.pi / 19 for i in range(20)]
    if fault in ("callback-exception", "disconnect-during-ode"):
        c.observe("workflow", "fault_outcome", "CallbackError" if fault == "callback-exception" else "UNKNOWN")
        c.step("recover_without_replay", fault=fault, create_fresh_workflow=True)
        c.step("run_readme_ode_workflow", reference="py4cl2-readme", fault="none", callback_language="cl",
               use_keywords=True, return_rank=2, plot=True)
    c.observe("workflow", "readme_shape", [20, 2])
    c.near("workflow", "readme_values", [[math.cos(t), -math.sin(t)] for t in times], 5e-7)
    c.observe("workflow", "readme_plot_lines", 2)
    c.observe("workflow", "readme_plot_x", list(range(20)))
    c.near("workflow", "readme_plot_y", [[math.cos(t) for t in times], [-math.sin(t) for t in times]], 5e-7)
    c.observe("workflow", "pdf_signature_hex", "25504446")
    c.observe("workflow", "xlabel", "Time")
    c.observe("workflow", "wrong_session_results", 0)
    c.observe("workflow", "unknown_replays", 0)
    c.step("solve_independent_linear_ode", y0=[1.0, 2.0], times=[0.0, 0.25, 0.5, 1.0],
           derivative="cl callback: dy/dt = [1, -2]", solver="scipy.integrate.odeint",
           keywords={"rtol": 1e-10, "atol": 1e-12}, return_dtype="float64")
    c.observe("workflow", "linear_shape", [4, 2])
    c.bounded("workflow", "linear_max_abs_error", 1e-8)
    c.near("workflow", "linear_values", [[1.0, 2.0], [1.25, 1.5], [1.5, 1.0], [2.0, 0.0]], 1e-8)
    c.observe("workflow", "callback_count_positive", True)
    c.observe("workflow", "plot_lines", 2)
    c.observe("workflow", "png_signature_hex", "89504e470d0a1a0a")
    c.observe("workflow", "png_nonempty", True)
    c.step("resolve_and_release_all", terminal=True)
    for field in ("live_handles", "live_exports", "live_callbacks", "unresolved_requests"):
        c.observe("workflow", field, 0)
    save(c)


for fault in ("module-cache", "module-shadowing", "keyword-unicode", "keyword-order",
              "callable-object", "bound-method", "iterator-exhaustion", "context-manager-error",
              "repl-state-after-error", "retained-callback-after-origin-return"):
    c = NextCase("runtime-adapter", "repl-" + fault, 1)
    c.step("exercise_repl_fixture", fault=fault, cycles=128)
    c.observe("runtime", "semantic_mismatches", 0)
    c.observe("runtime", "wrong_module_resolutions", 0)
    c.observe("runtime", "leaked_handles_after_release", 0)
    c.result("fresh_request", 42, target="constant")
    save(c)

for component in ("contract", "endpoint", "ownership", "buffers", "allocator", "codec", "proxy", "array",
                  "scheduler", "runtime-adapter", "typed-dispatch", "transport", "gc-policy"):
    c = NextCase(component, "bounded-churn-million", 3 if component in ("buffers", "allocator", "proxy", "array") else 4,
                 stress=True)
    c.step("run_bounded_component_churn", operations=1000000, warmup_operations=4096, seed=41,
           max_live=64, resource_limit_bytes=16777216, inject_failure_every=257,
           gc_every=31, duplicate_every=7, no_unknown_replay=True)
    c.observe(component, "verified_operations", 1000000)
    c.observe(component, "wrong_results", 0)
    c.observe(component, "unsafe_frees", 0)
    c.observe(component, "unknown_replays", 0)
    c.bounded(component, "peak_live_records", 64)
    c.bounded(component, "peak_owned_bytes", 16777216)
    c.step("drain_component")
    c.observe(component, "live_resources", 0)
    save(c)


c = NextCase("scientific-workflow", "thousand-repl-workflows", 1, stress=True)
c.step("run_scientific_churn", iterations=1000, sessions=4, seed=41, fault_every=17,
       modules=["numpy", "scipy.integrate", "matplotlib.pyplot"], plotting_backend="Agg",
       callback_language="cl", gc_between_calls=True, release_each_plot=True,
       recover_using_fresh_fixture=True, no_unknown_replay=True)
c.observe("workflow", "verified_workflows", 1000)
c.observe("workflow", "wrong_session_results", 0)
c.observe("workflow", "unknown_replays", 0)
c.bounded("workflow", "max_numeric_error", 5e-7)
c.bounded("workflow", "peak_handles", 64)
c.step("resolve_and_release_all", terminal=True)
c.observe("workflow", "live_resources", 0)
save(c)


def scheduled_actions(seed, rounds=128):
    """Reproducible command schedules for subject stress drivers (not a subject)."""
    rng = random.Random(seed)
    choices = ["submit", "duplicate", "ack", "collect", "release", "yield"]
    return [{"action": rng.choice(choices), "session": rng.randrange(8), "sequence": i + 1}
            for i in range(rounds)]
