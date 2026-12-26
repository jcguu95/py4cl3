"""Explicit assembly of real Python components; ordinary modules stay isolated."""
import collections
import copy
import inspect
import select
import time
from .allocator import OwnedAllocator
from .buffers import Buffers
from .codec import Codec
from .contract import ComponentError, identifier, require, validate_message
from .endpoint import Endpoint
from .gc_policy import GCPolicy, Snapshot
from .ownership import Ownership
from .runtime_python import PythonRuntime, from_value, to_value
from .transport import SocketTransport


class DirectDelivery:
    def __init__(self, capacity=2):
        self.capacity = capacity
        self.incoming = collections.deque()
        self.remote = None
        self.closed = False

    def try_send(self, message):
        if self.closed or self.remote.closed:
            return "CLOSED"
        if len(self.remote.incoming) >= self.capacity:
            return "WOULD_BLOCK"
        self.remote.incoming.append(validate_message(message))
        return "ACCEPTED"


class Peer:
    def __init__(self, name, connection=None, direct=None, capacity=2, max_requests=64):
        identifier(name)
        require(len(name) <= 64, "InvalidIdentity")
        require((connection is None) != (direct is None), "InvalidConfiguration")
        self.name = name
        self.endpoint = Endpoint(max_requests=max_requests)
        self.ownership = Ownership(max_objects=max_requests+16)
        self.runtime = PythonRuntime(self)
        self.allocator = OwnedAllocator()
        self.buffers = Buffers(self.allocator)
        self.gc_policy = GCPolicy()
        self.codec = Codec()
        self.transport = SocketTransport(connection, capacity=capacity) if connection is not None else None
        self.direct = direct
        self.drive = self.step
        self.counter = 0
        self.epoch = 1
        self.trace = []
        self.root_trace = []
        self.pending_messages = collections.deque()
        self.pending_effects = collections.deque()
        self.pending_roots = collections.deque()
        self.pending_invokes = {}
        self.paused_requests = set()
        self.pause_roots = False
        self.pin_names = {}
        self.temporary_roots = {}
        self.buffer_calls = {}
        self.exports = set()
        self.finalizer_tokens = {}
        self.max_outbox = max_requests * 2
        self.peak_outbox = self.codec_encodes = self.codec_decodes = 0
        self.rejected_epochs = 0
        self.protocol_errors = []
        self.protocol_error_count = 0
        self.active_request = None
        self.closed = False

    def submit(self, target, arguments, request=None, budget_ms=None):
        require(not self.closed, "Closed")
        require(len(self.pending_messages) < self.max_outbox, "ResourceExhausted")
        if request is None:
            request = str(self.counter)
            self.counter += 1
        request = self.name + ":" + request
        identifier(request)
        message = self._validate({"kind": "CALL", "request": request, "target": target,
                                  "arguments": arguments, "epoch": self.epoch})
        from_value({"type": "list", "items": message["arguments"]})
        if self.transport is not None:
            self.codec.encode(message)  # rejection before admission or installation of pins
            self.codec_encodes += 1
        self.endpoint.submit(request, target, message["arguments"], budget_ms, incoming=False)
        return request

    def submit_native(self, target, arguments, **options):
        return self.submit(target, [to_value(v) for v in arguments], **options)

    def call(self, target, arguments, timeout=3):
        return self.wait(self.submit(target, arguments), timeout)

    def call_native(self, target, arguments, timeout=3):
        return from_value(self.call(target, [to_value(v) for v in arguments], timeout))

    def wait(self, request, timeout=3):
        deadline = time.monotonic() + timeout
        while True:
            self.drive()
            state = self.endpoint.snapshot(request)
            if state["completed"]:
                if state["outcome"] == "COMPLETED":
                    return state["result"]
                if state["outcome"] == "ERROR":
                    raise ComponentError(state["result"]["code"], state["result"]["message"])
                raise ComponentError(state["outcome"])
            if state["outcome"] == "UNKNOWN" and self._lost():
                raise ComponentError("UNKNOWN", "connection lost; no automatic replay")
            if time.monotonic() >= deadline:
                self.endpoint.cancel(request)
                self._effects()
                raise ComponentError("UNKNOWN", "outer deadline; accepted work retained without replay")
            if self.transport is not None:
                select.select([self.transport.socket], [], [], 0.002)

    def wait_native(self, request, timeout=3):
        return from_value(self.wait(request, timeout))

    def _message(self, request):
        state = self.endpoint.snapshot(request)
        target, arguments, _, _ = state["signature"]
        return {"kind": "CALL", "request": request, "target": target, "arguments": arguments, "epoch": self.epoch}

    def duplicate(self, request):
        self._queue(self._message(request))

    def _queue(self, message):
        require(len(self.pending_messages) < self.max_outbox, "ResourceExhausted")
        message = self._validate(message)
        frame = None
        if self.transport is not None:
            frame = self.codec.encode(message)
            self.codec_encodes += 1
        self.pending_messages.append((message, frame))
        self.peak_outbox = max(self.peak_outbox, len(self.pending_messages))

    def _roots(self):
        self.pending_roots.extend(self.ownership.drain())
        if self.pause_roots:
            return
        while self.pending_roots:
            effect = self.pending_roots[0]
            valid = self.ownership.accept_effect(effect)
            if valid:
                self.runtime.apply_root(effect["object"], effect["revision"], effect["action"])
            self.root_trace.append({**effect, "valid": valid, "runtime_rooted": effect["object"] in self.runtime.roots})
            self.pending_roots.popleft()
        for request in list(self.temporary_roots):
            name = self.pin_names[request]
            if name in self.runtime.roots:
                self.endpoint.acknowledge_pin(request)
                del self.temporary_roots[request]

    def _response(self, request):
        state = self.endpoint.snapshot(request)
        if state["outcome"] == "COMPLETED":
            return {"kind": "RESULT", "request": request, "epoch": self.epoch, "result": state["result"]}
        if state["outcome"] == "ERROR":
            return {"kind": "ERROR", "request": request, "epoch": self.epoch, "error": state["result"]}
        return None

    def _invoke(self, effect):
        request = effect["request"]
        previous_request = self.active_request
        self.active_request = request
        try:
            function = self.runtime.callables.get(effect["target"])
            if function is not None:
                try:
                    inspect.signature(function).bind(*effect["arguments"])
                except TypeError as error:
                    raise ComponentError("ArgumentError", str(error)) from error
                except ValueError:
                    pass  # callable has no inspectable signature; runtime contains the error
            result = self.runtime.invoke(effect["target"], effect["arguments"])
            if self.transport is not None:
                try:
                    self.codec.encode({"kind": "RESULT", "request": request, "epoch": self.epoch, "result": result})
                except ComponentError as error:
                    raise ComponentError("ResultTooLarge", str(error)) from error
            self.endpoint.complete(request, result)
        except ComponentError as error:
            self.endpoint.complete(request, error={"code": error.code, "message": str(error)[:512], "type": type(error).__name__})
        finally:
            self.active_request = previous_request

    def _effects(self):
        for _ in range(512):
            self.pending_effects.extend(self.endpoint.drain())
            if not self.pending_effects:
                return
            effect = self.pending_effects[0]
            request = effect["request"]
            response = self._response(request) if effect["kind"] == "Complete" and self.endpoint.snapshot(request)["incoming"] else None
            if (effect["kind"] == "Deliver" or response is not None) and len(self.pending_messages) >= self.max_outbox:
                return  # keep Complete and the following Unpin until delivery has credit
            # A callback may reenter step() while this effect is executing.
            # Remove it before invoking user code; blocked deliveries stay above.
            self.pending_effects.popleft()
            self.trace.append(copy.deepcopy(effect))
            if effect["kind"] == "Pin":
                if request not in self.pin_names:
                    name = "pin:" + self.name + ":" + str(len(self.pin_names))
                    self.pin_names[request] = name
                    arguments = self.endpoint.snapshot(request)["signature"][1]
                    self.temporary_roots[request] = self.runtime.create_object(name, {"type": "list", "items": arguments})
                self.ownership.pin(self.pin_names[request], request)
                self._roots()
            elif effect["kind"] == "Deliver":
                self._queue(self._message(request))
            elif effect["kind"] == "Invoke":
                if request in self.paused_requests:
                    self.pending_invokes[request] = effect
                else:
                    self._invoke(effect)
            elif response is not None:
                self._queue(response)
            elif effect["kind"] == "Unpin":
                self.ownership.unpin(self.pin_names[request], request)
                self._roots()
                if request in self.buffer_calls:
                    name, holder = self.buffer_calls.pop(request)
                    self.buffers.release_mapping(name, holder)

    def accept(self, message):
        message = self._validate(message)
        if message["epoch"] != self.epoch:
            self.rejected_epochs += 1
            return
        request = message["request"]
        if message["kind"] == "CALL":
            try:
                from_value({"type": "list", "items": message["arguments"]})
            except ComponentError as error:
                self._queue({"kind": "ERROR", "request": request, "epoch": self.epoch,
                    "error": {"code": error.code, "message": str(error)[:512], "type": type(error).__name__}})
                return
            outcome = self.endpoint.submit(request, message["target"], message["arguments"], incoming=True)
            if outcome == "DUPLICATE":
                response = self._response(request)
                if response is not None:
                    self._queue(response)
        elif message["kind"] == "RESULT":
            self.endpoint.complete(request, message["result"], remote_reply=True)
        else:
            self.endpoint.complete(request, error=message["error"], remote_reply=True)
        self._effects()

    def _validate(self, message):
        return validate_message(message, self.codec.nested_depth, self.codec.decoded_bytes)

    def _lost(self):
        return self.transport.closed if self.transport is not None else self.direct.closed or self.direct.remote.closed

    def _protocol_error(self, error):
        self.protocol_error_count += 1
        if len(self.protocol_errors) < 64:
            self.protocol_errors.append(str(error)[:512])

    def step(self):
        self._roots()
        self._effects()
        for request in list(self.pending_invokes):
            if request not in self.paused_requests:
                self._invoke(self.pending_invokes.pop(request))
                self._effects()
        progress = 0
        if self.transport is not None:
            try:
                self.transport.poll()
            except ComponentError as error:
                self._protocol_error(error)
        while self.pending_messages:
            message, frame = self.pending_messages[0]
            outcome = self.transport.try_send(frame) if self.transport is not None else self.direct.try_send(message)
            if outcome != "ACCEPTED":
                break
            self.pending_messages.popleft()
            progress += 1
        for _ in range(64):
            frame = self.transport.receive() if self.transport is not None else (
                self.direct.incoming.popleft() if self.direct.incoming else None)
            if frame is None:
                break
            try:
                if self.transport is not None:
                    self.codec_decodes += 1
                    frame = self.codec.decode(frame)
                self.accept(frame)
            except ComponentError as error:
                self._protocol_error(error)
            progress += 1
        if self._lost():
            self.endpoint.connection_lost()
            self._effects()
        return progress

    def confirm_remote_death(self, evidence):
        require(evidence is True, "UnconfirmedDeath")
        self.endpoint.connection_lost(confirmed_death=True)
        self._effects()
        self.pending_messages.clear()

    def allocate_buffer(self, name, data):
        self.buffers.allocate_and_map(name, len(data))
        handle = self.buffers.allocations[name]["handle"]
        self.allocator.mappings[handle][:] = data

    def submit_buffer(self, name):
        state = self.buffers.allocations[name]
        self.buffers.validate(name, state["generation"], length=state["size"])
        holder = "call:" + str(self.counter)
        self.buffers.acquire_mapping(name, holder)
        try:
            request = self.submit_native("byte_sum", [bytes(self.allocator.mappings[state["handle"]])])
        except Exception:
            self.buffers.release_mapping(name, holder)
            raise
        self.buffer_calls[request] = (name, holder)
        return request

    def export_value(self, name, value, token):
        obj = self.runtime.create_object(name, to_value(value))
        self.ownership.acquire(name, "application", token)
        self.exports.add(name)
        self._roots()
        return obj

    def release(self, name):
        require(not self.runtime.lock.locked(), "UnsafeFinalizerReentry")
        token = self.finalizer_tokens.pop(name)
        self.ownership.release(name, token)
        self._roots()

    def collection_plan(self):
        nodes = sorted(self.exports)
        roots = [name for name in nodes if self.ownership.snapshot(name)["root_needed"]]
        return self.gc_policy.plan(Snapshot.create(1, nodes, [], roots))

    def close(self):
        if self.closed:
            return
        unresolved = [r for r, s in self.endpoint.requests.items() if not s["completed"]]
        require(not unresolved, "UnresolvedWork", "accepted work must be accounted for before close")
        require(not any(self.ownership.snapshot(name)["root_needed"] for name in self.exports),
                "UnresolvedWork", "live exports must be released before close")
        require(not any(s["holders"] for s in self.buffers.allocations.values()),
                "UnresolvedWork", "buffer holders must acknowledge release before close")
        for name in self.buffers.allocations:
            self.buffers.owner_release(name)
        if self.transport is not None:
            self.transport.close()
        else:
            self.direct.closed = True
        self.runtime.close()
        self.closed = True
