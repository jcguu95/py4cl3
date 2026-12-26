"""Transport-independent black-box scenarios; fixtures are specified in README."""
import copy
import random

COMMON = ["core", "callbacks", "ownership", "buffer-copy"]
profiles = {
    "embedded": {"placement": "embedded", "transport": "direct",
                 "runtimes": ["CL1", "Python1"],
                 "capabilities": COMMON + ["buffer-borrow", "buffer-shared"]},
    "socket": {"placement": "independent", "transport": "unix-socket",
               "runtimes": ["CL1", "Python1"],
               "capabilities": COMMON + ["isolated", "framing", "backpressure"]},
    "shm-sem": {"placement": "independent", "transport": "shm", "waiting": "semaphore",
                "runtimes": ["CL1", "Python1"],
                "capabilities": COMMON + ["isolated", "buffer-shared", "shm", "backpressure", "framing"]},
    "shm-spin": {"placement": "independent", "transport": "shm", "waiting": "spin",
                 "runtimes": ["CL1", "Python1"],
                 "capabilities": COMMON + ["isolated", "buffer-shared", "shm", "backpressure", "framing"]},
    "shm-hybrid": {"placement": "independent", "transport": "shm", "waiting": "hybrid",
                   "runtimes": ["CL1", "Python1"],
                   "capabilities": COMMON + ["isolated", "buffer-shared", "shm", "backpressure", "framing"]},
    "network": {"placement": "independent", "transport": "loopback-tls",
                "runtimes": ["CL1", "Python1"],
                "capabilities": COMMON + ["isolated", "network", "framing", "backpressure"]},
    "mesh": {"placement": "independent", "transport": "unix-socket",
             "runtimes": ["CL1", "CL2", "Python1", "Python2", "Node1"],
             "capabilities": COMMON + ["isolated", "mesh", "framing", "backpressure"]},
    "managed-gc": {"placement": "independent", "transport": "unix-socket",
                   "runtimes": ["CL1", "Python1"],
                   "capabilities": COMMON + ["isolated", "managed-gc"]},
    "modularity": {"placement": "independent", "transport": "unix-socket",
                   "runtimes": ["CL1", "Python1", "Node1"],
                   "capabilities": COMMON + ["isolated", "module-boundaries"]},
    "hostile-shm": {"placement": "independent", "transport": "shm", "waiting": "semaphore",
                    "runtimes": ["CL1", "Python1"],
                    "capabilities": COMMON + ["isolated", "shm", "buffer-shared", "framing",
                                              "backpressure", "immutable-storage"]},
}


def integer(value):
    return {"type": "integer", "decimal": str(value)}


def string(value):
    return {"type": "string", "value": value}


class Case:
    def __init__(self, name, area, requires=()):
        self.value = {"id": name, "area": area, "requires": ["core", *requires],
                      "timeout_seconds": 12, "steps": [], "checks": []}
        self.step("open", fixtures="v1", limits={"queue_capacity": 2, "frame_bytes": 4096,
                                                 "decoded_bytes": 8192, "nested_depth": 8})

    def step(self, operation, status="ok", **arguments):
        identifier = "s" + str(len(self.value["steps"]))
        self.value["steps"].append({"id": identifier, "op": operation, "args": arguments})
        self.check(identifier, ["status"], status)
        return identifier

    def check(self, step, path, expected, operator="equal"):
        self.value["checks"].append({"step": step, "path": path, "operator": operator,
                                    "expected": expected})

    def expect(self, step, expected, field="result"):
        self.check(step, ["data", field], expected)

    def observe(self, subject, field, expected):
        self.expect(self.step("observe", subject=subject, field=field), expected, "value")

    def finish(self):
        self.step("close", mode="drain")
        return self.value


cases = []


def save(case):
    cases.append(case.finish())


# Values use canonical tags; float bits retain negative zero and NaN class.
values = [("false", {"type": "boolean", "value": False}),
          ("true", {"type": "boolean", "value": True}),
          ("null-python", {"type": "null", "kind": "python-none"}),
          ("null-js", {"type": "null", "kind": "js-null"}),
          ("undefined-js", {"type": "null", "kind": "js-undefined"}),
          ("empty-list", {"type": "list", "items": []}),
          ("empty-tuple", {"type": "tuple", "items": []}),
          ("empty-map", {"type": "map", "entries": []}),
          ("empty-bytes", {"type": "bytes", "hex": ""}),
          ("all-bytes", {"type": "bytes", "hex": bytes(range(256)).hex()}),
          ("nested", {"type": "list", "items": [integer(0),
                        {"type": "tuple", "items": [string("x"), {"type": "boolean", "value": False}]}]}),
          ("typed-map-keys", {"type": "map", "entries": [[integer(1), string("number")],
                                                           [string("1"), string("text")]]})]
for number in [0, 1, -1, 2**31-1, 2**31, -2**31-1, 2**53-1, 2**53+1,
               2**63-1, 2**63, -2**63-1, 2**127+19, -(2**127+19)]:
    values.append(("integer-" + str(number), integer(number)))
for label, value in [("empty", ""), ("unicode", "繁體中文🙂e\u0301"),
                     ("nul", "a\0b"), ("quoting", "'\"\\\n\r\t"),
                     ("reader-payload", "#.(error \"must not execute\")"),
                     ("python-payload", "__import__('os').system('must-not-execute')")]:
    values.append(("string-" + label, string(value)))
for bits in ["00000000", "80000000", "00000001", "3fa00000", "7f800000", "ff800000", "7fc00000"]:
    values.append(("float32-" + bits, {"type": "float32", "bits": bits}))
for bits in ["0000000000000000", "8000000000000000", "0000000000000001",
             "3ff4000000000000", "7ff0000000000000", "fff0000000000000", "7ff8000000000000"]:
    values.append(("float64-" + bits, {"type": "float64", "bits": bits}))
