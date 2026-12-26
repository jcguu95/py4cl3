"""Real Python component integration, direct delivery and independent processes."""
import gc
import os
import struct
import unittest
import weakref

from py4c_components.contract import ComponentError


class FlowTests(unittest.TestCase):
    mode = "direct"

    def setUp(self):
        from .integration_fixtures import create_pair
        self.pair = create_pair(self.mode)
        self.peer = self.pair.client

    def tearDown(self):
        self.pair.close()

    def test_actual_call_error_recovery_and_large_integer(self):
        self.assertEqual(self.peer.call_native("add", [2**127+19, 23]), 2**127+42)
        with self.assertRaises(ComponentError) as error:
            self.peer.call_native("raise_marker", [])
        self.assertEqual(error.exception.code, "LanguageError")
        self.assertEqual(self.peer.call_native("constant", []), 42)

    def test_nul_false_none_and_owner_side_container(self):
        for value in ["a\0繁體🙂", False, None, b"\0\xff", {1: "number", "1": "text"}]:
            self.assertEqual(self.peer.call_native("describe_received", [value]), {"received": value})

    def test_nested_reply_uses_semantic_value_depth(self):
        value = [0, ("x", False)]
        self.assertEqual(self.peer.call_native("describe_received", [value]), {"received": value})

    def test_bidirectional_nested_callback_uses_real_endpoints(self):
        self.assertEqual(self.peer.call_native("nested_callback", [21]), 42)
        self.assertTrue(any(e["kind"] == "Invoke" and e["target"] == "double" for e in self.peer.trace))

    def test_duplicate_wire_delivery_does_not_repeat_effect(self):
        request = self.peer.submit_native("increment", [], request="duplicate")
        self.peer.duplicate(request)
        self.assertEqual(self.peer.wait_native(request), 1)
        self.peer.duplicate(request)
        self.pair.drive_until_idle()
        self.assertEqual(self.peer.call_native("counter", []), 1)

    def test_root_ack_precedes_actual_invoke(self):
        self.peer.pause_roots = True
        request = self.peer.submit_native("constant", [])
        self.pair.drive_until_idle()
        self.assertEqual(self.peer.endpoint.snapshot(request)["phase"], "pin-pending")
        self.assertFalse(any(e["kind"] == "Deliver" and e["request"] == request for e in self.peer.trace))
        gc.collect()
        self.peer.pause_roots = False
        self.assertEqual(self.peer.wait_native(request), 42)
        self.assertFalse(self.peer.runtime.roots)

    def test_cancel_before_pin_ack_never_reaches_remote_runtime(self):
        self.peer.pause_roots = True
        request = self.peer.submit_native("increment", [])
        self.pair.drive_until_idle()
        self.peer.endpoint.cancel(request)
        self.peer.pause_roots = False
        self.pair.drive_until_idle()
        self.assertEqual(self.peer.endpoint.snapshot(request)["outcome"], "CANCELLED")
        self.assertFalse(self.peer.runtime.roots)
        self.assertEqual(self.peer.call_native("counter", []), 0)

    def test_copy_buffer_holder_survives_until_reply(self):
        self.peer.allocate_buffer("b", b"\x01\x02\x03\x04")
        request = self.peer.submit_buffer("b")
        self.peer.buffers.owner_release("b")
        self.assertEqual(len(self.peer.allocator.allocations), 1)
        self.assertEqual(self.peer.wait_native(request), 10)
        self.assertFalse(self.peer.allocator.allocations)
        self.assertFalse(self.peer.allocator.mappings)

    def test_backpressure_burst_is_bounded_and_drains(self):
        requests = [self.peer.submit_native("add", [i, 1]) for i in range(16)]
        for i, request in enumerate(requests):
            self.assertEqual(self.peer.wait_native(request), i+1)
        self.assertLessEqual(self.peer.peak_outbox, self.peer.max_outbox)
        self.assertFalse(self.peer.runtime.roots)
        self.assertFalse(self.peer.pending_messages)

    def test_stale_reply_epoch_cannot_complete_request(self):
        self.peer.pause_roots = True
        request = self.peer.submit_native("constant", [])
        self.pair.drive_until_idle()
        self.peer.accept({"kind": "RESULT", "request": request, "result": {"type": "integer", "decimal": "99"}, "epoch": 0})
        self.assertFalse(self.peer.endpoint.snapshot(request)["completed"])
        self.assertEqual(self.peer.rejected_epochs, 1)
        self.peer.pause_roots = False
        self.assertEqual(self.peer.wait_native(request), 42)

    def test_unsupported_input_is_rejected_before_admission(self):
        before = set(self.peer.endpoint.requests)
        with self.assertRaises(ComponentError) as error:
            self.peer.submit("identity", [{"type": "float32", "bits": "3fa00000"}])
        self.assertEqual(error.exception.code, "UnsupportedCapability")
        self.assertEqual(set(self.peer.endpoint.requests), before)
        self.assertFalse(self.peer.runtime.roots)

    def test_semantic_depth_limit_is_shared_by_delivery_modes(self):
        value = 0
        for _ in range(10):
            value = [value]
        before = set(self.peer.endpoint.requests)
        with self.assertRaises(ComponentError):
            self.peer.submit_native("identity", [value])
        self.assertEqual(set(self.peer.endpoint.requests), before)
        self.assertEqual(self.peer.call_native("constant", []), 42)


