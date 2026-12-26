"""Additional real-subject boundaries; run each class in its own process."""
import ast
import importlib
import json
import pathlib
import socket
import struct
import subprocess
import sys
import threading
import unittest


class SubjectTests(unittest.TestCase):
    module_name = None

    def setUp(self):
        self.module = importlib.import_module("py4c_components." + self.module_name)
        self.contract = importlib.import_module("py4c_components.contract")


class ContractTests(SubjectTests):
    module_name = "contract"

    def test_surrogates_and_noncanonical_scalars_rejected(self):
        for value in [{"type": "string", "value": "\ud800"}, {"type": "integer", "decimal": "+1"},
                      {"type": "integer", "decimal": "01"}, {"type": "integer", "decimal": "-0"},
                      {"type": "float64", "bits": "7FF8000000000000"}, {"type": "boolean", "value": 0}]:
            with self.subTest(value=value), self.assertRaises(self.module.ComponentError):
                self.module.validate_value(value)

    def test_nested_budget_and_cycles(self):
        value = {"type": "list", "items": []}
        value["items"].append(value)
        with self.assertRaises(self.module.ComponentError):
            self.module.validate_value(value, max_depth=8)
        with self.assertRaises(self.module.ComponentError):
            self.module.validate_value({"type": "list", "items": [{"type": "integer", "decimal": "0"}] * 9}, max_nodes=8)

    def test_validation_owns_copy(self):
        value = {"type": "list", "items": [{"type": "string", "value": "x\0🙂"}]}
        copy = self.module.validate_value(value)
        value["items"][0]["value"] = "changed"
        self.assertEqual(copy["items"][0]["value"], "x\0🙂")

    def test_message_budget_is_aggregate(self):
        message = {"kind": "CALL", "request": "r", "target": "f", "epoch": 1,
                   "arguments": [{"type": "integer", "decimal": "0"}] * 8}
        with self.assertRaises(self.module.ComponentError):
            self.module.validate_message(message, max_nodes=8)


class EndpointTests(SubjectTests):
    module_name = "endpoint"

    def test_conflicting_duplicate_never_reinvokes(self):
        s = self.module.Endpoint()
        s.submit("r", "a", [])
        s.acknowledge_pin("r")
        with self.assertRaises(self.contract.ComponentError):
            s.submit("r", "b", [])
        self.assertEqual(sum(e["kind"] == "Invoke" for e in s.drain()), 1)

    def test_pending_pin_cancel_never_starts(self):
        s = self.module.Endpoint()
        s.submit("r", "a", [])
        s.cancel("r")
        s.acknowledge_pin("r")
        effects = s.drain()
        self.assertFalse(any(e["kind"] == "Invoke" for e in effects))
        self.assertEqual(sum(e["kind"] == "Unpin" for e in effects), 1)

    def test_timeout_and_late_completion_cleanup_once(self):
        s = self.module.Endpoint()
        s.submit("r", "a", [], budget_ms=1)
        s.acknowledge_pin("r")
        s.advance(2)
        self.assertTrue(s.snapshot("r")["pinned"])
        s.complete("r", {"type": "integer", "decimal": "1"})
        s.complete("r", {"type": "integer", "decimal": "2"})
        effects = s.drain()
        self.assertEqual(sum(e["kind"] == "Complete" for e in effects), 1)
        self.assertEqual(sum(e["kind"] == "Unpin" for e in effects), 1)
        self.assertEqual(s.snapshot("r")["result"]["decimal"], "1")

    def test_window_exhaustion_preserves_old_id(self):
        s = self.module.Endpoint(max_requests=1)
        s.submit("r", "a", [])
        s.acknowledge_pin("r")
        s.complete("r", {"type": "integer", "decimal": "1"})
        with self.assertRaises(self.contract.ComponentError):
            s.submit("new", "a", [])
        self.assertEqual(s.submit("r", "a", []), "DUPLICATE")

    def test_drain_and_snapshot_do_not_expose_state(self):
        s = self.module.Endpoint()
        s.submit("r", "a", [{"type": "integer", "decimal": "1"}])
        s.acknowledge_pin("r")
        effects = s.drain()
        next(e for e in effects if e["kind"] == "Invoke")["arguments"][0]["decimal"] = "99"
        self.assertEqual(s.snapshot("r")["signature"][1][0]["decimal"], "1")