for label, value in values:
    c = Case("values/" + label, "values")
    c.expect(c.step("call", target="identity", arguments=[value]), value)
    # A new owner-side container defeats input-object identity shortcuts.
    c.expect(c.step("call", target="describe_received", arguments=[value]),
             {"type": "map", "entries": [[string("received"), value]]})
    c.observe("fixtures", "evaluation_side_effects", 0)
    save(c)

for label, target, arguments, result in [
        ("positional", "add", [integer(20), integer(22)], integer(42)),
        ("empty-arguments", "constant", [], integer(42)),
        ("missing-arguments", "add", [], "ArgumentError"),
        ("unknown-callable", "missing", [], "UnknownCallable")]:
    c = Case("calls/" + label, "calls")
    error = isinstance(result, str)
    c.expect(c.step("call", status="error" if error else "ok", target=target,
                    arguments=arguments), result, "error_code" if error else "result")
    c.expect(c.step("call", target="constant", arguments=[]), integer(42))
    save(c)
c = Case("calls/keywords-reordered", "calls")
c.expect(c.step("call", target="subtract", arguments=[], keywords={"b": integer(22), "a": integer(64)}), integer(42))
save(c)

# GC boundaries: paired positive/negative reachability and in-flight ownership.
for rooted in [False, True]:
    c = Case("gc/callback-cycle-" + ("rooted" if rooted else "unrooted"), "gc", ["managed-gc"])
    c.step("managed_object", object="A", owner="CL1")
    c.step("managed_object", object="B", owner="Python1")
    c.step("managed_edge", source="A", target="B", present=True, kind="python-proxy")
    c.step("managed_edge", source="B", target="A", present=True, kind="callback-capture")
    if rooted:
        c.step("local_root", object="A", present=True, kind="repl-history")
    c.step("collect_local", runtime="CL1", full=True)
    c.step("collect_local", runtime="Python1", full=True)
    c.step("collect_managed")
    c.observe("managed", "live_objects", ["A", "B"] if rooted else [])
    c.observe("managed", "collected_objects", [] if rooted else ["A", "B"])
    save(c)
c = Case("gc/drop-last-proxy-during-call", "gc", ["ownership"])
c.step("export_object", object="o", owner="Python1", holder="CL1", token="t1")
c.step("submit_object", request="r", object="o", token="t1", barrier="entered")
c.step("wait_barrier", barrier="entered")
c.step("drop_proxy", object="o", holder="CL1")
c.step("collect_local", runtime="CL1", full=True)
c.step("flush_cleanup")
c.step("collect_local", runtime="Python1", full=True)
c.observe("o", "destroyed", False)
c.step("release_barrier", barrier="entered")
c.expect(c.step("await", request="r"), integer(42))
c.step("collect_local", runtime="Python1", full=True)
c.observe("o", "bridge_pinned", False)
save(c)
c = Case("gc/root-removed-between-collections", "gc", ["managed-gc"])
for obj, owner in [("A", "CL1"), ("B", "Python1")]:
    c.step("managed_object", object=obj, owner=owner)
c.step("managed_edge", source="A", target="B", present=True)
c.step("managed_edge", source="B", target="A", present=True)
c.step("local_root", object="A", present=True)
c.step("collect_managed")
c.observe("managed", "live_objects", ["A", "B"])
c.step("local_root", object="A", present=False)
c.step("collect_managed")
c.observe("managed", "live_objects", [])
c.observe("managed", "collected_objects", ["A", "B"])
save(c)
c = Case("gc/edge-added-before-sweep", "gc", ["managed-gc"])
for obj in ["root", "target"]:
    c.step("managed_object", object=obj, owner="Python1")
c.step("local_root", object="root", present=True)
c.step("begin_managed_collection", barrier="before-sweep")
c.step("wait_barrier", barrier="before-sweep")
c.step("managed_edge", source="root", target="target", present=True)
c.step("release_barrier", barrier="before-sweep")
c.step("finish_managed_collection")
c.observe("managed", "live_objects", ["root", "target"])
save(c)
c = Case("gc/transfer-inflight-prevents-premature-free", "gc", ["ownership"])
c.step("export_object", object="o", owner="Python1", holder="CL1", token="t1")
c.step("begin_transfer", object="o", source="CL1", destination="Python1", token="t2", barrier="before-acquire")
c.step("wait_barrier", barrier="before-acquire")
c.step("release", object="o", holder="CL1", token="t1")
c.step("collect_local", runtime="Python1", full=True)
c.observe("o", "destroyed", False)
c.step("release_barrier", barrier="before-acquire")
c.step("finish_transfer", object="o", token="t2")
c.expect(c.step("call_object", object="o", token="t2", holder="Python1"), integer(42))
save(c)
c = Case("gc/finalizer-under-foreign-lock", "gc", ["ownership"])
c.step("export_object", object="o", owner="Python1", holder="CL1", token="t1")
c.step("hold_runtime_lock", runtime="Python1", lock="gil", barrier="gil-held")
c.step("wait_barrier", barrier="gil-held")
c.step("drop_proxy", object="o", holder="CL1")
c.step("collect_local", runtime="CL1", full=True)
c.observe("cleanup", "blocking_calls_from_finalizers", 0)
c.step("release_barrier", barrier="gil-held")
c.step("flush_cleanup")
c.observe("o", "remote_acquisitions", 0)
save(c)
c = Case("gc/shared-storage-after-moving-gc", "gc", ["buffer-shared"])
c.step("allocate_buffer", buffer="b", size=4, hex="01020304", policy="shared", access="read-only")
c.step("retain_buffer", buffer="b", holder="Python1", token="bt1")
c.step("release_buffer", buffer="b", holder="CL1")
c.step("collect_local", runtime="CL1", full=True, pressure_bytes=8388608)
c.expect(c.step("call_buffer", target="byte_sum", buffer="b", holder="Python1"), integer(10))
c.observe("b", "invalid_native_accesses", 0)
c.step("release_buffer", buffer="b", holder="Python1", token="bt1")
c.observe("b", "reusable", True)
save(c)
c = Case("gc/lease-expiry-preserves-local-root", "gc", ["ownership"])
c.step("export_object", object="o", owner="Python1", holder="CL1", token="t1")
c.step("local_root", object="o", present=True)
c.step("expire_lease", holder="CL1")
c.step("collect_local", runtime="Python1", full=True)
c.observe("o", "destroyed", False)
save(c)
c = Case("gc/stale-release-cannot-drop-new-object", "gc", ["isolated", "ownership"])
c.step("export_object", object="old", owner="Python1", holder="CL1", token="old-token")
c.step("restart_peer", peer="Python1")
c.step("export_object", object="new", owner="Python1", holder="CL1", token="new-token", reuse_numeric_id=True)
c.step("release", status="error", object="old", holder="CL1", token="old-token")
c.step("collect_local", runtime="Python1", full=True)
c.expect(c.step("call_object", object="new", token="new-token"), integer(42))
c.observe("new", "remote_acquisitions", 1)
save(c)

