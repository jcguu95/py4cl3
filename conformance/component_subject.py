"""Trusted isolated fixture driver. Never imports cases, checks or their oracle."""
import copy
import gc
import hashlib
import importlib
import json
import os
import select
import socket
import struct
import sys
import threading
import time
import weakref

MODULES = {"contract": "contract", "endpoint": "endpoint", "ownership": "ownership",
           "buffers": "buffers", "codec": "codec", "transport": "transport",
           "runtime-adapter": "runtime_python", "gc-policy": "gc_policy"}


class RecordingInterface:
    kind = "recording"

    def __init__(self):
        self.calls = []

    def record(self, effect):
        self.calls.append(copy.deepcopy(effect))


class ManualClock:
    kind = "manual"

    def __init__(self):
        self.now = 0

    def advance(self, milliseconds):
        self.now += milliseconds
        return milliseconds


class SnapshotView(RecordingInterface):
    kind = "immutable-snapshot"


class LocalScheduler:
    kind = "local-runtime"

    def __init__(self):
        self.thread = threading.get_ident()


class AllocatorDouble:
    kind = "recording"
    def __init__(self, error):
        self.error = error
        self.fail = None
        self.allocations = {}
        self.mappings = {}
        self.calls = []
        self.next_id = 0

    def allocate(self, size):
        self.calls.append(("allocate", size))
        if self.fail == "allocate":
            raise self.error("ResourceExhausted")
        self.next_id += 1
        self.allocations[self.next_id] = bytearray(size)
        return self.next_id

    def map(self, handle):
        self.calls.append(("map", handle))
        if self.fail == "map":
            raise self.error("ResourceExhausted")
        self.mappings[handle] = memoryview(self.allocations[handle])

    def unmap(self, handle):
        self.calls.append(("unmap", handle))
        self.mappings.pop(handle).release()

    def free(self, handle):
        self.calls.append(("free", handle))
        self.allocations.pop(handle, None)


class RuntimeEndpointDouble:
    kind = "recording"
    def __init__(self):
        self.nested = []
        self.releases = []
        self.runtime = None

    def call(self, value):
        self.nested.append(value)
        return value

    def release(self, name):
        self.releases.append({"object": name, "thread": threading.get_ident(),
                              "lock_held": self.runtime.lock.locked()})
        self.runtime.invoke("constant", [])  # real local runtime reentry, fake endpoint


class BytePeer:
    """Echo raw stream bytes; no message decoder or application runtime."""
    kind = "opaque-byte-peer"
    def __init__(self, connection):
        self.socket = connection
        self.errors = []
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def run(self):
        try:
            while True:
                data = self.socket.recv(4096)
                if not data:
                    return
                self.socket.sendall(data)
        except OSError as error:
            self.errors.append(type(error).__name__)

    def close(self):
        try:
            self.socket.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.socket.close()
        self.thread.join(2)
        if self.thread.is_alive():
            raise RuntimeError("byte peer did not stop")


