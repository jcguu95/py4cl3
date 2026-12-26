"""Real independent SBCL and Python endpoints over the existing P4J1 protocol."""
import multiprocessing
import json
import os
from pathlib import Path
import select
import socket
import struct
import subprocess
import tempfile
import time
import unittest

from py4c_components.codec import Codec
from py4c_components.composition import Peer
from py4c_components.contract import ComponentError

WORKER = Path(__file__).resolve().parents[1] / "common-lisp" / "worker.lisp"


class LispPair:
    def __init__(self, name="cl"):
        self.directory = tempfile.TemporaryDirectory(prefix="py4c-")
        path = str(Path(self.directory.name) / "peer.sock")
        self.listener = socket.socket(socket.AF_UNIX)
        self.listener.bind(path)
        self.listener.listen(1)
        self.listener.settimeout(10)
        self.log = tempfile.TemporaryFile()
        self.process = subprocess.Popen(
            [os.environ.get("SBCL", "sbcl"), "--no-sysinit", "--no-userinit",
             "--disable-debugger", "--script", str(WORKER), path, name],
            stdout=self.log, stderr=subprocess.STDOUT,
        )
        try:
            connection, _ = self.listener.accept()
            self.peer = Peer("python-" + name, connection=connection, max_requests=64)
            self.peer.runtime.register_callable(
                "py_callback", lambda x: self.peer.call_native("double", [x]) + 1)
        except Exception:
            self.process.terminate()
            self.process.wait(timeout=10)
            self.log.seek(0)
            detail = self.log.read().decode(errors="replace")
            self.log.close()
            self.listener.close()
            self.directory.cleanup()
            raise RuntimeError("SBCL failed to connect: " + detail)

    def close(self):
        # This fixture owns only its child. Never touches shared runtimes.
        self.peer.transport.close()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            self.process.wait(timeout=5)
        self.listener.close()
        self.log.close()
        self.directory.cleanup()


def topology_child(name, output):
    pair = None
    try:
        pair = LispPair(name)
        pid = pair.peer.call_native("pid", [])
        result = pair.peer.call_native("nested", [21])
        output.put((os.getpid(), pid, pair.process.pid, result, None))
    except Exception as error:
        output.put((os.getpid(), None, None, None, repr(error)))
    finally:
        if pair is not None:
            pair.close()


class CommonLispTests(unittest.TestCase):
    def setUp(self):
        self.pair = LispPair()
        self.peer = self.pair.peer

    def tearDown(self):
        self.pair.close()

    def test_values_and_recovery(self):
        values = [None, False, True, 2**127 + 19, "a\0繁體🙂", b"\0\xff",
                  [0, "x", False], ("tuple", None), {1: "integer", "1": "string"}, 1.25]
        for value in values:
            with self.subTest(value=value):
                self.assertEqual(self.peer.call_native("identity", [value]), value)
        with self.assertRaises(ComponentError) as error:
            self.peer.call_native("raise_marker", [])
        self.assertEqual(error.exception.code, "LanguageError")
        self.assertEqual(self.peer.call_native("add", [20, 22]), 42)
        self.assertEqual(self.peer.call_native("pid", []), self.pair.process.pid)
        self.assertNotEqual(self.pair.process.pid, os.getpid())
        self.assertFalse(self.peer.runtime.roots)

    def test_bidirectional_callback_reentry(self):
        self.assertEqual(self.peer.call_native("nested", [21]), 43)
        self.assertTrue(any(e["kind"] == "Invoke" and e["target"] == "py_callback"
                            for e in self.peer.trace))
        self.assertFalse(self.peer.runtime.roots)

    def test_retained_callback_survives_gc_then_releases(self):
        self.assertTrue(self.peer.call_native("install_probe", []))
        for _ in range(3):
            self.assertTrue(self.peer.call_native("gc_probe", []))
            self.assertEqual(self.peer.call_native("retained", [21]), 42)
        self.assertFalse(self.peer.call_native("release_probe", []))
        with self.assertRaises(ComponentError) as error:
            self.peer.call_native("retained", [21])
        self.assertEqual(error.exception.code, "UnknownCallable")

    def test_duplicate_callback_does_not_repeat_effect(self):
        count = []
        self.peer.runtime.register_callable("py_callback", lambda x: count.append(x) or x)
        request = self.peer.submit_native("nested", [21])
        self.peer.duplicate(request)
        message = self.peer._message(request)
        # Same JSON semantics with a different field order must not reinvoke.
        body = json.dumps(dict(reversed(list(message.items()))), separators=(",", ":")).encode()
        self.peer.transport.try_send(b"P4J1" + struct.pack("!I", len(body)) + body)
        self.assertEqual(self.peer.wait_native(request), 21)
        self.peer.duplicate(request)
        for _ in range(10):
            self.peer.step()
            select.select([self.peer.transport.socket], [], [], .002)
        self.assertEqual(count, [21])
        self.assertFalse(self.peer.runtime.roots)

    def test_malformed_frame_and_stale_epoch_recover(self):
        frame = b"P4J1" + struct.pack("!I", 2) + b"{}"
        self.peer.transport.try_send(frame)
        stale = {"kind": "CALL", "request": "stale", "epoch": 0, "target": "add",
                 "arguments": [{"type": "integer", "decimal": "1"}]}
        self.peer.transport.try_send(Codec().encode(stale))
        self.assertEqual(self.peer.call_native("add", [20, 22]), 42)

    def test_multiple_outstanding_calls(self):
        requests = [self.peer.submit_native("add", [i, 1]) for i in range(8)]
        self.assertEqual([self.peer.wait_native(r) for r in requests], list(range(1, 9)))
        self.assertFalse(self.peer.runtime.roots)

    def test_python_disconnect_unknown_retains_until_confirmed_death(self):
        # Stop only the fixture child before admission; Python has delivered a
        # request whose remote outcome cannot be observed. No automatic replay.
        import signal
        self.pair.process.send_signal(signal.SIGSTOP)
        request = self.peer.submit_native("add", [20, 22])
        for _ in range(3):
            self.peer.step()
        self.pair.process.kill()
        self.pair.process.wait(timeout=5)
        with self.assertRaises(ComponentError) as error:
            self.peer.wait_native(request, timeout=1)
        self.assertEqual(error.exception.code, "UNKNOWN")
        self.assertTrue(self.peer.runtime.roots)
        self.peer.confirm_remote_death(self.pair.process.poll() is not None)
        self.assertFalse(self.peer.runtime.roots)