# More SHM crash, layout, and reuse boundaries than a latency benchmark exercises.
c = Case("shm/crash-before-publication", "shm", ["shm"])
c.step("pause_publication", request="r", after="partial-payload")
c.step("submit", request="r", target="increment", arguments=[])
c.step("wait_barrier", barrier="partial-payload")
c.step("terminate_peer", peer="producer", signal="KILL")
c.expect(c.step("await", request="r"), "NOT_ACCEPTED", "outcome")
c.observe("counter", "value", 0)
c.observe("requests", "automatic_replays", 0)
save(c)
c = Case("shm/crash-after-commit-before-response", "shm", ["shm"])
c.step("submit", request="r", target="increment", arguments=[], pause_at="after-commit-before-reply")
c.step("wait_barrier", barrier="after-commit-before-reply")
c.step("terminate_peer", peer="consumer", signal="KILL")
c.expect(c.step("await", request="r"), "UNKNOWN", "outcome")
c.observe("counter", "value", 1)
c.observe("requests", "automatic_replays", 0)
save(c)
c = Case("shm/retired-slot-old-response", "shm", ["shm"])
c.step("capture_response", request="old")
c.step("retire_queue", create_new_epoch=True, reuse_slot_index=True)
c.step("submit", request="new", target="constant", arguments=[])
c.step("deliver_captured_response", request="old")
c.expect(c.step("await", request="new"), integer(42))
c.observe("queues", "stale_response_consumptions", 0)
save(c)
for defect in ["layout-version", "segment-too-small", "atomic-misalignment", "non-lock-free-atomics", "two-producers"]:
    c = Case("shm/reject-" + defect, "shm", ["shm"])
    c.expect(c.step("attach_queue", status="error", corrupt=defect), "UnsupportedLayout", "error_code")
    c.observe("queues", "published_requests", 0)
    save(c)
c = Case("shm/retained-mapping-blocks-generation-reuse", "shm", ["shm", "buffer-shared"])
c.step("allocate_buffer", buffer="b", size=4, hex="01020304", policy="shared")
c.step("retain_buffer", buffer="b", holder="Python1", token="bt1")
c.step("release_buffer", buffer="b", holder="CL1")
c.step("expire_lease", holder="Python1")
c.step("try_reuse_segment", buffer="b", replacement_hex="aabbccdd")
c.observe("b", "reused_while_mapped", False)
c.observe("b", "hex", "01020304")
save(c)
c = Case("calls/async-completion-order", "calls")
for name, result in [("a", 20), ("b", 22)]:
    c.step("submit", request=name, target="barrier_value", arguments=[integer(result)], barrier=name)
    c.step("wait_barrier", barrier=name)
for name, result in [("b", 22), ("a", 20)]:
    c.step("release_barrier", barrier=name)
    c.expect(c.step("await", request=name), integer(result))
c.observe("requests", "completion_order", ["b", "a"])
save(c)
for error in ["ZeroDivisionError", "ValueError", "TypeError", "UnicodeError"]:
    c = Case("errors/" + error, "errors")
    c.step("set_state", name="sentinel", value=integer(42))
    s = c.step("call", status="error", target="raise_error", arguments=[string(error), string("marker-繁體")])
    c.expect(s, error, "language_type")
    c.expect(s, "marker-繁體", "message")
    c.expect(s, "raise_error", "traceback_function")
    c.expect(c.step("get_state", name="sentinel"), integer(42))
    c.expect(c.step("call", target="add", arguments=[integer(20), integer(22)]), integer(42))
    save(c)
c = Case("errors/side-effect-before-exception", "errors")
c.step("call", status="error", target="increment_then_fail", arguments=[])
c.observe("counter", "value", 1)
c.expect(c.step("call", target="constant", arguments=[]), integer(42))
save(c)
for depth in [1, 3, 8]:
    c = Case("callbacks/nested-" + str(depth), "callbacks", ["callbacks"])
    c.expect(c.step("call", target="bounce", arguments=[integer(depth), integer(42)]), integer(42))
    c.observe("callbacks", "completed_depth", depth)
    c.observe("requests", "inflight", 0)
    save(c)
c = Case("callbacks/error-recovery", "callbacks", ["callbacks"])
c.step("call", status="error", target="callback_raises", arguments=[])
c.expect(c.step("call", target="bounce", arguments=[integer(1), integer(42)]), integer(42))
c.observe("requests", "inflight", 0)
save(c)
c = Case("callbacks/both-peers-initiate", "callbacks", ["callbacks"])
for name, peer in [("a", "CL1"), ("b", "Python1")]:
    c.step("submit", request=name, caller=peer, target="barrier_bounce", arguments=[integer(42)], barrier=name)
    c.step("wait_barrier", barrier=name)
