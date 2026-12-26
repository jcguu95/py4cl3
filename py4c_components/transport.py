"""Bounded opaque frames over a supplied nonblocking Unix stream socket."""
import collections
import socket
import struct
from .contract import require, uint


class SocketTransport:
    def __init__(self, connection, capacity=32, frame_bytes=4096):
        uint(capacity, 4096)
        require(capacity > 0)
        uint(frame_bytes, 1048576)
        require(frame_bytes > 0)
        require(connection.family == socket.AF_UNIX, "UnsupportedTransport")
        self.socket = connection
        self.socket.setblocking(False)
        self.capacity, self.frame_bytes = capacity, frame_bytes
        self.outgoing, self.incoming = collections.deque(), collections.deque()
        self.offset = 0
        self.partial = bytearray()
        self.expected = None
        self.closed = False
        self.sent_frames = self.received_frames = self.sent_bytes = self.received_bytes = 0
        self.peak_queue = 0

    def try_send(self, frame):
        require(type(frame) is bytes and len(frame) <= self.frame_bytes, "ProtocolError")
        if self.closed:
            return "CLOSED"
        if len(self.outgoing) >= self.capacity:
            return "WOULD_BLOCK"
        self.outgoing.append(struct.pack("!I", len(frame)) + frame)
        self.peak_queue = max(self.peak_queue, len(self.outgoing))
        return "ACCEPTED"

    def poll(self, budget=64):
        uint(budget, 4096)
        if self.closed:
            return
        try:
            for _ in range(budget):
                if not self.outgoing:
                    break
                frame = self.outgoing[0]
                try:
                    sent = self.socket.send(memoryview(frame)[self.offset:])
                except BlockingIOError:
                    break
                if sent == 0:
                    self.closed = True
                    return
                self.sent_bytes += sent
                self.offset += sent
                if self.offset == len(frame):
                    self.outgoing.popleft()
                    self.offset = 0
                    self.sent_frames += 1
            for _ in range(budget):
                if len(self.incoming) >= self.capacity:
                    break
                needed = (4 if self.expected is None else self.expected) - len(self.partial)
                if needed:
                    try:
                        chunk = self.socket.recv(needed)
                    except BlockingIOError:
                        break
                    if not chunk:
                        self.closed = True
                        return
                    self.received_bytes += len(chunk)
                    self.partial.extend(chunk)
                    if len(self.partial) < (4 if self.expected is None else self.expected):
                        continue
                if self.expected is None:
                    self.expected = struct.unpack("!I", self.partial)[0]
                    self.partial.clear()
                    if self.expected > self.frame_bytes:
                        self.closed = True
                        require(False, "ProtocolError", "oversized peer frame")
                else:
                    self.incoming.append(bytes(self.partial))
                    self.partial.clear()
                    self.expected = None
                    self.received_frames += 1
        except (BrokenPipeError, ConnectionResetError):
            self.closed = True

    def receive(self):
        return self.incoming.popleft() if self.incoming else None

    def close(self):
        self.closed = True
        self.socket.close()