class MultiInstanceTests(unittest.TestCase):
    def test_common_lisp_outgoing_timeout_retains_roots_without_replay(self):
        with tempfile.TemporaryDirectory(prefix="py4c-") as directory:
            path = str(Path(directory) / "timeout.sock")
            with socket.socket(socket.AF_UNIX) as listener:
                listener.bind(path)
                listener.listen(1)
                listener.settimeout(10)
                child = subprocess.Popen(
                    [os.environ.get("SBCL", "sbcl"), "--no-sysinit", "--no-userinit",
                     "--disable-debugger", "--script", str(WORKER.with_name("timeout-probe.lisp")), path],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                try:
                    connection, _ = listener.accept()
                    with connection:
                        output, errors = child.communicate(timeout=5)
                        self.assertEqual(child.returncode, 0, errors.decode(errors="replace"))
                        self.assertIn(b"UNKNOWN ROOTS=1 REQUESTS=1 NO-REPLAY", output)
                        connection.settimeout(1)
                        data = bytearray()
                        while True:
                            chunk = connection.recv(8192)
                            if not chunk:
                                break
                            data.extend(chunk)
                        length = struct.unpack("!I", data[:4])[0]
                        self.assertEqual(len(data), length + 4)  # exactly one sent frame
                        message = Codec().decode(bytes(data[4:]))
                        self.assertEqual(message["target"], "unanswered")
                finally:
                    if child.poll() is None:
                        child.kill()
                    child.communicate(timeout=5)

    def test_two_common_lisp_and_two_python_interpreters(self):
        context = multiprocessing.get_context("spawn")
        output = context.Queue()
        children = [context.Process(target=topology_child, args=("cl" + str(i), output))
                    for i in range(2)]
        try:
            for child in children:
                child.start()
            results = [output.get(timeout=30) for _ in children]
            for child in children:
                child.join(timeout=10)
                self.assertFalse(child.is_alive())
                self.assertEqual(child.exitcode, 0)
            self.assertEqual(len({r[0] for r in results}), 2)
            self.assertEqual(len({r[1] for r in results}), 2)
            for python_pid, lisp_pid, child_pid, result, error in results:
                self.assertIsNone(error)
                self.assertNotEqual(python_pid, lisp_pid)
                self.assertEqual(lisp_pid, child_pid)
                self.assertEqual(result, 43)
        finally:
            for child in children:
                if child.is_alive():
                    child.terminate()
                    child.join(timeout=5)
            output.close()
            output.join_thread()


if __name__ == "__main__":
    unittest.main()
