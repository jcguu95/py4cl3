"""Executable test plans for missing real subjects; never a runtime simulator.

All pauses are named barriers, not timing sleeps. Expected observations stay
in the controller. See HOSTILE-TESTS.md for fixture and threat-model contracts.
"""
import itertools
import random


def bounded(case, step, field, limit):
    case.check(step, ["data", field], limit, "at-most")


def add_integration(Case, save, integer):
    for attack in ["control-rewrite", "payload-rewrite", "truncate-after-check"]:
        c = Case("hostile-shm/reject-unsealed-" + attack, "hostile-shm", ["shm", "isolated"])
        c.step("create_hostile_segment", segment="s", access="peer-retains-write-and-truncate",
               attack=attack, process="isolated-byte-peer")
        c.expect(c.step("attach_hostile_segment", status="error", segment="s",
                        policy="untrusted-immutable"), "UnsafeSharedMemory", "error_code")
        c.observe("protocol", "untrusted_live_pointer_dereferences", 0)
        c.observe("protocol", "mapping_faults", 0)
        c.observe("CL1", "alive", True)
        save(c)
    for point in ["callback-entered", "nested-call-pinned", "reply-before-unpin"]:
        for event in ["last-holder-release", "disconnect", "cancel"]:
            c = Case("gc-races/" + point + "-" + event, "gc-races",
                     ["ownership", "callbacks", "isolated"])
            c.step("export_object", object="o", owner="Python1", holder="CL1", token="t")
            c.step("submit", request="r", target="held_callback", object="o", pause_at=point)
            c.step("wait_barrier", barrier=point)
            c.step("inject_lifecycle_event", event=event, object="o", request="r", token="t")
            c.step("collect_all", kind="full")
            c.observe("o", "destroyed", False)
            c.observe("r", "pin_present", True)
            c.step("release_barrier", barrier=point)
            # Disconnection can lose the reply, so execution evidence is separate.
            c.step("resolve_accepted_work", request="r", evidence="owner-completion")
            c.observe("r", "executions", 1)
            c.step("release_remaining_roots", object="o")
            c.step("collect_all_until_settled", max_cycles=32)
            c.observe("o", "destructions", 1)
            c.observe("r", "pins", 0)
            save(c)

    for point in ["root-acquire-before-ack", "root-drop-before-apply", "callback-before-return"]:
        c = Case("gc-races/finalizer-" + point, "gc-races", ["ownership", "callbacks"])
        c.step("install_finalizer_fixture", object="o", behavior="enqueue-release-and-reenter")
        c.step("schedule_finalizer", pause_at=point, delivery="runtime-safe-thread")
        c.step("wait_barrier", barrier=point)
        c.step("submit", request="r", target="constant", arguments=[])
        c.step("release_barrier", barrier=point)
        c.expect(c.step("await", request="r"), integer(42))
        c.observe("locks", "external_calls_while_locked", 0)
        c.observe("finalizers", "duplicate_effects", 0)
        c.observe("finalizers", "pending", 0)
        save(c)

    c = Case("gc-races/actual-storage-relocation", "gc-races", ["ownership", "buffer-shared", "relocation-fixture"])
    c.step("create_relocation_fixture", object="o", owner="CL1", size=4096, byte_pattern="index-mod-251")
    c.step("retain_foreign_view", object="o", holder="Python1")
    c.step("force_storage_relocation_or_reuse", object="o", max_attempts=32,
           evidence="address-before-after-or-retired-allocation-reuse")
    c.observe("o", "physical_relocation_or_reuse_observed", True)
    c.observe("o", "foreign_view_matches_pattern", True)
    c.observe("o", "stale_pointer_accesses", 0)
    save(c)

    for point in ["before-publish", "after-publish", "after-arm-before-sleep",
                  "reply-before-publish", "after-reply-publish", "ack-before-reuse"]:
        c = Case("shm-races/peer-exit-" + point, "shm-races", ["shm", "isolated"])
        c.step("submit", request="r", target="increment", arguments=[], pause_at=point)
        c.step("wait_barrier", barrier=point)
        c.step("terminate_barrier_peer", barrier=point, signal="KILL")
        c.step("resolve_loss", request="r", policy="preserve-unknown-no-replay")
        c.observe("r", "automatic_replays", 0)
        c.observe("r", "unresolved_resources_reused", False)
        s = c.step("read_loss_evidence", request="r")
        bounded(c, s, "executions", 1)
        bounded(c, s, "detection_ms", 5000)
        c.observe("CL1", "alive", True)
        save(c)

    for stale in ["ack", "reply", "release", "notification"]:
        c = Case("shm-races/stale-" + stale, "shm-races", ["shm"])
        c.step("capture_delayed_event", event=stale, slot=0, generation=1)
        c.step("complete_and_retire_generation", generation=1)
        c.step("start_generation", generation=2, capacity=2)
        c.step("submit", request="new", target="constant", arguments=[], pause_at="after-publish")
        c.step("wait_barrier", barrier="after-publish")
        c.step("deliver_delayed_event", event=stale, generation=1)
        c.observe("new", "premature_completions", 0)
        c.observe("new", "premature_slot_reuses", 0)
        c.step("release_barrier", barrier="after-publish")
        c.expect(c.step("await", request="new"), integer(42))
        save(c)

    for failure in ["allocate", "map", "notify", "descriptor-limit"]:
        c = Case("resource-pressure/" + failure, "resource-pressure", ["isolated", "backpressure"])
        c.step("capture_resource_baseline", after="warmup-and-cleanup", name="base")
        c.step("inject_one_failure", failure_operation=failure, error="ResourceExhausted")
        c.step("submit", request="r", target="increment", arguments=[])
        c.step("resolve_loss", request="r", policy="preserve-unknown-no-replay")
        c.observe("r", "automatic_replays", 0)
        c.step("remove_faults")
        c.step("resolve_accepted_work", request="r", evidence="owner-ledger-or-not-accepted")
        c.expect(c.step("call", target="constant", arguments=[]), integer(42))
        c.step("cleanup_until_settled", max_cycles=32)
        c.observe("resources", "unexplained_root_delta", 0)
        c.observe("resources", "unexplained_fd_delta", 0)
        c.observe("resources", "unexplained_mapping_delta", 0)
        save(c)

    c = Case("stress-schedules/one-hour-checkpointed-soak", "stress-schedules",
             ["isolated", "backpressure", "callbacks", "ownership", "soak"])
    c.value["timeout_seconds"] = 3780
    c.step("capture_resource_baseline", after="warmup-and-cleanup", name="base")
    c.step("run_workload", seed=101, duration_seconds=3600, peers=4, max_outstanding=64,
           queue_capacity=3, callback_depth=8, payload_sizes=[0, 4096, 65536, 8388608],
           phases=["idle", "burst", "paused-consumer", "cancel-storm", "drain"],
           scheduling="recorded-barriers", replay_unknown=False,
           checkpoint_interval_seconds=30, preserve_unknown_on_checkpoint=True)
    s = c.step("read_workload_metrics")
    for field in ["duplicate_executions", "stale_handle_successes", "premature_reclaims",
                  "silent_replays", "lost_accepted_work", "deadlocks"]:
        c.expect(s, 0, field)
    c.expect(s, True, "duration_completed")
    c.expect(s, True, "checkpoints_verified")
    c.expect(s, True, "all_outcomes_accounted")
    bounded(c, s, "peak_outstanding", 64)
    bounded(c, s, "peak_queue_occupancy_per_queue", 3)
    c.step("resolve_all_unknown", evidence="owner-ledgers", replay=False)
    c.step("cleanup_until_settled", max_cycles=32)
    for field in ["unexplained_root_delta", "unexplained_fd_delta", "unexplained_mapping_delta"]:
        c.observe("resources", field, 0)
    save(c)

    for seed in [11, 29, 47, 83]:
        c = Case("stress-schedules/seed-" + str(seed), "stress-schedules",
                 ["isolated", "backpressure", "callbacks", "ownership"])
        c.value["timeout_seconds"] = 90
        c.step("capture_resource_baseline", after="warmup-and-cleanup", name="base")
        c.step("run_workload", seed=seed, calls=4096, peers=4, max_outstanding=32,
               queue_capacity=2, callback_depth=4, payload_sizes=[0, 1, 4096, 65536],
               phases=["idle", "burst", "paused-consumer", "cancel-storm", "drain"],
               scheduling="recorded-barriers", replay_unknown=False)
        s = c.step("read_workload_metrics")
        for field in ["duplicate_executions", "stale_handle_successes", "premature_reclaims",
                      "silent_replays", "lost_accepted_work", "deadlocks"]:
            c.expect(s, 0, field)
        c.expect(s, True, "saturation_observed")
        c.expect(s, True, "all_outcomes_accounted")
        bounded(c, s, "peak_outstanding", 32)
        bounded(c, s, "peak_queue_occupancy_per_queue", 2)
        c.step("resolve_all_unknown", evidence="owner-ledgers", replay=False)
        c.step("cleanup_until_settled", max_cycles=32)
        for field in ["unexplained_root_delta", "unexplained_fd_delta", "unexplained_mapping_delta"]:
            c.observe("resources", field, 0)
        save(c)


