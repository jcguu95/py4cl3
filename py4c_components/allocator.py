"""Bounded owned byte storage for copy-buffer composition; not an SHM allocator."""
from .contract import require, uint


class OwnedAllocator:
    def __init__(self, max_bytes=1048576):
        self.max_bytes = max_bytes
        self.allocations = {}
        self.mappings = {}
        self.counter = 0

    def allocate(self, size):
        uint(size, self.max_bytes, "InvalidBuffer")
        require(sum(len(b) for b in self.allocations.values()) + size <= self.max_bytes, "ResourceExhausted")
        self.counter += 1
        self.allocations[self.counter] = bytearray(size)
        return self.counter

    def map(self, handle):
        require(handle in self.allocations and handle not in self.mappings, "InvalidBuffer")
        self.mappings[handle] = memoryview(self.allocations[handle])
        return self.mappings[handle]

    def unmap(self, handle):
        self.mappings.pop(handle).release()

    def free(self, handle):
        require(handle not in self.mappings, "InvalidBuffer")
        del self.allocations[handle]
