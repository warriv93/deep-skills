from dataclasses import dataclass, field, replace
from typing import Any, Dict, Optional, Tuple

ABSENT = {"before": "added", "after": "removed"}


@dataclass(frozen=True)
class Node:
    id: str
    kind: str
    title: str = ""
    lane: str = ""
    status: str = "same"
    ext: bool = False
    excerpt: str = ""
    attrs: Dict[str, Any] = field(default_factory=dict, hash=False)

    def but(self, **changes):
        return replace(self, **changes)

    def title_on(self, side) -> str:
        return self.attrs.get("was_title", self.title) if side == "before" else self.title

    def on(self, side) -> Optional[Dict[str, Any]]:
        if self.status == ABSENT[side]:
            return None
        if side == "before" and self.status == "changed":
            return self.attrs.get("was", self.attrs)
        return self.attrs


@dataclass(frozen=True)
class Edge:
    src: str
    dst: str
    kind: str
    label: str = ""
    status: str = "same"

    def on(self, side) -> bool:
        return self.status != ABSENT[side]

    @property
    def key(self):
        return (self.src, self.dst, self.kind, self.label)

    def but(self, **changes):
        return replace(self, **changes)


@dataclass(frozen=True)
class TimeRule:
    source: str
    kind: str
    tz: str = "UTC"
    cron: str = ""
    windows: Tuple[Tuple[str, ...], ...] = ()


@dataclass(frozen=True)
class Hole:
    rule: str
    node_id: str
    text: str


@dataclass(frozen=True)
class Graph:
    nodes: Tuple[Node, ...] = ()
    edges: Tuple[Edge, ...] = ()
    rules: Tuple[TimeRule, ...] = ()

    def node(self, node_id) -> Optional[Node]:
        return self._index().get(node_id)

    def _index(self):
        return {n.id: n for n in self.nodes}

    def merge(self, other: "Graph") -> "Graph":
        nodes = self._index()
        for n in other.nodes:
            known = nodes.get(n.id)
            if known is None or (known.ext and not n.ext):
                nodes[n.id] = n
            elif not n.ext:
                nodes[n.id] = known.but(attrs={**n.attrs, **known.attrs})
        edges = {e.key: e for e in self.edges}
        for e in other.edges:
            edges.setdefault(e.key, e)
        rules = list(dict.fromkeys(self.rules + other.rules))
        return Graph(tuple(nodes.values()), tuple(edges.values()), tuple(rules))

    def out_edges(self, node_id, kind=None):
        return [e for e in self.edges if e.src == node_id and (kind is None or e.kind == kind)]

    def in_edges(self, node_id, kind=None):
        return [e for e in self.edges if e.dst == node_id and (kind is None or e.kind == kind)]