class OwnershipTests(SubjectTests):
    module_name = "ownership"

    def test_unknown_release_does_not_allocate_registry_entries(self):
        s = self.module.Ownership(max_objects=1)
        s.release("unknown", "old")
        s.unpin("other", "old")
        self.assertEqual(s.objects, {})
        s.acquire("o", "h", "t")

    def test_duplicate_pin_and_release_are_idempotent(self):
        s = self.module.Ownership()
        for _ in range(4):
            s.pin("o", "r")
        self.assertEqual(s.snapshot("o")["pins"], 1)
        for _ in range(4):
            s.unpin("o", "r")
        self.assertEqual([e["action"] for e in s.drain()], ["acquire", "drop"])

    def test_retirement_needs_evidence_and_cannot_drop_new_holder(self):
        s = self.module.Ownership()
        s.acquire("o", "h", "t", 1)
        with self.assertRaises(self.contract.ComponentError):
            s.retire("h", 1)
        s.retire("h", 1, True)
        s.acquire("o", "h", "new", 2)
        s.retire("h", 1, True)
        self.assertTrue(s.snapshot("o")["root_needed"])

    def test_pending_effect_budget_rejects_without_partial_transition(self):
        s = self.module.Ownership(max_effects=1)
        s.acquire("o", "h", "t")
        with self.assertRaises(self.contract.ComponentError):
            s.release("o", "t")
        self.assertEqual(s.snapshot("o")["acquisitions"], 1)
        self.assertTrue(s.snapshot("o")["root_needed"])


class BufferTests(SubjectTests):
    module_name = "buffers"

    def allocator(self):
        from .component_subject import AllocatorDouble
        return AllocatorDouble(self.contract.ComponentError)

    def test_bool_generation_and_negative_span_rejected(self):
        s = self.module.Buffers(self.allocator())
        s.register("o", 8, 1)
        for generation, offset, length in [(True, 0, 1), (1, -1, 1), (1, 7, 2)]:
            with self.assertRaises(self.contract.ComponentError):
                s.validate("o", generation, offset, length)

    def test_empty_view_and_negative_stride(self):
        s = self.module.Buffers(self.allocator())
        s.register("o", 8, 1)
        self.assertEqual(s.validate("o", 1, offset=8, shape=[0], strides=[-8]), [8, 8])
        self.assertEqual(s.validate("o", 1, offset=7, shape=[8], strides=[-1]), [0, 8])

    def test_allocate_release_race_does_not_leak(self):
        allocator = self.allocator()
        entered, resume = threading.Event(), threading.Event()
        original = allocator.allocate
        def stalled(size):
            handle = original(size)
            entered.set()
            if not resume.wait(2):
                raise RuntimeError("test barrier timeout")
            return handle
        allocator.allocate = stalled
        s = self.module.Buffers(allocator)
        errors = []
        def allocate():
            try:
                s.allocate_and_map("o", 8)
            except Exception as error:
                errors.append(error)
        worker = threading.Thread(target=allocate)
        worker.start()
        self.assertTrue(entered.wait(2))
        try:
            s.owner_release("o")
        finally:
            resume.set()
            worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(allocator.allocations, {})
        self.assertEqual(allocator.mappings, {})

    def test_live_holder_prevents_double_free(self):
        allocator = self.allocator()
        s = self.module.Buffers(allocator)
        s.allocate_and_map("o", 8)
        s.acquire_mapping("o", "h")
        s.owner_release("o")
        s.expire_lease("h")
        self.assertEqual(len(allocator.allocations), 1)
        s.release_mapping("o", "h")
        s.release_mapping("o", "h")
        self.assertEqual(sum(c[0] == "free" for c in allocator.calls), 1)


