"""Known callable fixtures and case-owned lifecycle, with all real components."""
import hashlib
import json
import os
import select
import socket
import subprocess
import sys
import threading
import time
from py4c_components.composition import DirectDelivery, Peer


def install(peer):
    state = {"counter": 0, "evaluation_side_effects": 0}
    peer.fixture_state = state
    def increment():
        state["counter"] += 1
        return state["counter"]
    def marker():
        raise ValueError("marker")
    def inspect_peer():
        modules = sorted(n for n in sys.modules if n.startswith("py4c_components."))
        return {"pid": os.getpid(), "modules": modules,
                "protocol_error_count": peer.protocol_error_count, "protocol_errors_retained": len(peer.protocol_errors),
                "source_sha256": {n: hashlib.sha256(open(sys.modules[n].__file__, "rb").read()).hexdigest() for n in modules}}
    def wait_forever():
        print(json.dumps({"entered": peer.active_request}), file=sys.stderr, flush=True)
        threading.Event().wait()
    functions = {"identity": lambda x: x, "describe_received": lambda x: {"received": x},
                 "constant": lambda: 42, "add": lambda a, b: a+b, "double": lambda x: x*2,
                 "raise_marker": marker, "byte_sum": sum, "increment": increment,
                 "counter": lambda: state["counter"], "inspect_peer": inspect_peer,
                 "nested_callback": lambda x: peer.call_native("double", [x]), "wait_forever": wait_forever}
    for name, function in functions.items():
        peer.runtime.register_callable(name, function)


class LocalPair:
    def __init__(self):
        a, b = DirectDelivery(), DirectDelivery()
        a.remote, b.remote = b, a
        self.client, self.server = Peer("client", direct=a), Peer("server", direct=b)
        for peer in [self.client, self.server]:
            install(peer)
            peer.drive = self.drive

    def drive(self):
        return self.client.step() + self.server.step()

    def drive_until_idle(self):
        for _ in range(256):
            progress = self.drive()
            if not progress and not self.client.direct.incoming and not self.server.direct.incoming:
                return
        raise RuntimeError("direct pair did not settle")

    def close(self):
        self.drive_until_idle()
        self.client.close()
        self.server.close()


class ProcessPair:
    def __init__(self):
        local, remote = socket.socketpair()
        self.client = Peer("client", connection=local)
        install(self.client)
        self.process = subprocess.Popen([sys.executable, "-m", "conformance.integration_worker", "--fd", str(remote.fileno())],
            pass_fds=(remote.fileno(),), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        remote.close()
        self.client.drive = self.drive
        self.stdout, self.stderr = b"", b""
        self.collected = False
        try:
            self.client.call_native("constant", [], timeout=5)  # actual handshake, not a sleep
        except Exception:
            self.process.kill()
            self.collect_worker()
            self.client.confirm_remote_death(True)
            self.client.close()
            raise

    def drive(self):
        return self.client.step()

    def drive_until_idle(self):
        quiet = 0
        for _ in range(256):
            progress = self.drive()
            if progress or self.client.pending_messages or self.client.transport.outgoing:
                quiet = 0
            else:
                quiet += 1
            if quiet >= 8:
                return
            if not self.client.transport.closed:
                select.select([self.client.transport.socket], [], [], 0.005)
        raise RuntimeError("process pair did not settle")

    def drive_until_worker_entered(self, request):
        end = time.monotonic() + 5
        marker = json.dumps({"entered": request}).encode()
        while time.monotonic() < end:
            self.drive()
            ready, _, _ = select.select([self.process.stderr], [], [], 0.005)
            if ready:
                self.stderr += os.read(self.process.stderr.fileno(), 4096)
                if marker in self.stderr:
                    return
            if self.process.poll() is not None:
                break
        raise RuntimeError("worker entry barrier not observed")

    def collect_worker(self):
        if not self.collected:
            out, err = self.process.communicate(timeout=5)
            self.stdout += out
            self.stderr += err
            self.collected = True

    def close(self):
        unresolved = any(not s["completed"] for s in self.client.endpoint.requests.values())
        if unresolved and self.process.poll() is None:
            self.process.kill()  # fixture-owned process; preserves UNKNOWN outcome
            self.collect_worker()
        if self.process.poll() is not None:
            self.client.confirm_remote_death(True)
        self.client.close()
        try:
            self.collect_worker()
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.collect_worker()
            raise RuntimeError("worker shutdown did not complete")


def create_pair(mode):
    return LocalPair() if mode == "direct" else ProcessPair()