for name in ["a", "b"]:
    c.step("release_barrier", barrier=name)
    c.expect(c.step("await", request=name), integer(42))
save(c)

for label, held in [("explicit-release", False), ("retain-survives-source-release", True)]:
    c = Case("ownership/" + label, "ownership", ["ownership"])
    c.step("export_object", object="o", owner="Python1", holder="CL1", token="t1")
    if held:
        c.step("retain", object="o", holder="CL1", token="t2")
    c.step("release", object="o", holder="CL1", token="t1")
    c.observe("o", "remote_acquisitions", 1 if held else 0)
    c.observe("o", "bridge_pinned", held)
    save(c)
for label, operation, expected in [
        ("duplicate-retain", "retain", 2), ("duplicate-release", "release", 0)]:
    c = Case("ownership/" + label, "ownership", ["ownership"])
    c.step("export_object", object="o", owner="Python1", holder="CL1", token="t1")
    for _ in range(2):
        c.step(operation, object="o", holder="CL1", token="t2" if operation == "retain" else "t1", operation_token="op1")
    c.observe("o", "remote_acquisitions", expected)
    save(c)
c = Case("ownership/transfer-before-release", "ownership", ["ownership"])
c.step("export_object", object="o", owner="Python1", holder="CL1", token="t1")
c.step("retain", object="o", holder="Python1", token="t2")
c.step("release", object="o", holder="CL1", token="t1")
c.expect(c.step("call_object", object="o", holder="Python1", token="t2"), integer(42))
c.observe("o", "premature_destructions", 0)
save(c)
c = Case("ownership/release-during-call", "ownership", ["ownership"])
c.step("export_object", object="o", owner="Python1", holder="CL1", token="t1")
c.step("submit_object", request="r", object="o", token="t1", barrier="entered")
c.step("wait_barrier", barrier="entered")
c.step("release", object="o", holder="CL1", token="t1")
c.observe("o", "bridge_pinned", True)
c.step("release_barrier", barrier="entered")
c.expect(c.step("await", request="r"), integer(42))
c.observe("o", "bridge_pinned", False)
save(c)
c = Case("ownership/local-root-survives-release", "ownership", ["ownership"])
c.step("export_object", object="o", owner="Python1", holder="CL1", token="t1")
c.step("local_root", object="o", present=True)
c.step("release", object="o", holder="CL1", token="t1")
c.step("collect_local", runtime="Python1")
c.observe("o", "destroyed", False)
save(c)
c = Case("ownership/weak-proxy-cache", "ownership", ["ownership"])
c.step("export_object", object="o", owner="Python1", holder="CL1", token="t1")
c.step("drop_proxy", object="o", holder="CL1")
c.step("collect_local", runtime="CL1")
c.step("flush_cleanup")
c.observe("o", "remote_acquisitions", 0)
save(c)
c = Case("ownership/finalizer-no-blocking", "ownership", ["ownership"])
c.step("pause_delivery", channel="cleanup")
c.step("export_object", object="o", owner="Python1", holder="CL1", token="t1")
c.step("drop_proxy", object="o", holder="CL1")
c.step("collect_local", runtime="CL1")
c.observe("cleanup", "blocking_calls_from_finalizers", 0)
c.step("resume_delivery", channel="cleanup")
c.step("flush_cleanup")
c.observe("o", "remote_acquisitions", 0)
save(c)
for fault in ["wrong-holder", "wrong-epoch", "unknown-object", "expired-token"]:
    c = Case("ownership/reject-" + fault, "ownership", ["ownership"])
    c.step("export_object", object="o", owner="Python1", holder="CL1", token="t1")
    s = c.step("call_object", status="error", object="o", token="t1", corrupt=fault)
    c.expect(s, "InvalidReference", "error_code")
    c.observe("counter", "value", 0)
    save(c)

for size in [0, 1, 64, 4096, 65536]:
    c = Case("buffers/copy-" + str(size), "buffers", ["buffer-copy"])
    c.step("allocate_buffer", buffer="b", size=size, pattern="index-mod-251", policy="copy")
    c.expect(c.step("call_buffer", target="byte_sum", buffer="b"), integer(sum(i % 251 for i in range(size))))
    c.observe("b", "out_of_bounds_accesses", 0)
    save(c)
c = Case("buffers/copy-does-not-alias", "buffers", ["buffer-copy"])
c.step("allocate_buffer", buffer="b", size=4, hex="01020304", policy="copy")
c.step("call_buffer", target="retain_and_mutate", buffer="b", replacement_hex="05060708")
c.observe("b", "hex", "01020304")
save(c)
for policy in ["borrow", "shared"]:
    c = Case("buffers/" + policy + "-read", "buffers", ["buffer-" + policy])
    c.step("allocate_buffer", buffer="b", size=4, hex="01020304", policy=policy, access="read-only")
    c.expect(c.step("call_buffer", target="byte_sum", buffer="b"), integer(10))
    save(c)