class CodecTests(SubjectTests):
    module_name = "codec"

    def test_preflight_budgets_reject_before_parser(self):
        s = self.module.Codec()
        for frame in [b"BAD!" + struct.pack("!I", 2) + b"{}",
                      b"P4J1" + struct.pack("!I", 2**32-1) + b"{}",
                      b"P4J1" + struct.pack("!I", 2) + b"\xff\xff"]:
            with self.assertRaises(self.contract.ComponentError):
                s.decode(frame)
        self.assertEqual(s.parse_calls, 0)

    def test_duplicate_keys_and_nonfinite_rejected(self):
        s = self.module.Codec()
        for body in [b'{"kind":"CALL","kind":"CALL"}', b'{"value":NaN}']:
            with self.assertRaises(self.contract.ComponentError):
                s.decode(b"P4J1" + struct.pack("!I", len(body)) + body)

    def test_quotes_do_not_invent_nesting(self):
        s = self.module.Codec()
        message = {"kind": "CALL", "request": "r", "target": "f", "epoch": 1,
                   "arguments": [{"type": "string", "value": '[{\\"🙂\0}]'}]}
        self.assertEqual(s.decode(s.encode(message)), message)

    def test_hostile_deep_bytes_do_not_recurse_parser(self):
        s = self.module.Codec()
        body = b"[" * 500 + b"0" + b"]" * 500
        with self.assertRaises(self.contract.ComponentError):
            s.decode(b"P4J1" + struct.pack("!I", len(body)) + body)
        self.assertEqual(s.parse_calls, 0)


class TransportTests(SubjectTests):
    module_name = "transport"

    def test_every_byte_fragment_and_empty_frame(self):
        for payload in [b"", bytes(range(32))]:
            local, peer = socket.socketpair()
            s = self.module.SocketTransport(local)
            try:
                wire = struct.pack("!I", len(payload)) + payload
                for byte in wire:
                    peer.sendall(bytes([byte]))
                    s.poll()
                s.poll()
                self.assertEqual(s.receive(), payload)
                self.assertIsNone(s.receive())
            finally:
                s.close()
                peer.close()

    def test_oversize_header_rejected_before_payload(self):
        local, peer = socket.socketpair()
        s = self.module.SocketTransport(local, frame_bytes=8)
        try:
            peer.sendall(struct.pack("!I", 2**32-1))
            with self.assertRaises(self.contract.ComponentError):
                s.poll()
            self.assertTrue(s.closed)
            self.assertEqual(len(s.partial), 0)
        finally:
            s.close()
            peer.close()

    def test_kernel_backpressure_preserves_partial_send(self):
        local, peer = socket.socketpair()
        local.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 1024)
        peer.setblocking(False)
        s = self.module.SocketTransport(local, capacity=1, frame_bytes=65536)
        payload = bytes(range(256)) * 256
        try:
            self.assertEqual(s.try_send(payload), "ACCEPTED")
            s.poll()
            self.assertTrue(s.outgoing)
            self.assertEqual(s.try_send(b"x"), "WOULD_BLOCK")
            received = bytearray()
            for _ in range(512):
                try:
                    received.extend(peer.recv(4096))
                except BlockingIOError:
                    pass
                s.poll()
                if len(received) == len(payload) + 4:
                    break
            self.assertEqual(bytes(received), struct.pack("!I", len(payload)) + payload)
            self.assertFalse(s.outgoing)
        finally:
            s.close()
            peer.close()

    def test_duplicate_raw_frames_stay_distinct(self):
        local, peer = socket.socketpair()
        s = self.module.SocketTransport(local)
        try:
            peer.sendall((struct.pack("!I", 1) + b"x") * 2)
            s.poll()
            self.assertEqual([s.receive(), s.receive()], [b"x", b"x"])
        finally:
            s.close()
            peer.close()


