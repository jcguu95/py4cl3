"""Immutable graph snapshots and pure candidate plans; no runtime/root effects."""
from dataclasses import dataclass
from .contract import identifier, require, uint


@dataclass(frozen=True)
class Snapshot:
    version: int
    nodes: frozenset
    edges: tuple
    roots: frozenset
    inflight: frozenset

    @classmethod
    def create(cls, version, nodes, edges, roots=(), inflight=(), limit=8192):
        uint(version)
        require(len(nodes) <= limit and len(edges) <= limit * 4, "ResourceExhausted")
        require(len(nodes) == len(set(nodes)), "InvalidSnapshot")
        for node in nodes:
            identifier(node)
        known = frozenset(nodes)
        require(all(len(e) == 2 and e[0] in known and e[1] in known for e in edges), "InvalidSnapshot")
        require(set(roots) <= known and set(inflight) <= known, "InvalidSnapshot")
        return cls(version, known, tuple(tuple(e) for e in edges), frozenset(roots), frozenset(inflight))


@dataclass(frozen=True)
class Plan:
    snapshot: Snapshot
    candidates: tuple


class GCPolicy:
    def plan(self, snapshot):
        children = {n: [] for n in snapshot.nodes}
        for parent, child in snapshot.edges:
            children[parent].append(child)
        reached, pending = set(), list(snapshot.roots | snapshot.inflight)
        while pending:
            node = pending.pop()
            if node not in reached:
                reached.add(node)
                pending.extend(children[node])
        return Plan(snapshot, tuple(sorted(snapshot.nodes - reached)))

    def valid(self, plan, current):
        # Equality includes graph/root contents, not just a possibly reused version.
        return plan.snapshot == current