c = Case("buffers/borrow-cannot-retain", "buffers", ["buffer-borrow"])
c.step("allocate_buffer", buffer="b", size=4, hex="01020304", policy="borrow")
c.expect(c.step("call_buffer", target="byte_sum", buffer="b"), integer(10))
c.expect(c.step("retain_buffer", status="error", buffer="b"), "BorrowExpired", "error_code")
c.observe("b", "retained_holders", 0)
save(c)
c = Case("buffers/shared-retention-and-reuse", "buffers", ["buffer-shared"])
c.step("allocate_buffer", buffer="b", size=4, hex="01020304", policy="shared", access="read-only")
c.step("retain_buffer", buffer="b", holder="Python1", token="bt1")
c.step("release_buffer", buffer="b", holder="CL1")
c.observe("b", "reusable", False)
c.expect(c.step("call_buffer", target="byte_sum", buffer="b", holder="Python1"), integer(10))
c.step("release_buffer", buffer="b", holder="Python1", token="bt1")
c.observe("b", "reusable", True)
save(c)
c = Case("buffers/lease-expiry-does-not-reuse-mapping", "buffers", ["buffer-shared"])
c.step("allocate_buffer", buffer="b", size=4, hex="01020304", policy="shared")
c.step("retain_buffer", buffer="b", holder="Python1", token="bt1")
c.step("expire_lease", holder="Python1")
c.observe("b", "mapped_holders", ["Python1"])
c.observe("b", "reusable", False)
save(c)
c = Case("buffers/read-only-write-rejected", "buffers", ["buffer-shared"])
c.step("allocate_buffer", buffer="b", size=4, hex="01020304", policy="shared", access="read-only")
c.expect(c.step("call_buffer", status="error", target="mutate", buffer="b"), "ReadOnlyBuffer", "error_code")
c.observe("b", "hex", "01020304")
save(c)
c = Case("buffers/single-writer-visible", "buffers", ["buffer-shared"])
c.step("allocate_buffer", buffer="b", size=4, hex="01020304", policy="shared", writer="Python1")
c.step("call_buffer", target="mutate", buffer="b", replacement_hex="05060708")
c.observe("b", "hex", "05060708")
save(c)
for fault in ["negative-offset", "negative-length", "overflow", "past-end", "wrong-segment",
              "stale-generation", "dtype-size-mismatch", "stride-overflow"]:
    c = Case("buffers/reject-" + fault, "buffers", ["buffer-shared"])
    c.step("allocate_buffer", buffer="b", size=64, pattern="index-mod-251", policy="shared")
    c.expect(c.step("call_buffer", status="error", target="byte_sum", buffer="b", corrupt=fault), "InvalidBuffer", "error_code")
    c.observe("b", "out_of_bounds_accesses", 0)
    save(c)
c = Case("buffers/no-silent-shared-to-copy", "buffers", ["buffer-copy"])
c.step("negotiate", disable=["buffer-shared"])
c.expect(c.step("allocate_buffer", status="error", buffer="b", size=4, policy="shared",
                allow_copy=False), "UnsupportedCapability", "error_code")
save(c)

for phase in ["queued", "accepted", "executing"]:
    c = Case("cancellation/" + phase, "cancellation")
    c.step("submit", request="r", target="barrier_increment", arguments=[], pause_at=phase)
    c.step("wait_barrier", barrier=phase)
    c.step("cancel", request="r")
    c.observe("r", "cancellation", "CANCELLED" if phase == "queued" else "CANCEL_REQUESTED")
    c.observe("counter", "value", 0)
    if phase != "queued":
        c.step("release_barrier", barrier=phase)
        c.expect(c.step("await", request="r"), "COMPLETED", "outcome")
        c.observe("counter", "value", 1)
    else:
        c.expect(c.step("await", request="r"), "CANCELLED", "outcome")
    save(c)
c = Case("cancellation/timeout-is-not-stop", "cancellation")
c.step("submit", request="r", target="barrier_increment", arguments=[], barrier="entered", budget_ms=10)
c.step("wait_barrier", barrier="entered")
c.step("advance_clock", milliseconds=11)
c.expect(c.step("await", request="r"), "UNKNOWN", "outcome")
c.observe("requests", "inflight", 1)
c.step("release_barrier", barrier="entered")
c.expect(c.step("await", request="r"), "COMPLETED", "outcome")
c.observe("counter", "value", 1)
save(c)
c = Case("cancellation/buffer-pinned-until-terminal", "cancellation", ["buffer-shared"])
c.step("allocate_buffer", buffer="b", size=64, pattern="index-mod-251", policy="shared")
c.step("submit_buffer", request="r", target="barrier_byte_sum", buffer="b", barrier="entered", budget_ms=10)
c.step("wait_barrier", barrier="entered")
c.step("advance_clock", milliseconds=11)
c.expect(c.step("await", request="r"), "UNKNOWN", "outcome")
c.step("release_buffer", buffer="b", holder="CL1")
c.observe("b", "reusable", False)
c.step("release_barrier", barrier="entered")
c.expect(c.step("await", request="r"), integer(sum(i % 251 for i in range(64))))
c.observe("b", "reusable", True)
save(c)

for phase in ["before-accept", "after-commit-before-reply"]:
    c = Case("failure/disconnect-" + phase, "failure", ["isolated"])
    c.step("submit", request="r", target="increment", arguments=[], pause_at=phase)
    c.step("wait_barrier", barrier=phase)
    c.step("disconnect", peer="Python1")
    c.expect(c.step("await", request="r"), "NOT_ACCEPTED" if phase == "before-accept" else "UNKNOWN", "outcome")
    c.observe("counter", "value", 0 if phase == "before-accept" else 1)
    c.observe("requests", "automatic_replays", 0)
    save(c)
c = Case("failure/peer-crash-host-survives", "failure", ["isolated"])
c.step("terminate_peer", peer="Python1", signal="KILL")
c.observe("CL1", "alive", True)
c.expect(c.step("call", status="error", target="constant", arguments=[]), "SessionFailed", "error_code")
save(c)
c = Case("sessions/restart-invalidates-old-handle", "sessions", ["isolated", "ownership"])
c.step("export_object", object="old", owner="Python1", holder="CL1", token="t1")
c.step("restart_peer", peer="Python1")
c.step("export_object", object="new", owner="Python1", holder="CL1", token="t2", reuse_numeric_id=True)
c.expect(c.step("call_object", status="error", object="old", token="t1"), "InvalidReference", "error_code")
c.expect(c.step("call_object", object="new", token="t2"), integer(42))
save(c)
c = Case("sessions/close-drains-accepted-call", "sessions")
c.step("submit", request="r", target="barrier_value", arguments=[integer(42)], barrier="entered")
c.step("wait_barrier", barrier="entered")
c.step("begin_close", mode="drain")
c.expect(c.step("submit", status="error", request="late", target="constant", arguments=[]), "SessionDraining", "error_code")
c.step("release_barrier", barrier="entered")
c.expect(c.step("await", request="r"), integer(42))
c.step("finish_close")
c.observe("requests", "inflight", 0)
save(c)
for fault in ["truncated-header", "truncated-body", "oversized-frame", "unknown-opcode",
              "wrong-version", "wrong-session", "duplicate-request", "wrong-response-id"]:
    c = Case("framing/" + fault, "framing", ["framing"])
    c.step("inject_frame", corruption=fault, target="increment")
    c.step("flush_delivery")
    c.observe("protocol", "violations", 0 if fault == "duplicate-request" else 1)
    c.observe("counter", "value", 1 if fault in ["duplicate-request", "wrong-response-id"] else 0)
    c.observe("protocol", "out_of_bounds_accesses", 0)
    save(c)