class RuntimeTests(SubjectTests):
    module_name = "runtime_python"

    def runtime(self):
        from .component_subject import RuntimeEndpointDouble
        endpoint = RuntimeEndpointDouble()
        runtime = self.module.PythonRuntime(endpoint)
        endpoint.runtime = runtime
        runtime.register_callable("constant", lambda: 42)
        return runtime, endpoint

    def test_old_root_drop_does_not_destroy_new_root(self):
        s, _ = self.runtime()
        obj = s.create_object("o", {"type": "integer", "decimal": "42"})
        s.apply_root("o", 3, "acquire")
        del obj
        self.assertFalse(s.apply_root("o", 2, "drop"))
        s.collect()
        self.assertEqual(s.invoke_object("o")["decimal"], "42")
        s.close()

    def test_finalizer_from_foreign_thread_only_enqueues(self):
        s, endpoint = self.runtime()
        thread = threading.Thread(target=s.enqueue_release, args=("o",))
        thread.start()
        thread.join(2)
        self.assertEqual(endpoint.releases, [])
        s.drain_finalizers()
        self.assertEqual(len(endpoint.releases), 1)
        self.assertEqual(endpoint.releases[0]["thread"], threading.get_ident())
        self.assertFalse(endpoint.releases[0]["lock_held"])
        s.close()

    def test_foreign_thread_invoke_is_explicit_error(self):
        s, _ = self.runtime()
        errors = []
        def invoke():
            try:
                s.invoke("constant", [])
            except self.contract.ComponentError as error:
                errors.append(error.code)
        thread = threading.Thread(target=invoke)
        thread.start()
        thread.join(2)
        self.assertEqual(errors, ["WrongRuntimeThread"])
        s.close()

    def test_false_null_and_large_int_are_distinct(self):
        s, _ = self.runtime()
        s.register_callable("identity", lambda x: x)
        for value in [{"type": "boolean", "value": False}, {"type": "null", "kind": "python-none"},
                      {"type": "integer", "decimal": str(2**127+19)}]:
            self.assertEqual(s.invoke("identity", [value]), value)
        s.close()

    def test_native_maps_preserve_integer_and_string_keys(self):
        s, _ = self.runtime()
        s.register_callable("identity", lambda x: x)
        value = {"type": "map", "entries": [[{"type": "integer", "decimal": "1"}, {"type": "string", "value": "a"}],
                  [{"type": "string", "value": "1"}, {"type": "string", "value": "b"}]]}
        self.assertEqual(s.invoke("identity", [value]), value)
        s.close()

    def test_native_map_key_alias_cannot_silently_lose_entry(self):
        s, _ = self.runtime()
        s.register_callable("identity", lambda x: x)
        value = {"type": "map", "entries": [[{"type": "integer", "decimal": "1"}, {"type": "string", "value": "a"}],
                  [{"type": "boolean", "value": True}, {"type": "string", "value": "b"}]]}
        with self.assertRaises(self.contract.ComponentError) as error:
            s.invoke("identity", [value])
        self.assertEqual(error.exception.code, "UnsupportedCapability")
        s.close()

    def test_unsupported_float32_does_not_silently_widen(self):
        s, _ = self.runtime()
        s.register_callable("identity", lambda x: x)
        with self.assertRaises(self.contract.ComponentError) as error:
            s.invoke("identity", [{"type": "float32", "bits": "3fa00000"}])
        self.assertEqual(error.exception.code, "UnsupportedCapability")
        s.close()

    def test_finalizer_queue_is_bounded_and_reports_rejection(self):
        s, _ = self.runtime()
        s.max_entries = 2
        self.assertTrue(s.enqueue_release("a"))
        self.assertTrue(s.enqueue_release("b"))
        self.assertFalse(s.enqueue_release("c"))
        self.assertEqual(len(s.finalizers), 2)
        self.assertEqual(s.rejected_finalizers, 1)
        s.close()

    def test_type_error_is_translated_and_runtime_recovers(self):
        s, _ = self.runtime()
        with self.assertRaises(self.contract.ComponentError) as error:
            s.invoke("constant", [{"type": "integer", "decimal": "1"}])
        self.assertEqual(error.exception.code, "LanguageError")
        self.assertEqual(s.invoke("constant", [])["decimal"], "42")
        s.close()

    def test_close_releases_registered_callable_closures(self):
        import weakref
        s, _ = self.runtime()
        class Holder:
            pass
        obj = Holder()
        probe = weakref.ref(obj)
        s.register_callable("holder", lambda obj=obj: obj)
        del obj
        self.assertIsNotNone(probe())
        s.close()
        self.assertIsNone(probe())


