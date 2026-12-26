"""Independent subject tests: no full-endpoint fixture startup is permitted."""
import copy
from .catalog import Case, integer, string, values

DEPENDENCIES = {
    "contract": ({}, ["contract"]),
    "endpoint": ({"runtime": "recording", "transport": "recording", "ownership": "recording",
                  "buffers": "recording", "clock": "manual"}, ["contract", "endpoint"]),
    "ownership": ({"root_sink": "recording"}, ["contract", "ownership"]),
    "buffers": ({"allocator": "recording"}, ["contract", "buffers"]),
    "codec": ({}, ["contract", "codec"]),
    "transport": ({"peer": "opaque-byte-peer"}, ["contract", "transport", "platform"]),
    "runtime-adapter": ({"endpoint": "recording", "scheduler": "local-runtime"},
                        ["contract", "runtime-adapter", "runtime-library"]),
    "gc-policy": ({"ownership_view": "immutable-snapshot"}, ["contract", "gc-policy"]),
}

profiles = {}
for component, (injected, allowed) in DEPENDENCIES.items():
    backends = (["socket", "shm-sem", "shm-spin", "shm-hybrid"] if component == "transport"
                else ["cl", "python", "node"] if component == "runtime-adapter" else ["local"])
    for backend in backends:
        name = component if backend == "local" else component + "-" + backend
        profiles[name] = {"component": component, "backend": backend,
                          "injected_interfaces": injected, "allowed_real_components": allowed,
                          "capabilities": ["core"] + (["shm"] if backend.startswith("shm-") else [])}


class ComponentCase(Case):
    def __init__(self, component, name, requires=()):
        self.value = {"id": component + "/" + name, "area": component,
                      "component": component, "requires": ["core", *requires],
                      "timeout_seconds": 12, "steps": [], "checks": []}
        injected, allowed = DEPENDENCIES[component]
        self.step("create_component", component=component, injected_interfaces=injected,
                  allowed_real_components=allowed)

    def finish(self):
        self.step("destroy_component")
        return self.value


cases = []


def save(case):
    cases.append(case.finish())


for label, value in values:
    c = ComponentCase("contract", "value-" + label)
    c.expect(c.step("validate_value", value=value), value)
    save(c)
for label, value in [
        ("boolean-is-integer", {"type": "boolean", "value": 1}),
        ("integer-is-boolean", {"type": "integer", "decimal": True}),
        ("invalid-float-width", {"type": "float32", "bits": "00"}),
        ("invalid-bytes", {"type": "bytes", "hex": "zz"}),
        ("unknown-tag", {"type": "unknown"})]:
    c = ComponentCase("contract", label)
    c.expect(c.step("validate_value", status="error", value=value), "InvalidValue", "error_code")
    save(c)

c = ComponentCase("endpoint", "duplicate-delivery-one-invoke")
for _ in range(2):
    c.step("deliver_request", request="r", target="constant", arguments=[])
c.observe("effects", "invoke_requests", ["r"])
c.step("runtime_completed", request="r", result=integer(42))
c.observe("effects", "terminal_requests", ["r"])
save(c)
c = ComponentCase("endpoint", "root-ack-before-invoke")
c.step("stall_interface", interface="ownership")
c.step("deliver_request", request="r", target="constant", arguments=[])
c.observe("effects", "invoke_requests", [])
c.step("acknowledge_pin", request="r")
c.observe("effects", "invoke_requests", ["r"])
save(c)
c = ComponentCase("endpoint", "unknown-reply-does-not-complete")
c.step("submit_request", request="r", target="constant", arguments=[])
c.step("deliver_reply", request="other", result=integer(99))
c.observe("effects", "terminal_requests", [])
c.step("deliver_reply", request="r", result=integer(42))
c.observe("r", "result", integer(42))
save(c)
c = ComponentCase("endpoint", "timeout-keeps-pin")
c.step("deliver_request", request="r", target="constant", arguments=[], budget_ms=10)
c.step("advance_clock", milliseconds=11)
c.observe("r", "outcome", "UNKNOWN")
c.observe("effects", "unpin_requests", [])
c.step("runtime_completed", request="r", result=integer(42))
c.observe("effects", "unpin_requests", ["r"])
save(c)
c = ComponentCase("endpoint", "exception-remains-usable")
c.step("deliver_request", request="a", target="constant", arguments=[])
c.step("runtime_failed", request="a", language_type="ValueError", message="marker")
c.step("deliver_request", request="b", target="constant", arguments=[])
c.step("runtime_completed", request="b", result=integer(42))
c.observe("b", "result", integer(42))
save(c)