class Fixture:
    def __init__(self, configuration):
        self.configuration = configuration
        self.component = configuration["component"]
        backend = configuration["backend"]
        if backend != ({"transport": "socket", "runtime-adapter": "python"}.get(self.component, "local")):
            raise RuntimeError("subject backend not implemented: " + backend)
        self.module = importlib.import_module("py4c_components." + MODULES[self.component])
        self.contract = importlib.import_module("py4c_components.contract")
        self.subject = None
        self.effects = []
        self.root_events = []
        self.frames = {}
        self.mutations = []
        self.decodes = []
        self.aliases = {}
        self.references = {}
        self.barriers = {}
        self.paused = False
        self.peer = None
        self.allocator = None
        self.endpoint = None
        self.interfaces = {}

    def create(self):
        classes = {"contract": None, "endpoint": "Endpoint", "ownership": "Ownership",
                   "buffers": "Buffers", "codec": "Codec", "transport": "SocketTransport",
                   "runtime-adapter": "PythonRuntime", "gc-policy": "GCPolicy"}
        name = classes[self.component]
        if name is None:
            self.subject = self.module
        elif self.component == "buffers":
            self.allocator = AllocatorDouble(self.contract.ComponentError)
            self.subject = self.module.Buffers(self.allocator)
            self.interfaces["allocator"] = self.allocator
        elif self.component == "transport":
            local, remote = socket.socketpair()
            self.peer = BytePeer(remote)
            self.interfaces["peer"] = self.peer
            self.subject = self.module.SocketTransport(local)
        elif self.component == "runtime-adapter":
            self.endpoint = RuntimeEndpointDouble()
            self.subject = self.module.PythonRuntime(self.endpoint)
            self.endpoint.runtime = self.subject
            self.interfaces.update(endpoint=self.endpoint, scheduler=LocalScheduler())
            self.subject.register_callable("constant", lambda: 42)
            self.subject.register_callable("add", lambda a, b: a + b)
            self.subject.register_callable("string_length", len)
            def marker():
                raise ValueError("marker")
            self.subject.register_callable("raise_marker", marker)
            self.subject.register_callable("nested_callback", self.endpoint.call)
        else:
            self.subject = getattr(self.module, name)()
            if self.component == "endpoint":
                self.interfaces = {key: RecordingInterface() for key in ["runtime", "transport", "ownership", "buffers"]}
                self.interfaces["clock"] = ManualClock()
            elif self.component == "ownership":
                self.interfaces["root_sink"] = RecordingInterface()
            elif self.component == "gc-policy":
                self.interfaces["ownership_view"] = SnapshotView()

    def close(self):
        if self.subject is not None and self.component in ["runtime-adapter", "transport"]:
            self.subject.close()
        if self.peer is not None:
            self.peer.close()
            self.peer = None

    def flush_effects(self):
        if self.component == "ownership":
            for effect in self.subject.drain():
                self.effects.append(effect)
                valid = self.subject.accept_effect(effect)
                self.root_events.append({**effect, "valid": valid, "applied": valid})
                if valid:
                    self.interfaces["root_sink"].record(effect)
        elif self.component == "endpoint":
            while True:
                effects = self.subject.drain()
                if not effects:
                    break
                for effect in effects:
                    self.effects.append(effect)
                    target = {"Pin": "ownership", "Unpin": "ownership", "Invoke": "runtime",
                              "Deliver": "transport"}.get(effect["kind"])
                    if target:
                        self.interfaces[target].record(effect)
                    if effect["kind"] == "Pin" and not self.paused:
                        self.subject.acknowledge_pin(effect["request"])

    def observe(self, subject, field):
        if self.component == "ownership":
            if subject == "effects":
                if field == "root_drops":
                    return [r["object"] for r in self.root_events if r["applied"] and r["action"] == "drop"]
                if field == "obsolete_drops_applied":
                    return sum(r["applied"] and not r["valid"] for r in self.root_events if r["action"] == "drop")
            return self.subject.snapshot(subject)[field]
        if self.component == "endpoint":
            if subject == "effects":
                kinds = {"invoke_requests": "Invoke", "terminal_requests": "Complete",
                         "unpin_requests": "Unpin", "automatic_replays": "Replay"}
                return [e["request"] for e in self.effects if e["kind"] == kinds[field]]
            return self.subject.snapshot(subject)[field]
        if self.component == "buffers":
            fields = {"map_calls": lambda: sum(c[0] == "map" for c in self.allocator.calls),
                      "free_calls": lambda: sum(c[0] == "free" for c in self.allocator.calls),
                      "live_allocations": lambda: len(self.allocator.allocations),
                      "live_mappings": lambda: len(self.allocator.mappings),
                      "allocations_past_limit": lambda: sum(c[0] == "allocate" and c[1] > self.subject.max_bytes
                                                          for c in self.allocator.calls)}
            return fields[field]()
        if self.component == "codec":
            if field == "allocations_past_limit":
                return sum(r["parsed"] and (r["bytes"] > r["frame_limit"] or r["declared"] > r["decode_limit"])
                           for r in self.decodes)
            if field == "runtime_invocations":
                return sum(e.get("kind") == "Invoke" for e in self.effects)
        if self.component == "transport":
            if field == "queue_occupancy":
                return len(self.subject.outgoing)
            if field == "overwritten_unread_frames":
                # The subject rejects overflow; actual accepted/sent ledgers account for loss.
                return len(self.frames.get("accepted", [])) - self.subject.sent_frames - len(self.subject.outgoing)
        if self.component == "gc-policy":
            if field == "root_drop_calls":
                return sum(e.get("kind") == "RootDrop" for e in self.interfaces["ownership_view"].calls)
        if self.component == "runtime-adapter":
            if subject == "endpoint-double":
                return len(self.endpoint.nested if field == "nested_calls" else self.endpoint.releases)
            if field == "collected":
                return subject not in self.subject.weak
            if field == "calls_from_unsafe_thread":
                return self.subject.unsafe_calls
            if field == "external_calls_while_locked":
                return sum(r["lock_held"] for r in self.endpoint.releases)
            baseline = self.aliases["base"]
            metrics = self.runtime_metrics()
            key = {"unexplained_live_object_delta": "live", "unexplained_root_delta": "roots",
                   "unexplained_fd_delta": "fds"}[field]
            return metrics[key] - baseline[key]
        raise RuntimeError("unimplemented observation " + subject + "/" + field)

    def runtime_metrics(self):
        return {"live": len(self.subject.weak), "roots": len(self.subject.roots),
                "fds": len(os.listdir("/proc/self/fd"))}

    def transport_receive(self, count):
        end, frames = time.monotonic() + 3, []
        while len(frames) < count:
            self.subject.poll()
            frame = self.subject.receive()
            if frame is not None:
                frames.append(frame.hex())
            elif time.monotonic() >= end:
                raise RuntimeError("raw transport receive deadline")
            else:
                select.select([self.subject.socket], [self.subject.socket] if self.subject.outgoing else [], [], 0.02)
        return frames

    def lifecycle(self, cycles, objects_per_cycle, callbacks_per_cycle=0, full_gc_every=1):
        for cycle in range(cycles):
            for i in range(objects_per_cycle):
                name = "cycle-" + str(len(self.subject.revisions))
                obj = self.subject.create_object(name, {"type": "integer", "decimal": str(i)})
                self.subject.apply_root(name, 1, "acquire")
                del obj
                self.subject.invoke_object(name)
                self.subject.apply_root(name, 2, "drop")
            for i in range(callbacks_per_cycle):
                self.subject.invoke("nested_callback", [{"type": "integer", "decimal": str(i)}])
            if cycle % full_gc_every == 0:
                self.subject.collect()
        self.subject.collect()

    def execute(self, operation, a):
        s = self.subject
        if operation == "create_component":
            if a["component"] != self.component:
                raise RuntimeError("wrong component")
            self.create()
            return {}
        if operation == "destroy_component":
            self.close()
            return {}
        if operation == "observe":
            return {"value": self.observe(a["subject"], a["field"])}
        if self.component == "contract":
            if operation == "validate_value":
                return {"result": s.validate_value(a["value"])}
        elif self.component == "ownership":
            name = a.get("object")
            if operation == "acquire":
                s.acquire(name, a["holder"], a["token"], a.get("incarnation", 1))
            elif operation == "release_acquisition":
                s.release(name, a["token"])
            elif operation in ["pin_call", "unpin_call"]:
                (s.pin if operation == "pin_call" else s.unpin)(name, a["request"])
            elif operation == "retire_holder":
                s.retire(a["holder"], a["incarnation"], a["evidence"] == "confirmed-exit")
            elif operation == "capture_root_effect":
                self.aliases[a["alias"]] = copy.deepcopy(next(e for e in reversed(self.effects) if e["object"] == name))
            elif operation == "deliver_captured_root_effect":
                effect = {**self.aliases[a["alias"]], "action": a["action"]}
                valid = s.accept_effect(effect)
                self.root_events.append({**effect, "valid": valid, "applied": valid})
            elif operation == "deliver_old_ownership_event":
                # Old holder-death acts only on its own incarnation; an old root ack is checked by revision.
                if a["event"] == "holder-death":
                    s.retire(a["holder"], a["incarnation"], True)
                else:
                    valid = s.accept_effect({"object": "o", "revision": 1,
                                             "action": "drop" if a["event"] == "drop" else "acquire"})
                    self.root_events.append({"object": "o", "action": a["event"], "valid": valid, "applied": valid})
            else:
                raise RuntimeError("unsupported ownership fixture operation: " + operation)
        elif self.component == "endpoint":
            if operation in ["deliver_request", "submit_request"]:
                s.submit(a["request"], a["target"], a["arguments"], a.get("budget_ms"), operation == "deliver_request")
            elif operation == "stall_interface":
                self.paused = True
            elif operation == "acknowledge_pin":
                s.acknowledge_pin(a["request"])
            elif operation == "runtime_completed":
                s.complete(a["request"], a["result"])
            elif operation == "runtime_failed":
                s.complete(a["request"], error={"type": a["language_type"], "message": a["message"]})
            elif operation == "deliver_reply":
                s.complete(a["request"], a["result"], remote_reply=True)
            elif operation == "advance_clock":
                s.advance(self.interfaces["clock"].advance(a["milliseconds"]))
            elif operation == "cancel_request":
                s.cancel(a["request"])
            elif operation == "read_request_metrics":
                return {"terminal_deliveries": sum(e["kind"] == "Complete" and e["request"] == a["request"]
                                                   for e in self.effects),
                        "completion_recorded": s.snapshot(a["request"])["completed"]}
            else:
                raise RuntimeError("unsupported endpoint fixture operation: " + operation)
        elif self.component == "buffers":
            if operation == "register_allocation":
                s.register(a["buffer"], a["size"], a["generation"])
            elif operation == "validate_view":
                return {"covered_span": s.validate(a["buffer"], **{k: v for k, v in a.items() if k != "buffer"})}
            elif operation == "mapping_acquired":
                s.acquire_mapping(a["buffer"], a["holder"])
            elif operation == "mapping_released":
                s.release_mapping(a["buffer"], a["holder"])
            elif operation in ["owner_release", "release_allocation"]:
                s.owner_release(a["buffer"])
            elif operation == "expire_lease":
                s.expire_lease(a["holder"])
            elif operation == "build_descriptor_fixture":
                defects = {"shape-product-overflow": {"shape": [2**32, 2**32], "strides": [0, 0]},
                           "stride-product-overflow": {"shape": [3], "strides": [2**63]},
                           "negative-stride-underflow": {"shape": [2], "strides": [-1]},
                           "item-size-zero": {"length": 4, "item_size": 0},
                           "rank-mismatch": {"shape": [2, 2], "strides": [1]},
                           "length-overflow": {"offset": 2**64-8, "length": 16}}
                self.aliases[a["buffer"]] = {"generation": 1, **defects[a["defect"]]}
            elif operation == "validate_fixture_view":
                return {"covered_span": s.validate(a["buffer"], **self.aliases[a["buffer"]])}
            elif operation == "inject_allocator_failure":
                self.allocator.fail = a["failure_operation"]
            elif operation == "remove_allocator_faults":
                self.allocator.fail = None
            elif operation == "allocate_and_map":
                s.allocate_and_map(a["buffer"], a["size"])
            else:
                raise RuntimeError("unsupported buffer fixture operation: " + operation)
        elif self.component == "codec":
            if operation == "configure_decode_limits":
                self.subject = self.module.Codec(**a)
            elif operation == "encode":
                self.frames[a["frame"]] = s.encode(a["message"])
            elif operation == "decode":
                frame = self.frames[a["frame"]]
                before = s.parse_calls
                try:
                    return {"message": s.decode(frame)}
                finally:
                    self.decodes.append({"parsed": s.parse_calls > before, "bytes": len(frame),
                        "declared": struct.unpack("!I", frame[4:8])[0] if len(frame) >= 8 else -1,
                        "frame_limit": s.frame_bytes, "decode_limit": s.decoded_bytes})
            elif operation in ["damage_frame", "mutate_encoded_fixture"]:
                source = self.frames[a.get("source", a["frame"])]
                body = source[8:]
                defect = a["defect"]
                selector = a.get("selector", 0)
                if defect in ["truncate", "truncate-required-byte"]:
                    bad = source[:-(1 + selector % 3)]
                elif defect in ["invalid-length", "length-past-frame", "length-past-allocation-limit"]:
                    size = s.decoded_bytes + 1 if defect == "length-past-allocation-limit" else len(body) + 1 + selector % 3
                    bad = source[:4] + struct.pack("!I", size) + body
                elif defect == "invalid-string-encoding":
                    index = selector % len(body)
                    body = body[:index] + b"\xff" + body[index+1:]
                    bad = source[:8] + body
                else:
                    message = json.loads(body)
                    if defect == "invalid-required-tag":
                        message["kind"] = "INVALID-" + str(selector)
                    elif defect == "depth-past-limit":
                        value = message["arguments"][0]
                        for _ in range(s.nested_depth + 1):
                            value = {"type": "list", "items": [value]}
                        message["arguments"] = [value]
                    else:
                        raise RuntimeError("unknown codec mutation")
                    body = json.dumps(message, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
                    bad = source[:4] + struct.pack("!I", len(body)) + body
                self.frames[a["frame"]] = bad
                self.mutations.append({"defect": defect, "seed": a.get("seed"), "selector": selector,
                    "source_hex": source.hex(), "bad_hex": bad.hex(), "sha256": hashlib.sha256(bad).hexdigest()})
            else:
                raise RuntimeError("unsupported codec fixture operation: " + operation)
        elif self.component == "transport":
            if operation == "configure_queue":
                self.contract.require(not s.outgoing and not s.incoming, "InvalidTransition")
                self.contract.uint(a["capacity"], 4096)
                self.contract.require(a["capacity"] > 0)
                s.capacity = a["capacity"]
            elif operation in ["pause_peer", "resume_peer"]:
                # Deterministic pump gate fills the subject's bounded admission queue.
                self.paused = operation == "pause_peer"
            elif operation in ["send_frame", "try_send_frame", "exchange_frame"]:
                outcome = s.try_send(bytes.fromhex(a["hex"]))
                if outcome == "ACCEPTED":
                    self.frames.setdefault("accepted", []).append(a["hex"])
                if operation == "try_send_frame":
                    return {"outcome": outcome}
                self.contract.require(outcome == "ACCEPTED", "TransportBusy")
                if operation == "exchange_frame":
                    return {"hex": self.transport_receive(1)[0]}
            elif operation == "receive_frames":
                self.contract.require(not self.paused, "InvalidTransition")
                return {"frames": self.transport_receive(a["count"])}
            elif operation == "terminate_byte_peer":
                self.peer.close()
                self.peer = None
            elif operation == "next_transport_event":
                deadline = time.monotonic() + 3
                while not s.closed and time.monotonic() < deadline:
                    s.poll()
                    if not s.closed:
                        select.select([s.socket], [], [], 0.02)
                return {"event": "DISCONNECTED" if s.closed else "NONE"}
            else:
                raise RuntimeError("unsupported transport fixture operation: " + operation)
        elif self.component == "gc-policy":
            if operation == "set_snapshot":
                self.snapshot = self.module.Snapshot.create(**a)
                self.interfaces["ownership_view"].snapshot = self.snapshot
            elif operation == "plan_collection":
                plan = s.plan(self.snapshot)
                if "plan" in a:
                    self.aliases[a["plan"]] = plan
                return {"candidates": list(plan.candidates)}
            elif operation == "publish_new_snapshot":
                old = self.snapshot
                roots, inflight, edges = set(old.roots), set(old.inflight), list(old.edges)
                if a["event"] == "root-acquire":
                    roots.add(a["root"])
                elif a["event"] == "inflight-add":
                    inflight.add(a["root"])
                else:
                    edges.append((a["root"], a["target"]))
                self.snapshot = self.module.Snapshot.create(a["version"], list(old.nodes), edges, roots, inflight)
                self.interfaces["ownership_view"].snapshot = self.snapshot
            elif operation == "validate_plan":
                return {"valid": s.valid(self.aliases[a["plan"]], self.snapshot)}
            else:
                raise RuntimeError("unsupported policy fixture operation: " + operation)
        elif self.component == "runtime-adapter":
            if operation == "invoke_fixture":
                return {"result": s.invoke(a["name"], a["arguments"])}
            elif operation == "create_local_object":
                self.references[a["object"]] = s.create_object(a["object"], a["value"])
            elif operation == "apply_root_change":
                s.apply_root(a["object"], a["revision"], a["action"])
            elif operation == "drop_fixture_reference":
                self.references.pop(a["object"])
            elif operation in ["collect_local", "collect_local_until_settled"]:
                s.collect()
            elif operation == "invoke_local_object":
                return {"result": s.invoke_object(a["object"])}
            elif operation == "install_local_finalizer_fixture":
                name = a["object"]
                obj = s.create_object(name, {"type": "integer", "decimal": "42"})
                self.references[name] = obj
                self.aliases["finalizer"] = weakref.finalize(obj, s.enqueue_release, name)
            elif operation == "schedule_local_finalizer":
                point = a["pause_at"]
                name = "o"
                if point == "root-effect-pending":
                    s.apply_root(name, 1, "acquire")
                def callback():
                    yield point
                    self.references.pop(name)
                    if point == "root-effect-pending":
                        s.apply_root(name, 2, "drop")
                    gc.collect()  # actual finalizer enqueues, while the callback is active
                s.schedule_callback("finalizer", callback)
                self.barriers[point] = s.step_callback("finalizer")
            elif operation == "wait_barrier":
                self.contract.require(self.barriers.get(a["barrier"]) == a["barrier"], "UnreachedBarrier")
            elif operation == "release_barrier":
                self.contract.require(self.barriers.pop(a["barrier"], None) == a["barrier"], "UnreachedBarrier")
                s.step_callback("finalizer")
            elif operation == "warmup_local_runtime":
                self.lifecycle(a["cycles"], 8)
            elif operation == "capture_resource_baseline":
                s.collect()
                self.aliases[a["name"]] = self.runtime_metrics()
            elif operation == "repeat_local_lifecycle":
                self.lifecycle(a["cycles"], a["objects_per_cycle"], a["callbacks_per_cycle"], a["full_gc_every"])
            else:
                raise RuntimeError("unsupported runtime fixture operation: " + operation)
        else:
            raise RuntimeError("unknown subject")
        self.flush_effects()
        return {}


def main():
    payload = json.load(sys.stdin)
    if payload.get("protocol") != "py4c-component-v1":
        raise RuntimeError("only isolated component protocol is supported")
    fixture = Fixture(payload["configuration"])
    observations = []
    try:
        for step in payload["steps"]:
            try:
                data = fixture.execute(step["op"], step["args"])
                row = {"step": step["id"], "status": "ok", "data": data}
            except fixture.contract.ComponentError as error:
                row = {"step": step["id"], "status": "error", "data": {"error_code": error.code, "message": str(error)}}
            except ValueError as error:
                if fixture.component != "runtime-adapter":
                    raise
                row = {"step": step["id"], "status": "error", "data": {"error_code": "LanguageError", "message": str(error)}}
            observations.append(row)
        loaded = [name.split(".", 1)[1] for name in sys.modules if name.startswith("py4c_components.")]
        inverse = {value: key for key, value in MODULES.items()}
        output = {"completed": True, "provenance": {"kind": "production", "scope": "component",
                  "subject": fixture.component, "backend": fixture.configuration["backend"],
                  "target": "py4c_components initial Python implementation"},
                  "loaded_components": sorted(inverse.get(name, name) for name in loaded),
                  "injected_interfaces": {name: value.kind for name, value in fixture.interfaces.items()},
                  "observations": observations, "effect_trace": fixture.effects,
                  "root_trace": fixture.root_events, "mutations": fixture.mutations,
                  "runtime_trace": fixture.endpoint.releases if fixture.endpoint else [],
                  "source_sha256": {name: hashlib.sha256(open(module.__file__, "rb").read()).hexdigest()
                                    for name, module in sys.modules.items() if name.startswith("py4c_components.")}}
        print(json.dumps(output, allow_nan=False))
    finally:
        fixture.close()


if __name__ == "__main__":
    main()