def add_components(ComponentCase, save, integer, message):
    for order in itertools.permutations(["timeout", "cancel", "complete"]):
        c = ComponentCase("endpoint", "terminal-race-" + "-".join(order))
        c.step("deliver_request", request="r", target="constant", arguments=[], budget_ms=10)
        for event in order:
            if event == "timeout":
                c.step("advance_clock", milliseconds=11)
            elif event == "cancel":
                c.step("cancel_request", request="r")
            else:
                c.step("runtime_completed", request="r", result=integer(42))
        c.observe("effects", "invoke_requests", ["r"])
        c.observe("effects", "unpin_requests", ["r"])
        c.observe("effects", "automatic_replays", [])
        s = c.step("read_request_metrics", request="r")
        bounded(c, s, "terminal_deliveries", 1)
        c.expect(s, True, "completion_recorded")
        save(c)
    # All six linearizations of independent holder releases and pin removal.
    for order in itertools.permutations(["release-a", "release-b", "unpin"]):
        c = ComponentCase("ownership", "interleave-" + "-".join(order))
        for token in ["a", "b"]:
            c.step("acquire", object="o", holder=token, token=token)
        c.step("pin_call", object="o", request="r")
        remaining = set(order)
        for event in order:
            if event == "unpin":
                c.step("unpin_call", object="o", request="r")
            else:
                c.step("release_acquisition", object="o", token=event[-1])
            remaining.remove(event)
            c.observe("o", "root_needed", bool(remaining))
        c.observe("effects", "root_drops", ["o"])
        save(c)

    for stale in ["acquire-ack", "drop", "holder-death"]:
        c = ComponentCase("ownership", "stale-incarnation-" + stale)
        c.step("acquire", object="o", holder="h", token="old", incarnation=1)
        c.step("retire_holder", holder="h", incarnation=1, evidence="confirmed-exit")
        c.step("acquire", object="o", holder="h", token="new", incarnation=2)
        c.step("deliver_old_ownership_event", event=stale, holder="h", incarnation=1, token="old")
        c.observe("o", "root_needed", True)
        c.observe("o", "acquisitions", 1)
        save(c)

    for defect in ["shape-product-overflow", "stride-product-overflow", "negative-stride-underflow",
                   "item-size-zero", "rank-mismatch", "length-overflow"]:
        c = ComponentCase("buffers", "descriptor-" + defect)
        c.step("register_allocation", buffer="b", size=64, generation=1)
        c.step("build_descriptor_fixture", buffer="b", defect=defect)
        c.expect(c.step("validate_fixture_view", status="error", buffer="b"), "InvalidBuffer", "error_code")
        c.observe("allocator", "map_calls", 0)
        c.observe("allocator", "allocations_past_limit", 0)
        save(c)
    for failure in ["allocate", "map"]:
        c = ComponentCase("buffers", "injected-" + failure + "-failure")
        c.step("inject_allocator_failure", failure_operation=failure, error="ResourceExhausted")
        c.expect(c.step("allocate_and_map", status="error", buffer="b", size=64), "ResourceExhausted", "error_code")
        c.observe("allocator", "live_allocations", 0)
        c.observe("allocator", "live_mappings", 0)
        c.step("remove_allocator_faults")
        c.step("allocate_and_map", buffer="next", size=64)
        c.step("release_allocation", buffer="next")
        c.observe("allocator", "live_allocations", 0)
        save(c)

    # No assumed protobuf/custom wire layout: mutate the actual subject's frame.
    for seed in [3, 17, 31, 61]:
        rng = random.Random(seed)
        for defect in ["truncate-required-byte", "length-past-frame", "invalid-required-tag",
                       "depth-past-limit", "invalid-string-encoding", "length-past-allocation-limit"]:
            c = ComponentCase("codec", "generated-" + str(seed) + "-" + defect)
            c.step("configure_decode_limits", frame_bytes=4096, decoded_bytes=8192, nested_depth=8)
            c.step("encode", message=message, frame="valid")
            c.step("mutate_encoded_fixture", source="valid", frame="bad", defect=defect,
                   seed=seed, selector=rng.randrange(2**31), retain_bytes=True)
            c.expect(c.step("decode", status="error", frame="bad"), "ProtocolError", "error_code")
            c.observe("codec", "allocations_past_limit", 0)
            c.observe("codec", "runtime_invocations", 0)
            c.expect(c.step("decode", frame="valid"), message, "message")
            save(c)

    for capacity in [1, 2, 3]:
        c = ComponentCase("transport", "wrap-and-saturate-" + str(capacity))
        c.step("configure_queue", capacity=capacity)
        for cycle in range(4):
            frames = [bytes([cycle, i, 0, 255]).hex() for i in range(capacity)]
            c.step("pause_peer")
            for frame in frames:
                c.step("send_frame", hex=frame)
            c.expect(c.step("try_send_frame", hex="deadbeef"), "WOULD_BLOCK", "outcome")
            c.step("resume_peer")
            c.expect(c.step("receive_frames", count=capacity), frames, "frames")
        c.observe("transport", "queue_occupancy", 0)
        c.observe("transport", "overwritten_unread_frames", 0)
        save(c)
    c = ComponentCase("transport", "reject-second-producer", ["shm"])
    c.step("attach_producer", identity="a")
    c.expect(c.step("attach_producer", status="error", identity="b"), "UnsupportedTopology", "error_code")
    c.expect(c.step("exchange_frame", hex="010203"), "010203", "hex")
    save(c)
    for point in ["before-wait", "after-arm-before-sleep", "spin-to-block"]:
        c = ComponentCase("transport", "coalesced-spurious-" + point, ["shm"])
        c.step("schedule_notifications", point=point, spurious=8, coalesced=4)
        c.expect(c.step("exchange_frame", hex="00ff01"), "00ff01", "hex")
        c.observe("notifications", "lost", 0)
        c.observe("transport", "fabricated_frames", 0)
        save(c)
    for event in ["ack", "notification", "slot-release"]:
        c = ComponentCase("transport", "stale-generation-" + event, ["shm"])
        c.step("capture_transport_event", event=event, generation=1, slot=0)
        c.step("retire_transport_generation", generation=1)
        c.step("start_transport_generation", generation=2, capacity=1)
        c.step("pause_peer")
        c.step("send_frame", hex="010203")
        c.step("deliver_captured_transport_event", event=event, generation=1, slot=0)
        c.expect(c.step("try_send_frame", hex="04"), "WOULD_BLOCK", "outcome")
        c.step("resume_peer")
        c.expect(c.step("receive_frames", count=1), ["010203"], "frames")
        c.observe("transport", "overwritten_unread_frames", 0)
        save(c)

    for event in ["root-acquire", "edge-add", "inflight-add"]:
        c = ComponentCase("gc-policy", "invalidate-snapshot-" + event)
        c.step("set_snapshot", version=1, nodes=["A", "B"], edges=[["A", "B"], ["B", "A"]], roots=[])
        c.expect(c.step("plan_collection", plan="old"), ["A", "B"], "candidates")
        c.step("publish_new_snapshot", version=2, event=event, root="A", target="B")
        c.expect(c.step("validate_plan", plan="old"), False, "valid")
        c.observe("ownership-view", "root_drop_calls", 0)
        save(c)
    for size in [1, 17, 257]:
        nodes = ["n" + str(i) for i in range(size)]
        edges = [[nodes[i], nodes[(i+1) % size]] for i in range(size)]
        for rooted in [False, True]:
            c = ComponentCase("gc-policy", "ring-" + str(size) + "-" + str(rooted).lower())
            c.step("set_snapshot", version=1, nodes=nodes, edges=edges, roots=[nodes[0]] if rooted else [])
            c.expect(c.step("plan_collection"), [] if rooted else sorted(nodes), "candidates")
            c.observe("ownership-view", "root_drop_calls", 0)
            save(c)

    c = ComponentCase("runtime-adapter", "physical-relocation-or-reuse", ["relocation-fixture"])
    c.step("create_local_object", object="o", value=integer(42))
    c.step("apply_root_change", object="o", revision=1, action="acquire")
    c.step("force_storage_relocation_or_reuse", object="o", max_attempts=32,
           evidence="address-before-after-or-retired-allocation-reuse")
    c.observe("o", "physical_relocation_or_reuse_observed", True)
    c.expect(c.step("invoke_local_object", object="o"), integer(42))
    c.observe("o", "stale_pointer_accesses", 0)
    save(c)
    for point in ["callback-entered", "root-effect-pending"]:
        c = ComponentCase("runtime-adapter", "safe-finalizer-" + point)
        c.step("install_local_finalizer_fixture", object="o", behavior="enqueue-release-and-reenter")
        c.step("schedule_local_finalizer", pause_at=point, delivery="runtime-safe-thread")
        c.step("wait_barrier", barrier=point)
        c.step("release_barrier", barrier=point)
        c.step("collect_local_until_settled")
        c.observe("endpoint-double", "finalizer_release_effects", 1)
        c.observe("runtime", "calls_from_unsafe_thread", 0)
        c.observe("runtime", "external_calls_while_locked", 0)
        save(c)
    c = ComponentCase("runtime-adapter", "cleanup-convergence")
    c.step("warmup_local_runtime", cycles=8)
    c.step("capture_resource_baseline", after="warmup-and-cleanup", name="base")
    c.step("repeat_local_lifecycle", cycles=128, objects_per_cycle=32,
           callbacks_per_cycle=8, full_gc_every=4, final_cleanup_cycles=32)
    c.observe("runtime", "unexplained_live_object_delta", 0)
    c.observe("runtime", "unexplained_root_delta", 0)
    c.observe("runtime", "unexplained_fd_delta", 0)
    save(c)