c = Case("backpressure/control-progress", "backpressure", ["callbacks", "backpressure"])
c.step("saturate_work_queues", both_directions=True)
c.expect(c.step("call", target="nested_control_bounce", arguments=[integer(42)]), integer(42))
c.step("flush_cleanup")
c.observe("queues", "reserved_control_progress", True)
c.step("release_work_queues")
c.observe("requests", "lost", 0)
save(c)
for point in ["before-wait", "after-arm-before-sleep", "after-sleep", "spin-to-block"]:
    c = Case("shm/wakeup-" + point, "shm", ["shm"])
    c.step("schedule_notification", point=point)
    c.expect(c.step("call", target="constant", arguments=[]), integer(42))
    c.observe("queues", "lost_notifications", 0)
    c.observe("queues", "duplicate_consumptions", 0)
    save(c)
c = Case("shm/wrap-and-reuse", "shm", ["shm"])
c.step("exchange_sequence", count=257, capacity=2, initial_sequence=2**64-3)
c.observe("queues", "completed", 257)
c.observe("queues", "incorrect_results", 0)
c.observe("queues", "premature_reuse", 0)
save(c)
c = Case("shm/partial-publication", "shm", ["shm"])
c.step("pause_publication", after="header", request="r")
c.step("submit", request="r", target="increment", arguments=[])
c.observe("counter", "value", 0)
c.step("resume_publication", request="r")
c.expect(c.step("await", request="r"), integer(1))
save(c)
for fault in ["authentication", "ungranted-callable", "decoded-allocation-limit", "nesting-limit"]:
    c = Case("security/" + fault, "security", ["network"] if fault == "authentication" else [])
    c.expect(c.step("attack", status="error", corruption=fault), "Unauthorized" if fault in
                    ["authentication", "ungranted-callable"] else "ResourceLimit", "error_code")
    c.observe("counter", "value", 0)
    c.observe("protocol", "allocations_past_limit", 0)
    save(c)
c = Case("output/per-stream-sequence", "output")
c.step("call", target="emit_streams", arguments=[])
c.observe("output", "stdout", ["out-0", "out-1", "out-2"])
c.observe("output", "stderr", ["err-0", "err-1", "err-2"])
c.observe("output", "stdout_sequences", [0, 1, 2])
c.observe("output", "stderr_sequences", [0, 1, 2])
save(c)
c = Case("mesh/full-callback-chain", "mesh", ["mesh", "callbacks"])
c.expect(c.step("call_chain", peers=["CL1", "Python1", "Node1", "CL2", "Python2", "CL1"], value=integer(42)), integer(42))
c.observe("requests", "inflight", 0)
save(c)
c = Case("mesh/runtime-instance-state-isolation", "mesh", ["mesh"])
for peer, value in [("CL1", 10), ("CL2", 20), ("Python1", 30), ("Python2", 40), ("Node1", 50)]:
    c.step("set_state", peer=peer, name="sentinel", value=integer(value))
for peer, value in [("CL1", 10), ("CL2", 20), ("Python1", 30), ("Python2", 40), ("Node1", 50)]:
    c.expect(c.step("get_state", peer=peer, name="sentinel"), integer(value))
save(c)
for resource in ["thread", "generator", "native-pointer", "open-socket"]:
    c = Case("migration/reject-" + resource, "migration", ["isolated"])
    c.step("create_resource", resource=resource, alias="r")
    c.expect(c.step("migrate", status="error", resource="r", placement="embedded"), "NonMigratable", "error_code")
    c.observe("session", "original_usable", True)
    save(c)
c = Case("migration/new-session-rebind", "migration", ["isolated", "ownership"])
c.step("export_object", object="old", owner="Python1", holder="CL1", token="t1")
c.step("set_state", name="sentinel", value=integer(42))
c.step("migrate", placement="embedded", supported_state=["sentinel"], rebind_callbacks=True)
c.expect(c.step("get_state", name="sentinel"), integer(42))
c.expect(c.step("call_object", status="error", object="old", token="t1"), "InvalidReference", "error_code")
c.expect(c.step("call", target="bounce", arguments=[integer(1), integer(42)]), integer(42))
save(c)

# An independent graph oracle supplies expected reachable objects, never GC code.
def reachable(nodes, edges, roots):
    seen, frontier = set(), list(roots)
    while frontier:
        node = frontier.pop()
        if node not in seen:
            seen.add(node)
            frontier.extend(target for source, target in edges if source == node)
    return sorted(seen)