c = ComponentCase("ownership", "two-holders-release-separately")
for token in ["a", "b"]:
    c.step("acquire", object="o", holder=token, token=token)
c.step("release_acquisition", object="o", token="a")
c.observe("o", "root_needed", True)
c.step("release_acquisition", object="o", token="b")
c.observe("o", "root_needed", False)
c.observe("effects", "root_drops", ["o"])
save(c)
c = ComponentCase("ownership", "duplicate-release-idempotent")
c.step("acquire", object="o", holder="h", token="a")
for _ in range(2):
    c.step("release_acquisition", object="o", token="a", operation_token="same")
c.observe("o", "acquisitions", 0)
c.observe("effects", "root_drops", ["o"])
save(c)
c = ComponentCase("ownership", "inflight-survives-last-release")
c.step("acquire", object="o", holder="h", token="a")
c.step("pin_call", object="o", request="r")
c.step("release_acquisition", object="o", token="a")
c.observe("o", "root_needed", True)
c.step("unpin_call", object="o", request="r")
c.observe("o", "root_needed", False)
save(c)
c = ComponentCase("ownership", "late-root-effect-revision")
c.step("acquire", object="o", holder="h", token="a")
c.step("release_acquisition", object="o", token="a")
c.step("capture_root_effect", object="o", alias="old")
c.step("acquire", object="o", holder="h2", token="b")
c.step("deliver_captured_root_effect", alias="old", action="drop")
c.observe("o", "root_needed", True)
c.observe("effects", "obsolete_drops_applied", 0)
save(c)

for label, offset, length in [("offset-overflow", 2**64-8, 16), ("negative-offset", -1, 1),
                              ("past-end", 63, 2)]:
    c = ComponentCase("buffers", label)
    c.step("register_allocation", buffer="b", size=64, generation=1)
    c.expect(c.step("validate_view", status="error", buffer="b", generation=1,
                    offset=offset, length=length), "InvalidBuffer", "error_code")
    c.observe("allocator", "map_calls", 0)
    save(c)
c = ComponentCase("buffers", "valid-negative-stride")
c.step("register_allocation", buffer="b", size=4, generation=1)
c.expect(c.step("validate_view", buffer="b", generation=1, offset=3,
                shape=[4], strides=[-1], item_size=1), [0, 4], "covered_span")
save(c)
c = ComponentCase("buffers", "lease-does-not-free-mapping")
c.step("register_allocation", buffer="b", size=4, generation=1)
c.step("mapping_acquired", buffer="b", holder="h")
c.step("owner_release", buffer="b")
c.step("expire_lease", holder="h")
c.observe("allocator", "free_calls", 0)
c.step("mapping_released", buffer="b", holder="h")
c.observe("allocator", "free_calls", 1)
save(c)
c = ComponentCase("buffers", "stale-generation-rejected")
c.step("register_allocation", buffer="b", size=4, generation=2)
c.expect(c.step("validate_view", status="error", buffer="b", generation=1,
                offset=0, length=4), "InvalidBuffer", "error_code")
c.observe("allocator", "map_calls", 0)
save(c)

message = {"kind": "CALL", "request": "r", "target": "constant",
           "arguments": [integer(2**127+19), string("a\0繁體")], "epoch": 1}
c = ComponentCase("codec", "roundtrip-exact-message")
encoded = c.step("encode", message=message, frame="f")
c.expect(c.step("decode", frame="f"), message, "message")
save(c)
for defect in ["truncate", "invalid-length", "invalid-string-encoding"]:
    c = ComponentCase("codec", "reject-" + defect)
    c.step("encode", message=message, frame="f")
    c.step("damage_frame", frame="f", defect=defect)
    c.expect(c.step("decode", status="error", frame="f"), "ProtocolError", "error_code")
    c.observe("codec", "allocations_past_limit", 0)
    save(c)

