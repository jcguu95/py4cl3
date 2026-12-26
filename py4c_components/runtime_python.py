"""Local Python values, weak/strong roots and queued finalizer scheduling."""
import collections
import gc
import struct
import threading
import weakref
from .contract import ComponentError, identifier, require, uint, validate_value


def from_value(value):
    value = validate_value(value)
    tag = value["type"]
    if tag == "integer":
        return int(value["decimal"])
    if tag in ["boolean", "string"]:
        return value["value"]
    if tag == "bytes":
        return bytes.fromhex(value["hex"])
    if tag == "null":
        require(value["kind"] == "python-none", "UnsupportedCapability")
        return None
    if tag == "float64":
        return struct.unpack("!d", bytes.fromhex(value["bits"]))[0]
    if tag in ["list", "tuple"]:
        items = [from_value(v) for v in value["items"]]
        return items if tag == "list" else tuple(items)
    if tag == "map":
        output = {}
        for key, item in value["entries"]:
            key = from_value(key)
            try:
                require(key not in output, "UnsupportedCapability", "native map key collision")
                output[key] = from_value(item)
            except TypeError as error:
                raise ComponentError("UnsupportedCapability", "unhashable native map key") from error
        return output
    require(False, "UnsupportedCapability", "unsupported Python value tag: " + tag)


def to_value(value):
    if type(value) is bool:
        return {"type": "boolean", "value": value}
    if type(value) is int:
        return {"type": "integer", "decimal": str(value)}
    if type(value) is str:
        return validate_value({"type": "string", "value": value})
    if value is None:
        return {"type": "null", "kind": "python-none"}
    if type(value) is bytes:
        return {"type": "bytes", "hex": value.hex()}
    if type(value) is float:
        return {"type": "float64", "bits": struct.pack("!d", value).hex()}
    if type(value) in [list, tuple]:
        return {"type": "list" if type(value) is list else "tuple", "items": [to_value(v) for v in value]}
    if type(value) is dict:
        return {"type": "map", "entries": [[to_value(k), to_value(v)] for k, v in value.items()]}
    require(False, "UnsupportedCapability")


class LocalObject:
    def __init__(self, value):
        self.value = value


class PythonRuntime:
    def __init__(self, endpoint, max_entries=8192):
        self.endpoint = endpoint
        self.thread = threading.get_ident()
        self.weak = weakref.WeakValueDictionary()
        self.roots = {}
        self.revisions = {}
        self.finalizers = collections.deque()
        self.lock = threading.Lock()
        self.unsafe_calls = 0
        self.invocations = 0
        self.root_changes = 0
        self.callables = {}
        self.callbacks = {}
        self.max_entries = max_entries
        self.rejected_finalizers = 0

    def _thread(self):
        if threading.get_ident() != self.thread:
            self.unsafe_calls += 1
            raise ComponentError("WrongRuntimeThread")

    def register_callable(self, name, function):
        self._thread()
        identifier(name)
        require(callable(function), "InvalidCallable")
        require(name in self.callables or len(self.callables) < self.max_entries, "ResourceExhausted")
        self.callables[name] = function

    def invoke(self, name, arguments):
        self._thread()
        require(name in self.callables, "UnknownCallable")
        values = validate_value({"type": "list", "items": arguments})["items"]
        args = [from_value(v) for v in values]
        self.invocations += 1
        try:
            return to_value(self.callables[name](*args))
        except ComponentError:
            raise
        except Exception as error:
            raise ComponentError("LanguageError", str(error)) from error

    def create_object(self, name, value):
        self._thread()
        identifier(name)
        require(len(self.weak) + len(self.revisions) < self.max_entries, "ResourceExhausted")
        require(name not in self.weak and name not in self.revisions, "InvalidIdentity")
        obj = LocalObject(from_value(value))
        self.weak[name] = obj
        return obj  # caller owns the initial reference, not the observation alias

    def apply_root(self, name, revision, action):
        self._thread()
        uint(revision)
        require(action in ["acquire", "drop"], "InvalidRootEffect")
        require(name in self.revisions or len(self.revisions) < self.max_entries, "ResourceExhausted")
        if revision <= self.revisions.get(name, -1):
            return False
        if action == "acquire":
            obj = self.weak.get(name)
            require(obj is not None, "InvalidHandle")
            self.roots[name] = obj
        else:
            self.roots.pop(name, None)
        self.revisions[name] = revision
        self.root_changes += 1
        return True

    def invoke_object(self, name):
        self._thread()
        obj = self.weak.get(name)
        require(obj is not None, "InvalidHandle")
        return to_value(obj.value)

    def enqueue_release(self, name):
        # Safe from finalizer/foreign threads. No endpoint or user call here.
        with self.lock:
            if len(self.finalizers) >= self.max_entries:
                self.rejected_finalizers += 1
                return False  # caller retains unresolved work; no resource/root changes
            self.finalizers.append(name)
            return True

    def drain_finalizers(self):
        self._thread()
        with self.lock:
            pending = list(self.finalizers)
            self.finalizers.clear()
        for name in pending:
            self.endpoint.release(name)
        return len(pending)

    def collect(self):
        self._thread()
        gc.collect()
        self.drain_finalizers()

    def schedule_callback(self, name, callback):
        self._thread()
        require(name not in self.callbacks and len(self.callbacks) < self.max_entries, "ResourceExhausted")
        self.callbacks[name] = iter(callback())

    def step_callback(self, name):
        self._thread()
        try:
            return next(self.callbacks[name])
        except StopIteration:
            del self.callbacks[name]
            return None

    def close(self):
        self._thread()
        self.roots.clear()
        self.callbacks.clear()
        self.collect()
        self.callables.clear()
