"""ID-only acquisition and pin transitions. Root effects are externally drained."""
import collections
import threading
from .contract import identifier, require, uint


class Ownership:
    def __init__(self, max_objects=1024, max_tokens=4096, max_effects=4096):
        for value in [max_objects, max_tokens, max_effects]:
            uint(value)
            require(value > 0)
        self.max_objects, self.max_tokens = max_objects, max_tokens
        self.max_effects = max_effects
        self.objects = {}
        self.retired = set()
        self.effects = collections.deque()
        self.lock = threading.RLock()
        self.obsolete_drops = 0

    def _object(self, name):
        identifier(name)
        if name not in self.objects:
            require(len(self.objects) < self.max_objects, "ResourceExhausted")
            self.objects[name] = {"tokens": {}, "pins": set(), "revision": 0, "needed": False}
        return self.objects[name]

    def _update(self, name, state):
        needed = bool(state["tokens"] or state["pins"])
        if needed != state["needed"]:
            state["needed"] = needed
            state["revision"] += 1
            self.effects.append({"object": name, "revision": state["revision"],
                                 "action": "acquire" if needed else "drop"})

    def _credit(self, state, tokens, pins):
        if bool(tokens or pins) != state["needed"]:
            require(len(self.effects) < self.max_effects and state["revision"] < (1 << 64) - 1,
                    "ResourceExhausted")

    def acquire(self, name, holder, token, incarnation=1):
        identifier(holder)
        identifier(token)
        uint(incarnation)
        with self.lock:
            require((holder, incarnation) not in self.retired, "StaleIdentity")
            state = self._object(name)
            if token in state["tokens"]:
                require(state["tokens"][token] == (holder, incarnation), "InvalidIdentity")
                return
            require(sum(len(s["tokens"]) + len(s["pins"]) for s in self.objects.values()) < self.max_tokens,
                    "ResourceExhausted")
            tokens = {**state["tokens"], token: (holder, incarnation)}
            self._credit(state, tokens, state["pins"])
            state["tokens"] = tokens
            self._update(name, state)

    def release(self, name, token):
        identifier(name)
        identifier(token)
        with self.lock:
            state = self.objects.get(name)
            if state is None:
                return
            tokens = {t: h for t, h in state["tokens"].items() if t != token}
            self._credit(state, tokens, state["pins"])
            state["tokens"] = tokens
            self._update(name, state)

    def pin(self, name, request):
        identifier(request)
        with self.lock:
            state = self._object(name)
            if request not in state["pins"]:
                require(sum(len(s["tokens"]) + len(s["pins"]) for s in self.objects.values()) < self.max_tokens,
                        "ResourceExhausted")
                pins = state["pins"] | {request}
                self._credit(state, state["tokens"], pins)
                state["pins"] = pins
            self._update(name, state)

    def unpin(self, name, request):
        identifier(name)
        identifier(request)
        with self.lock:
            state = self.objects.get(name)
            if state is None:
                return
            pins = state["pins"] - {request}
            self._credit(state, state["tokens"], pins)
            state["pins"] = pins
            self._update(name, state)

    def retire(self, holder, incarnation, confirmed=False):
        identifier(holder)
        uint(incarnation)
        require(confirmed is True, "UnconfirmedDeath")
        with self.lock:
            changes = [(name, state, {t: h for t, h in state["tokens"].items() if h != (holder, incarnation)})
                       for name, state in self.objects.items()]
            transitions = [s for _, s, tokens in changes if bool(tokens or s["pins"]) != s["needed"]]
            require(len(self.effects) + len(transitions) <= self.max_effects and
                    all(s["revision"] < (1 << 64) - 1 for s in transitions), "ResourceExhausted")
            if (holder, incarnation) not in self.retired:
                require(len(self.retired) < self.max_tokens, "ResourceExhausted")
                self.retired.add((holder, incarnation))
            for name, state, tokens in changes:
                state["tokens"] = tokens
                self._update(name, state)

    def accept_effect(self, effect):
        with self.lock:
            state = self.objects.get(effect["object"])
            valid = state is not None and effect["revision"] == state["revision"] and (
                effect["action"] == ("acquire" if state["needed"] else "drop"))
            if not valid and effect["action"] == "drop":
                self.obsolete_drops += 1
            return valid

    def drain(self):
        with self.lock:
            effects = list(self.effects)
            self.effects.clear()
            return effects

    def snapshot(self, name):
        with self.lock:
            state = self.objects.get(name)
            require(state is not None, "InvalidHandle")
            return {"root_needed": state["needed"], "acquisitions": len(state["tokens"]),
                    "pins": len(state["pins"]), "revision": state["revision"]}
