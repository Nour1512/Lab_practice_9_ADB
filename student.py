"""In-memory replicated vector store for Practice 9."""
from __future__ import annotations
import bisect
import hashlib
import math
from collections import defaultdict
import numpy as np


class Unavailable(Exception):
    """A quorum or live copy is unavailable."""


class TransactionAborted(Exception):
    """A batch was rejected during prepare; no batch data was applied."""


def _hash(value: str) -> int:
    return int.from_bytes(hashlib.blake2b(value.encode("utf-8"), digest_size=8).digest(), "big")


class ShardedVectorStore:
    def __init__(self, nodes, dim: int, *, replication: int = 3, write_quorum: int = 2,
                 vnodes: int = 64, capacity: int | None = None):
        names = list(nodes)
        if (not names or any(not isinstance(n, str) or not n for n in names)
                or len(set(names)) != len(names)):
            raise ValueError("nodes must be distinct, non-empty names")
        if isinstance(dim, bool) or not isinstance(dim, int) or dim <= 0:
            raise ValueError("dim must be a positive integer")
        if (isinstance(replication, bool) or not isinstance(replication, int)
                or isinstance(write_quorum, bool) or not isinstance(write_quorum, int)
                or not 1 <= write_quorum <= replication <= len(names)):
            raise ValueError("require 1 <= write_quorum <= replication <= node count")
        if isinstance(vnodes, bool) or not isinstance(vnodes, int) or vnodes <= 0:
            raise ValueError("vnodes must be positive")
        if capacity is not None and (isinstance(capacity, bool) or not isinstance(capacity, int) or capacity < 0):
            raise ValueError("capacity must be a non-negative integer or None")
        self.dim, self.replication, self.write_quorum = dim, replication, write_quorum
        self.vnodes, self.capacity = vnodes, capacity
        self._nodes = {n: {} for n in names}
        self._up = set(names)
        self._versions = {}
        self._ever = set()
        self._clock = 0
        self._rebuild_ring()

    def _rebuild_ring(self):
        self._points, self._owners = [], {}
        for name in self._nodes:
            for i in range(self.vnodes):
                point = _hash(f"{name}#{i}")
                # The node/vnode suffix makes a collision deterministic and lossless.
                while point in self._owners:
                    point = (point + 1) % (1 << 64)
                self._owners[point] = name
                bisect.insort(self._points, point)

    def _valid_id(self, doc_id):
        if not isinstance(doc_id, str) or not doc_id:
            raise ValueError("doc_id must be a non-empty string")

    def _vector(self, vector):
        try:
            arr = np.asarray(vector, dtype=np.float64)
        except (TypeError, ValueError) as exc:
            raise ValueError("invalid vector") from exc
        if arr.shape != (self.dim,) or not np.isfinite(arr).all():
            raise ValueError(f"vector must contain exactly {self.dim} finite numbers")
        norm = float(np.linalg.norm(arr))
        if norm == 0 or not math.isfinite(norm):
            raise ValueError("vector must not be zero")
        return (arr / norm).astype(np.float32)

    def placement(self, doc_id: str) -> list[str]:
        self._valid_id(doc_id)
        start = bisect.bisect_left(self._points, _hash(doc_id))
        chosen, i = [], start
        while len(chosen) < self.replication:
            name = self._owners[self._points[i % len(self._points)]]
            if name not in chosen:
                chosen.append(name)
            i += 1
        return chosen

    def _latest(self, doc_id, nodes=None):
        nodes = self._nodes if nodes is None else nodes
        copies = [(self._nodes[n][doc_id][0], self._nodes[n][doc_id])
                  for n in nodes if doc_id in self._nodes[n]]
        return max(copies, key=lambda item: item[0])[1] if copies else None

    def _write_batch_prepared(self, prepared):
        placements = {d: self.placement(d) for d, _, _ in prepared}
        targets = {n for p in placements.values() for n in p if n in self._up}
        for d, _, _ in prepared:
            if sum(n in self._up for n in placements[d]) < self.write_quorum:
                raise Unavailable(f"not enough live replicas for {d}")
        # Capacity is checked against the complete prospective state before any mutation.
        additions = {n: set() for n in targets}
        for d, _, _ in prepared:
            for n in placements[d]:
                if n in self._up and d not in self._nodes[n]:
                    additions[n].add(d)
        if self.capacity is not None:
            for n in targets:
                if len(self._nodes[n]) + len(additions[n]) > self.capacity:
                    raise TransactionAborted(f"node {n} voted NO: capacity exceeded")
        # Phase 2: all participants apply only after every participant voted YES.
        result = {}
        for d, vector, text in prepared:
            self._clock += 1
            version = self._clock
            self._versions[d] = version
            self._ever.add(d)
            written = [n for n in placements[d] if n in self._up]
            for n in written:
                self._nodes[n][d] = (version, vector.copy(), text)
            result[d] = written
        return result

    def upsert(self, doc_id: str, vector, text: str = "") -> list[str]:
        return self.upsert_many([(doc_id, vector, text)])[doc_id]

    def upsert_many(self, items) -> dict[str, list[str]]:
        try:
            items = list(items)
        except TypeError as exc:
            raise ValueError("items must be iterable") from exc
        prepared, seen = [], set()
        for item in items:
            try:
                doc_id, vector, text = item
            except (TypeError, ValueError) as exc:
                raise ValueError("each item must be (doc_id, vector, text)") from exc
            self._valid_id(doc_id)
            if doc_id in seen:
                raise ValueError("duplicate document id in batch")
            seen.add(doc_id)
            if not isinstance(text, str):
                raise ValueError("text must be a string")
            prepared.append((doc_id, self._vector(vector), text))
        if not prepared:
            return {}
        return self._write_batch_prepared(prepared)

    def fail(self, name: str) -> None:
        if name not in self._nodes:
            raise KeyError(name)
        self._up.discard(name)

    def recover(self, name: str) -> int:
        if name not in self._nodes:
            raise KeyError(name)
        self._up.add(name)
        repaired = 0
        # Include every id for which this node is a replica; a recovered old copy
        # can be repaired later when the newest replica becomes reachable.
        for doc_id in sorted(self._ever):
            placement = self.placement(doc_id)
            if name not in placement:
                continue
            newest = self._latest(doc_id, [n for n in placement if n in self._up])
            if newest is None:
                continue
            for node in placement:
                if node not in self._up:
                    continue
                current = self._nodes[node].get(doc_id)
                if current is None or current[0] < newest[0]:
                    self._nodes[node][doc_id] = (newest[0], newest[1].copy(), newest[2])
                    repaired += 1
        return repaired

    def add_node(self, name: str) -> int:
        if not isinstance(name, str) or not name or name in self._nodes:
            raise ValueError("node name must be new and non-empty")
        self._nodes[name] = {}
        self._up.add(name)
        self._rebuild_ring()
        return self._rebalance()

    def remove_node(self, name: str) -> int:
        if name not in self._nodes:
            raise KeyError(name)
        if len(self._nodes) - 1 < self.replication:
            raise ValueError("cannot remove node below replication count")
        # Snapshot newest versions before removing the source node.
        docs = set(self._nodes[name])
        for n in self._nodes:
            docs.update(self._nodes[n])
        latest = {d: self._latest(d) for d in docs}
        del self._nodes[name]
        self._up.discard(name)
        self._rebuild_ring()
        return self._rebalance(latest)

    def _rebalance(self, latest=None):
        if latest is None:
            docs = set().union(*(set(s) for s in self._nodes.values()))
            latest = {d: self._latest(d) for d in docs}
        desired = {n: {} for n in self._nodes}
        written = 0
        for doc_id, record in latest.items():
            if record is None:
                continue
            for n in self.placement(doc_id):
                desired[n][doc_id] = (record[0], record[1].copy(), record[2])
                current = self._nodes[n].get(doc_id)
                if current is None or current[0] != record[0]:
                    written += 1
        self._nodes = desired
        return written

    def live_nodes(self) -> list[str]:
        return sorted(self._up)

    def get(self, doc_id: str):
        self._valid_id(doc_id)
        if doc_id not in self._ever:
            return None
        latest = self._latest(doc_id, self._up)
        if latest is None:
            raise Unavailable(f"no live copy for {doc_id}")
        return latest[2]

    def search(self, query, k: int) -> dict:
        q = self._vector(query)
        if isinstance(k, bool) or not isinstance(k, int) or k <= 0:
            raise ValueError("k must be a positive integer")
        asked = self.live_nodes()
        newest = {}
        distances = 0
        live_seen = set()
        # Scatter: every live node examines its local vectors. Keep the newest
        # observed version per id so stale replicas can never override a newer one.
        for node in asked:
            for doc_id, record in self._nodes[node].items():
                distances += 1
                live_seen.add(doc_id)
                if doc_id not in newest or record[0] > newest[doc_id][0]:
                    newest[doc_id] = record
        # Gather: score one newest copy per logical document, then globally rank.
        ranked = [(doc_id, float(record[1] @ q)) for doc_id, record in newest.items()]
        ranked.sort(key=lambda item: (-item[1], item[0]))
        return {"results": ranked[:k], "complete": self._ever.issubset(live_seen),
                "nodes_asked": len(asked), "distances": distances}

    def copies(self) -> dict[str, list[str]]:
        return {n: sorted(store) for n, store in sorted(self._nodes.items())}