class DirectFlowTests(FlowTests):
    mode = "direct"

    def test_direct_delivery_has_no_codec_roundtrip(self):
        self.assertEqual(self.peer.call_native("constant", []), 42)
        self.assertEqual(self.peer.codec_encodes + self.peer.codec_decodes, 0)

    def test_timeout_keeps_root_until_actual_late_completion(self):
        server = self.pair.server
        request = self.peer.submit_native("increment", [], budget_ms=1)
        server.paused_requests.add(request)
        self.pair.drive_until_idle()
        self.peer.endpoint.advance(2)
        self.pair.drive_until_idle()
        self.assertEqual(self.peer.endpoint.snapshot(request)["outcome"], "UNKNOWN")
        self.assertTrue(self.peer.runtime.roots)
        self.assertEqual(server.fixture_state["counter"], 0)
        server.paused_requests.remove(request)
        self.assertEqual(self.peer.wait_native(request), 1)
        self.assertFalse(self.peer.runtime.roots)
        self.assertEqual(sum(e["kind"] == "Complete" and e["request"] == request for e in self.peer.trace), 1)

    def test_real_ownership_root_finalizer_and_gc_policy(self):
        obj = self.peer.export_value("o", 42, "held")
        probe = weakref.ref(obj)
        del obj
        gc.collect()
        self.assertIsNotNone(probe())
        rooted = self.peer.collection_plan()
        self.assertEqual(rooted.candidates, ())
        class Proxy:
            pass
        proxy = Proxy()
        self.peer.finalizer_tokens["o"] = "held"
        weakref.finalize(proxy, self.peer.runtime.enqueue_release, "o")
        del proxy
        self.assertIsNotNone(probe())
        self.peer.runtime.collect()
        gc.collect()
        self.assertIsNone(probe())
        self.assertFalse(self.peer.gc_policy.valid(rooted, self.peer.collection_plan().snapshot))

    def test_close_cannot_silently_drop_live_export(self):
        self.peer.export_value("o", 42, "live")
        with self.assertRaises(ComponentError) as error:
            self.peer.close()
        self.assertEqual(error.exception.code, "UnresolvedWork")
        self.peer.ownership.release("o", "live")
        self.peer.step()

    def test_reply_outbox_saturation_keeps_completion_and_unpin(self):
        self.pair.server.max_outbox = 1
        requests = [self.peer.submit_native("add", [i, 1]) for i in range(4)]
        for i, request in enumerate(requests):
            self.assertEqual(self.peer.wait_native(request), i+1)
        self.pair.drive_until_idle()
        self.assertFalse(self.pair.server.runtime.roots)
        self.assertFalse(self.pair.server.protocol_errors)