class GCPolicyTests(SubjectTests):
    module_name = "gc_policy"

    def test_mutating_source_cannot_change_snapshot(self):
        nodes, edges, roots = ["a", "b"], [["a", "b"]], ["a"]
        snap = self.module.Snapshot.create(1, nodes, edges, roots)
        edges[0][1] = "a"
        roots.clear()
        nodes.clear()
        self.assertEqual(self.module.GCPolicy().plan(snap).candidates, ())

    def test_same_version_changed_roots_invalidates_plan(self):
        policy = self.module.GCPolicy()
        old = self.module.Snapshot.create(1, ["a"], [], [])
        new = self.module.Snapshot.create(1, ["a"], [], ["a"])
        self.assertFalse(policy.valid(policy.plan(old), new))

    def test_disconnected_cycle_collected_but_inflight_kept(self):
        snap = self.module.Snapshot.create(1, ["a", "b", "c"], [["a", "b"], ["b", "a"]], [], ["c"])
        self.assertEqual(self.module.GCPolicy().plan(snap).candidates, ("a", "b"))

    def test_unknown_roots_and_graph_budget_rejected(self):
        for nodes, edges, roots, limit in [(["a"], [], ["other"], 8), (["a", "b"], [], [], 1),
                                           (["a"], [["a", "other"]], [], 8)]:
            with self.assertRaises(self.contract.ComponentError):
                self.module.Snapshot.create(1, nodes, edges, roots, limit=limit)


class IsolationTests(unittest.TestCase):
    def test_production_sources_import_only_contract_or_standard_library(self):
        root = pathlib.Path(__file__).resolve().parent.parent / "py4c_components"
        for path in root.glob("*.py"):
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.ImportFrom) and node.level:
                    if path.stem == "composition":
                        self.assertIn(node.module, {"allocator", "buffers", "codec", "contract", "endpoint",
                                                   "gc_policy", "ownership", "runtime_python", "transport"})
                    else:
                        self.assertEqual(node.module, "contract", path.name)
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
                    self.assertFalse(any(n.startswith("conformance") for n in names), path.name)

    def test_real_import_inventory_is_one_subject(self):
        from .component_catalog import profiles
        from .run_components import PROFILES
        for name in PROFILES:
            config = profiles[name]
            payload = {"protocol": "py4c-component-v1", "configuration": config,
                       "steps": [{"id": "s0", "op": "create_component", "args": {"component": config["component"]}},
                                 {"id": "s1", "op": "destroy_component", "args": {}}]}
            result = subprocess.run([sys.executable, "-m", "conformance.component_subject"],
                                    input=json.dumps(payload), text=True, capture_output=True, timeout=5)
            self.assertEqual(result.returncode, 0, result.stderr)
            response = json.loads(result.stdout)
            self.assertEqual(set(response["loaded_components"]), {"contract", config["component"]})
            self.assertEqual(response["injected_interfaces"], config["injected_interfaces"])

    def test_integration_protocol_is_rejected(self):
        result = subprocess.run([sys.executable, "-m", "conformance.component_subject"],
            input=json.dumps({"protocol": "py4c-conformance-v1"}), text=True, capture_output=True, timeout=5)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("only isolated", result.stderr)


if __name__ == "__main__":
    unittest.main()