for seed in range(16):
    rng = random.Random(20261225 + seed)
    nodes = list(range(8))
    edges = [(a, b) for a in nodes for b in nodes if rng.random() < 0.15]
    # Always include a cross-runtime cycle and sometimes a root reaching it.
    edges = sorted(set(edges + [(0, 1), (1, 0)]))
    roots = [0] if seed % 2 else []
    live = reachable(nodes, edges, roots)
    c = Case("gc/graph-seed-" + str(seed), "gc", ["managed-gc"])
    for node in nodes:
        c.step("managed_object", object=str(node), owner="CL1" if node % 2 else "Python1")
    for a, b in edges:
        c.step("managed_edge", source=str(a), target=str(b), present=True)
    for node in roots:
        c.step("local_root", object=str(node), present=True)
    c.step("collect_managed")
    c.observe("managed", "live_objects", [str(n) for n in live])
    c.observe("managed", "collected_objects", [str(n) for n in nodes if n not in live])
    save(c)
c = Case("gc/root-added-during-trace", "gc", ["managed-gc"])
for obj, owner in [("a", "CL1"), ("b", "Python1")]:
    c.step("managed_object", object=obj, owner=owner)
c.step("managed_edge", source="a", target="b", present=True)
c.step("managed_edge", source="b", target="a", present=True)
c.step("begin_managed_collection", barrier="before-sweep")
c.step("wait_barrier", barrier="before-sweep")
c.step("local_root", object="a", present=True)
c.step("release_barrier", barrier="before-sweep")
c.step("finish_managed_collection")
c.observe("managed", "live_objects", ["a", "b"])
c.observe("managed", "collected_objects", [])
save(c)

# Replayable state sequences catch token idempotency and registry leaks.
for seed in range(12):
    rng = random.Random(65537 + seed)
    c = Case("ownership/token-seed-" + str(seed), "ownership", ["ownership"])
    c.step("export_object", object="o", owner="Python1", holder="CL1", token="initial")
    c.step("local_root", object="o", present=True)
    active = {"initial"}
    for index in range(24):
        if active and rng.random() < 0.5:
            token = rng.choice(sorted(active))
            for _ in range(2):
                c.step("release", object="o", holder="CL1", token=token, operation_token="release-" + str(index))
            active.remove(token)
        else:
            token = "t" + str(index)
            for _ in range(2):
                c.step("retain", object="o", holder="CL1", token=token, operation_token="retain-" + str(index))
            active.add(token)
        c.observe("o", "remote_acquisitions", len(active))
    for token in sorted(active):
        c.step("release", object="o", holder="CL1", token=token)
    c.observe("o", "remote_acquisitions", 0)
    save(c)

# Module boundaries are tested through independent dependency/call observations.
MODULES = ["buffers", "codec", "contract", "endpoint", "ownership", "platform",
           "runtime-adapter", "runtime-library", "transport"]
ALLOWED_EDGES = [["endpoint", "contract"], ["endpoint", "runtime-adapter"],
                 ["endpoint", "transport"], ["endpoint", "codec"],
                 ["endpoint", "ownership"], ["endpoint", "buffers"],
                 ["ownership", "contract"], ["buffers", "contract"], ["buffers", "platform"],
                 ["runtime-adapter", "contract"], ["runtime-adapter", "runtime-library"],
                 ["codec", "contract"], ["transport", "contract"], ["transport", "platform"]]

for corruption in ["forged-owner", "forged-holder", "replayed-old-epoch", "token-of-other-object"]:
    c = Case("hostile-gc/" + corruption, "hostile-gc", ["ownership"])
    for obj in ["victim", "attacker"]:
        c.step("export_object", object=obj, owner="Python1", holder="CL1", token=obj + "-token")
    c.expect(c.step("release", status="error", object="victim", token="attacker-token",
                    corrupt=corruption), "InvalidReference", "error_code")
    c.step("collect_local", runtime="Python1", full=True)
    c.expect(c.step("call_object", object="victim", token="victim-token"), integer(42))
    c.observe("victim", "remote_acquisitions", 1)
    save(c)
c = Case("hostile-gc/reentrant-finalizer-callback", "hostile-gc", ["ownership"])
c.step("export_object", object="o", owner="Python1", holder="CL1", token="t1")
c.step("install_hostile_finalizer", object="o", action="attempt-remote-callback")
c.step("drop_proxy", object="o", holder="CL1")
c.step("collect_local", runtime="CL1", full=True)
c.observe("cleanup", "blocking_calls_from_finalizers", 0)
c.step("flush_cleanup")
c.observe("cleanup", "lost_acquisitions", 0)
save(c)
c = Case("hostile-gc/release-flood-idempotent", "hostile-gc", ["ownership"])
c.step("export_object", object="o", owner="Python1", holder="CL1", token="t1")
c.step("replay_release", object="o", token="t1", copies=1024, operation_token="same-release")
c.step("flush_cleanup")
c.step("collect_local", runtime="Python1", full=True)
c.observe("o", "remote_acquisitions", 0)
c.observe("o", "destruction_count", 1)
c.observe("registry", "negative_reference_counts", 0)
save(c)
c = Case("hostile-shm/descriptor-not-reread-after-validation", "hostile-shm", ["shm", "buffer-shared"])
c.step("allocate_buffer", buffer="b", size=4, hex="01020304", policy="shared")
c.step("submit_buffer", request="r", target="byte_sum", buffer="b", pause_at="after-descriptor-snapshot")
c.step("wait_barrier", barrier="after-descriptor-snapshot")
c.step("mutate_descriptor", buffer="b", offset=2**64-8, length=16)
c.step("release_barrier", barrier="after-descriptor-snapshot")
c.expect(c.step("await", request="r"), integer(10))
c.observe("b", "out_of_bounds_accesses", 0)
save(c)
for action in ["truncate", "grow", "write-through-fd", "new-writable-mapping"]:
    c = Case("hostile-shm/immutable-" + action, "hostile-shm", ["immutable-storage"])
    c.step("allocate_buffer", buffer="b", size=4, hex="01020304", policy="shared", access="sealed-immutable")
    c.expect(c.step("attack_segment", status="error", buffer="b", action=action), "OSProtection", "error_code")
    c.expect(c.step("call_buffer", target="byte_sum", buffer="b"), integer(10))
    c.observe("b", "mapping_faults", 0)
    save(c)