class ProcessFlowTests(FlowTests):
    mode = "socket"

    def test_peer_is_an_independent_python_process(self):
        info = self.peer.call_native("inspect_peer", [])
        self.assertNotEqual(info["pid"], os.getpid())
        self.assertEqual(info["pid"], self.pair.process.pid)
        self.assertIn("py4c_components.ownership", info["modules"])
        self.assertGreater(self.peer.codec_encodes, 0)
        self.assertGreater(self.peer.codec_decodes, 0)

    def test_malformed_codec_frame_does_not_invoke_then_recovers(self):
        self.assertEqual(self.peer.transport.try_send(b"P4J1" + struct.pack("!I", 2) + b"\xff\xff"), "ACCEPTED")
        self.assertEqual(self.peer.call_native("counter", []), 0)
        self.assertEqual(self.peer.call_native("constant", []), 42)

    def test_malformed_flood_has_bounded_diagnostics(self):
        frame = b"P4J1" + struct.pack("!I", 2) + b"\xff\xff"
        for _ in range(160):
            while self.peer.transport.try_send(frame) == "WOULD_BLOCK":
                self.peer.step()
            self.peer.step()
        info = self.peer.call_native("inspect_peer", [])
        self.assertEqual(info["protocol_error_count"], 160)
        self.assertLessEqual(info["protocol_errors_retained"], 64)
        self.assertEqual(self.peer.call_native("counter", []), 0)

    def test_worker_loss_is_unknown_without_automatic_replay(self):
        request = self.peer.submit_native("wait_forever", [])
        self.pair.drive_until_worker_entered(request)
        self.pair.process.kill()
        self.pair.collect_worker()
        self.pair.drive_until_idle()
        self.assertEqual(self.peer.endpoint.snapshot(request)["outcome"], "UNKNOWN")
        self.assertTrue(self.peer.runtime.roots)
        self.assertEqual(sum(e["kind"] == "Deliver" and e["request"] == request for e in self.peer.trace), 1)
        self.peer.confirm_remote_death(self.pair.process.poll() is not None)
        self.assertFalse(self.peer.runtime.roots)

    def test_oversize_request_rejects_before_acceptance(self):
        before = set(self.peer.endpoint.requests)
        with self.assertRaises(ComponentError):
            self.peer.submit_native("identity", ["x"*8192])
        self.assertEqual(set(self.peer.endpoint.requests), before)
        self.assertFalse(self.peer.runtime.roots)
        self.assertEqual(self.peer.call_native("constant", []), 42)

    def test_close_releases_owned_buffers(self):
        self.peer.allocate_buffer("b", b"1234")
        self.peer.close()
        self.assertFalse(self.peer.allocator.allocations)
        self.assertFalse(self.peer.allocator.mappings)


class EnvelopeTests(unittest.TestCase):
    def test_reply_and_error_encode_decode(self):
        from py4c_components.codec import Codec
        codec = Codec()
        for message in [{"kind": "RESULT", "request": "r", "epoch": 1, "result": {"type": "boolean", "value": False}},
                        {"kind": "ERROR", "request": "r", "epoch": 1,
                         "error": {"code": "LanguageError", "message": "marker", "type": "ValueError"}}]:
            self.assertEqual(codec.decode(codec.encode(message)), message)

    def test_reply_schema_rejects_missing_and_extra_fields(self):
        from py4c_components.contract import validate_message
        for message in [{"kind": "RESULT", "request": "r", "epoch": 1},
                        {"kind": "ERROR", "request": "r", "epoch": True, "error": {}},
                        {"kind": "RESULT", "request": "r", "epoch": 1, "result": None, "target": "f"}]:
            with self.assertRaises(ComponentError):
                validate_message(message)


if __name__ == "__main__":
    unittest.main()
