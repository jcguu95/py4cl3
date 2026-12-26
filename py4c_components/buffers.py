"""Allocation/view state and checked byte spans, with an injected allocator."""
import threading
from .contract import identifier, require, uint

MAX = (1 << 64) - 1


class Buffers:
    def __init__(self, allocator, max_allocations=1024, max_bytes=1048576):
        self.allocator = allocator
        self.allocations = {}
        self.max_allocations, self.max_bytes = max_allocations, max_bytes
        self.lock = threading.RLock()

    def register(self, name, size, generation, pending=False):
        identifier(name)
        uint(size, self.max_bytes, "InvalidBuffer")
        uint(generation, MAX, "InvalidBuffer")
        with self.lock:
            require(name not in self.allocations, "InvalidBuffer")
            require(len(self.allocations) < self.max_allocations, "ResourceExhausted")
            self.allocations[name] = {"size": size, "generation": generation, "holders": set(),
                                      "owned": True, "released": False, "handle": None, "mapped": False,
                                      "pending": pending}

    def validate(self, name, generation, offset=0, length=None, shape=None, strides=None, item_size=1):
        with self.lock:
            state = self.allocations.get(name)
            require(state is not None and not state["released"] and not state["pending"] and generation == state["generation"]
                    and type(generation) is int, "InvalidBuffer")
            uint(offset, MAX, "InvalidBuffer")
            require(type(item_size) is int and 0 < item_size <= MAX, "InvalidBuffer")
            if shape is None:
                require(strides is None and length is not None, "InvalidBuffer")
                uint(length, MAX, "InvalidBuffer")
                low, high = offset, offset + length
            else:
                require(type(shape) is list and type(strides) is list and len(shape) == len(strides)
                        and len(shape) <= 32, "InvalidBuffer")
                count, low, high = 1, offset, offset
                empty = False
                for dimension, stride in zip(shape, strides):
                    uint(dimension, MAX, "InvalidBuffer")
                    require(type(stride) is int and -MAX <= stride <= MAX, "InvalidBuffer")
                    count *= dimension
                    require(count <= MAX, "InvalidBuffer")
                    empty |= dimension == 0
                    displacement = max(0, dimension - 1) * stride
                    require(-MAX <= displacement <= MAX, "InvalidBuffer")
                    low += min(0, displacement)
                    high += max(0, displacement)
                high += 0 if empty else item_size
                if empty:
                    low = high = offset
            require(0 <= low <= high <= state["size"] and high <= MAX, "InvalidBuffer")
            return [low, high]

    def acquire_mapping(self, name, holder):
        identifier(holder)
        with self.lock:
            state = self.allocations[name]
            require(not state["released"] and not state["pending"] and state["owned"], "InvalidBuffer")
            state["holders"].add(holder)

    def _retire(self, name):
        # External allocator calls are performed after releasing the state lock.
        with self.lock:
            state = self.allocations[name]
            if state["owned"] or state["holders"] or state["released"] or state["pending"]:
                return
            state["released"] = True
            handle, mapped = state["handle"], state["mapped"]
        if mapped:
            self.allocator.unmap(handle)
        self.allocator.free(handle if handle is not None else name)

    def owner_release(self, name):
        with self.lock:
            self.allocations[name]["owned"] = False
        self._retire(name)

    def release_mapping(self, name, holder):
        with self.lock:
            self.allocations[name]["holders"].discard(holder)
        self._retire(name)

    def expire_lease(self, holder):
        # Expiry is not evidence that an external mapping has disappeared.
        return None

    def allocate_and_map(self, name, size, generation=1):
        self.register(name, size, generation, pending=True)
        handle = None
        try:
            handle = self.allocator.allocate(size)
            self.allocator.map(handle)
        except Exception:
            if handle is not None:
                self.allocator.free(handle)
            with self.lock:
                self.allocations.pop(name)
            raise
        with self.lock:
            self.allocations[name].update(handle=handle, mapped=True, pending=False)
        self._retire(name)