c = Case("hostile-shm/control-header-flood-bounded", "hostile-shm", ["shm"])
c.step("flood_control", copies=1024, corrupted_lengths=[2**64-1, 2**63, -1])
c.observe("protocol", "out_of_bounds_accesses", 0)
c.observe("protocol", "allocations_past_limit", 0)
c.observe("queues", "unbounded_backlog", False)
c.observe("CL1", "alive", True)
save(c)
c = Case("modularity/dependency-graph", "modularity", ["module-boundaries"])
s = c.step("inspect_modules")
c.expect(s, MODULES, "modules")
c.check(s, ["data", "imports"], ALLOWED_EDGES, "edges-allowed")
save(c)
c = Case("modularity/runtime-call-graph", "modularity", ["module-boundaries"])
c.step("install_probe", modules=MODULES)
c.expect(c.step("call", target="constant", arguments=[]), integer(42))
s = c.step("read_probe", field="call_edges")
c.check(s, ["data", "edges"], ALLOWED_EDGES, "edges-allowed")
c.check(s, ["data", "edges"], [["endpoint", "runtime-adapter"], ["endpoint", "transport"]], "edges-required")
save(c)
c = Case("modularity/embedded-no-codec-roundtrip", "modularity", ["module-boundaries"])
c.step("create_session", session="direct", placement="embedded", transport="direct")
c.step("install_probe", modules=["codec", "transport"], session="direct")
c.expect(c.step("call", target="constant", arguments=[], session="direct"), integer(42))
c.observe("direct", "codec_encode_calls", 0)
c.observe("direct", "codec_decode_calls", 0)
c.observe("direct", "wire_frames", 0)
save(c)
c = Case("modularity/transport-substitution", "modularity", ["module-boundaries"])
for transport in ["unix-socket", "shm-sem", "shm-spin", "shm-hybrid"]:
    c.step("create_session", session=transport, placement="independent", transport=transport)
    c.expect(c.step("call", target="add", arguments=[integer(20), integer(22)], session=transport), integer(42))
    c.step("call", status="error", target="raise_error", arguments=[string("ValueError"), string("marker")], session=transport)
    c.expect(c.step("call", target="constant", arguments=[], session=transport), integer(42))
    c.observe(transport, "inflight", 0)
save(c)
c = Case("modularity/language-adapter-substitution", "modularity", ["module-boundaries"])
for peer in ["CL1", "Python1", "Node1"]:
    c.expect(c.step("call", target="add", arguments=[integer(2**53+1), integer(41)], peer=peer), integer(2**53+42))
    c.step("call", status="error", target="raise_error", arguments=[string("ValueError"), string("marker")], peer=peer)
    c.expect(c.step("call", target="constant", arguments=[], peer=peer), integer(42))
save(c)
c = Case("modularity/opaque-transport-does-not-interpret-values", "modularity", ["module-boundaries"])
payload = bytes(range(256)).hex()
c.expect(c.step("relay_opaque_frame", hex=payload), payload, "hex")
c.observe("transport", "runtime_invocations", 0)
c.observe("transport", "value_decodes", 0)
save(c)
c = Case("modularity/codec-decorator-preserves-behavior", "modularity", ["module-boundaries"])
c.step("install_codec_decorator", decorator="recording")
c.expect(c.step("call", target="constant", arguments=[]), integer(42))
c.observe("codec", "decorator_changed_bytes", False)
c.observe("codec", "runtime_invocations", 0)
save(c)
c = Case("modularity/codec-fault-does-not-execute-runtime", "modularity", ["module-boundaries"])
c.step("install_codec_decorator", decorator="reject-next-decode")
c.step("call", status="error", target="increment", arguments=[])
c.observe("counter", "value", 0)
c.observe("codec", "runtime_invocations", 0)
save(c)
c = Case("modularity/transport-does-not-own-language-gc", "modularity", ["module-boundaries", "ownership"])
c.step("export_object", object="o", owner="Python1", holder="CL1", token="t1")
c.step("local_root", object="o", present=True)
c.step("disconnect", peer="Python1")
c.observe("transport", "language_gc_calls", 0)
c.observe("o", "destroyed", False)
save(c)
c = Case("modularity/peer-fault-isolation", "modularity", ["module-boundaries", "isolated"])
c.step("create_session", session="second", placement="independent", transport="unix-socket", peer="Python2")
c.step("terminate_peer", peer="Python1", signal="KILL")
c.expect(c.step("call", target="constant", arguments=[], session="second"), integer(42))
c.observe("CL1", "alive", True)
save(c)
c = Case("modularity/buffer-allocator-substitution", "modularity", ["module-boundaries"])
for allocator in ["owned", "guarded"]:
    c.step("install_allocator", allocator=allocator)
    c.step("allocate_buffer", buffer=allocator, size=4, hex="01020304", policy="copy")
    c.expect(c.step("call_buffer", target="byte_sum", buffer=allocator), integer(10))
    c.step("release_buffer", buffer=allocator, holder="CL1")
    c.observe(allocator, "released_allocations", 1)
save(c)
c = Case("modularity/configuration-does-not-change-value-policy", "modularity", ["module-boundaries"])
c.step("create_session", session="copy-only", placement="independent", transport="unix-socket")
c.expect(c.step("allocate_buffer", status="error", buffer="b", size=4, policy="shared",
                session="copy-only", allow_copy=False), "UnsupportedCapability", "error_code")
c.observe("copy-only", "silent_policy_changes", 0)
save(c)

profiles["relocation"] = copy.deepcopy(profiles["embedded"])
profiles["relocation"]["capabilities"].append("relocation-fixture")
profiles["soak"] = copy.deepcopy(profiles["shm-hybrid"])
profiles["soak"]["capabilities"].append("soak")

from .hostile_catalog import add_integration
add_integration(Case, save, integer)