opaque = bytes(range(256)).hex()
c = ComponentCase("transport", "opaque-bytes")
c.expect(c.step("exchange_frame", hex=opaque), opaque, "hex")
save(c)
c = ComponentCase("transport", "preserve-duplicate-raw-frames")
for _ in range(2):
    c.step("send_frame", hex="01020304")
c.expect(c.step("receive_frames", count=2), ["01020304", "01020304"], "frames")
save(c)
c = ComponentCase("transport", "backpressure-and-drain")
c.step("configure_queue", capacity=2)
c.step("pause_peer")
for value in ["01", "02"]:
    c.step("send_frame", hex=value)
c.expect(c.step("try_send_frame", hex="03"), "WOULD_BLOCK", "outcome")
c.step("resume_peer")
c.expect(c.step("receive_frames", count=2), ["01", "02"], "frames")
c.expect(c.step("exchange_frame", hex="03"), "03", "hex")
save(c)
c = ComponentCase("transport", "peer-exit-is-event")
c.step("terminate_byte_peer")
c.expect(c.step("next_transport_event"), "DISCONNECTED", "event")
save(c)
for point in ["before-wait", "after-arm-before-sleep", "spin-to-block"]:
    c = ComponentCase("transport", "notification-" + point, ["shm"])
    c.step("schedule_notification", point=point)
    c.expect(c.step("exchange_frame", hex="01020304"), "01020304", "hex")
    c.observe("notifications", "lost", 0)
    save(c)

c = ComponentCase("runtime-adapter", "owner-side-string-length")
c.expect(c.step("invoke_fixture", name="string_length", arguments=[string("a\0b")]), integer(3))
save(c)
c = ComponentCase("runtime-adapter", "large-integer")
c.expect(c.step("invoke_fixture", name="add", arguments=[integer(2**127+19), integer(23)]), integer(2**127+42))
save(c)
c = ComponentCase("runtime-adapter", "root-survives-local-gc")
c.step("create_local_object", object="o", value=integer(42))
c.step("apply_root_change", object="o", revision=1, action="acquire")
c.step("drop_fixture_reference", object="o")
c.step("collect_local")
c.expect(c.step("invoke_local_object", object="o"), integer(42))
c.step("apply_root_change", object="o", revision=2, action="drop")
c.step("collect_local_until_settled")
c.observe("o", "collected", True)
save(c)
c = ComponentCase("runtime-adapter", "exception-then-success")
c.expect(c.step("invoke_fixture", status="error", name="raise_marker", arguments=[]), "marker", "message")
c.expect(c.step("invoke_fixture", name="constant", arguments=[]), integer(42))
save(c)
c = ComponentCase("runtime-adapter", "callback-through-injected-endpoint")
c.expect(c.step("invoke_fixture", name="nested_callback", arguments=[integer(42)]), integer(42))
c.observe("endpoint-double", "nested_calls", 1)
save(c)

for rooted in [False, True]:
    c = ComponentCase("gc-policy", "cycle-" + ("rooted" if rooted else "unrooted"))
    c.step("set_snapshot", version=1, nodes=["A", "B"], edges=[["A", "B"], ["B", "A"]],
           roots=["A"] if rooted else [])
    c.expect(c.step("plan_collection"), [] if rooted else ["A", "B"], "candidates")
    c.observe("ownership-view", "root_drop_calls", 0)
    save(c)
c = ComponentCase("gc-policy", "inflight-is-root")
c.step("set_snapshot", version=1, nodes=["A", "B"], edges=[["A", "B"]], roots=[], inflight=["A"])
c.expect(c.step("plan_collection"), [], "candidates")
save(c)

profiles["runtime-adapter-cl-relocation"] = copy.deepcopy(profiles["runtime-adapter-cl"])
profiles["runtime-adapter-cl-relocation"]["capabilities"].append("relocation-fixture")

from .hostile_catalog import add_components
add_components(ComponentCase, save, integer, message)
