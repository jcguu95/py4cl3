"""Deterministic endpoint transitions; no real ownership, runtime or delivery."""
import collections
import copy
import threading
from .contract import identifier, require, uint, validate_value


class Endpoint:
    def __init__(self, max_requests=4096):
        self.requests = {}
        self.effects = collections.deque()
        self.now = 0
        self.max_requests = max_requests
        self.lock = threading.RLock()

    def submit(self, request, target, arguments, budget_ms=None, incoming=True):
        identifier(request)
        identifier(target)
        arguments = validate_value({"type": "list", "items": arguments})["items"]
        if budget_ms is not None:
            uint(budget_ms)
        signature = (target, arguments, budget_ms, incoming)
        with self.lock:
            if request in self.requests:
                require(self.requests[request]["signature"] == signature, "DuplicateConflict")
                return "DUPLICATE"
            require(len(self.requests) < self.max_requests, "ResourceExhausted")
            self.requests[request] = {"signature": signature, "incoming": incoming,
                "deadline": None if budget_ms is None else self.now + budget_ms,
                "phase": "pin-pending", "terminal": False, "outcome": "PENDING",
                "completed": False, "result": None, "pinned": True}
            self.effects.append({"kind": "Pin", "request": request})
            return "ACCEPTED"

    def acknowledge_pin(self, request):
        with self.lock:
            state = self.requests.get(request)
            if state is None or state["phase"] != "pin-pending":
                return
            if state["terminal"]:
                state["phase"] = "cancelled-before-invoke"
                state["completed"] = True
                if state["pinned"]:
                    state["pinned"] = False
                    self.effects.append({"kind": "Unpin", "request": request})
                return
            state["phase"] = "invoking" if state["incoming"] else "sent"
            target, arguments, _, _ = state["signature"]
            self.effects.append({"kind": "Invoke" if state["incoming"] else "Deliver",
                                 "request": request, "target": target, "arguments": copy.deepcopy(arguments)})

    def _terminal(self, request, state, outcome):
        state["outcome"] = outcome
        if not state["terminal"]:
            state["terminal"] = True
            self.effects.append({"kind": "Complete", "request": request, "outcome": outcome})

    def complete(self, request, result=None, error=None, remote_reply=False):
        if error is None:
            result = validate_value(result)
        with self.lock:
            state = self.requests.get(request)
            if state is None or state["completed"]:
                return False
            require(state["phase"] in ["invoking", "sent"], "InvalidTransition")
            require(remote_reply != state["incoming"], "InvalidTransition")
            state["result"] = copy.deepcopy(result if error is None else error)
            state["completed"] = True
            state["phase"] = "completed"
            self._terminal(request, state, "ERROR" if error else "COMPLETED")
            if state["pinned"]:
                state["pinned"] = False
                self.effects.append({"kind": "Unpin", "request": request})
            return True

    def advance(self, milliseconds):
        uint(milliseconds)
        with self.lock:
            self.now += milliseconds
            for request, state in self.requests.items():
                if not state["completed"] and state["deadline"] is not None and self.now >= state["deadline"]:
                    self._terminal(request, state, "CANCELLED" if state["phase"] == "pin-pending" else "UNKNOWN")

    def cancel(self, request):
        with self.lock:
            state = self.requests.get(request)
            if state is not None and not state["completed"]:
                # An accepted request may already execute. No unpin or automatic retry.
                self._terminal(request, state, "CANCELLED" if state["phase"] == "pin-pending" else "UNKNOWN")

    def connection_lost(self, confirmed_death=False):
        with self.lock:
            for request, state in self.requests.items():
                if state["incoming"] or state["completed"]:
                    continue
                self._terminal(request, state, "UNKNOWN")
                if confirmed_death:
                    state["completed"] = True
                    state["phase"] = "owner-lost"
                    if state["pinned"]:
                        state["pinned"] = False
                        self.effects.append({"kind": "Unpin", "request": request})

    def snapshot(self, request):
        with self.lock:
            return copy.deepcopy(self.requests[request])

    def drain(self):
        with self.lock:
            effects = list(self.effects)
            self.effects.clear()
            return effects
