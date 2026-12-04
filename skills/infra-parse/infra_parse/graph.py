from collections import deque

from .model import Edge, Graph, Node
from .sources import clouddeploy, docker, gha, k8s, schedule, skaffold

SOURCES = (gha, clouddeploy, skaffold, k8s, docker, schedule)
FLOW_EDGES = {"triggers", "runs", "needs", "uses", "releases", "starts", "next", "deploys", "promotes", "guards"}
GUARD_KINDS = {"automation", "policy"}
UNCOMPARED = {"was", "was_title", "step_changes"}


def build(repo, vars) -> Graph:
    graph = Graph()
    for source in SOURCES:
        graph = graph.merge(source.read(repo, vars))
    return _mark_external(_place_objects(_attach_schedules(graph)))


def diff(base, head) -> Graph:
    if base is None:
        return head
    before, after = base._index(), head._index()
    nodes = []
    for node_id in list(after) + [i for i in before if i not in after]:
        nodes.append(_compare(before.get(node_id), after.get(node_id)))
    old = {e.key: e for e in base.edges}
    new = {e.key: e for e in head.edges}
    edges = [e.but(status="same" if key in old else "added") for key, e in new.items()]
    edges += [e.but(status="removed") for key, e in old.items() if key not in new]
    return Graph(tuple(nodes), tuple(edges), head.rules)


def path_to_prod(graph) -> list:
    finals = {e.dst for side in ("before", "after") for s in _last_stages(graph, side)
              for e in graph.out_edges(s.id, "deploys") if e.on(side)}
    seen, queue, kept = set(finals), deque(finals), set()
    while queue:
        node_id = queue.popleft()
        for edge in graph.in_edges(node_id):
            if edge.kind in FLOW_EDGES:
                kept.add(edge.key)
                if edge.src not in seen:
                    seen.add(edge.src)
                    queue.append(edge.src)
    guards = {n.id for n in graph.nodes if n.kind in GUARD_KINDS and n.id in seen}
    return [e for e in graph.edges if e.key in kept or e.src in guards]


def step_pairs(base_steps, head_steps):
    names_before = {s.get("name"): i for i, s in enumerate(base_steps) if s.get("name")}
    paired, used = {}, set()
    for j, step in enumerate(head_steps):
        i = names_before.get(step.get("name"))
        if i is not None and i not in used:
            paired[j] = i
            used.add(i)
    spare = iter(i for i in range(len(base_steps)) if i not in used)
    for j in range(len(head_steps)):
        if j not in paired:
            i = next(spare, None)
            if i is not None:
                paired[j] = i
                used.add(i)
    changes = []
    for j, step in enumerate(head_steps):
        if j in paired:
            was = base_steps[paired[j]]
            fields = tuple(sorted(k for k in set(was) | set(step) if was.get(k) != step.get(k)))
            changes.append({"status": "changed" if fields else "same", "fields": fields, "before": was, "after": step})
        else:
            changes.append({"status": "added", "fields": (), "before": None, "after": step})
    changes += [{"status": "removed", "fields": (), "before": s, "after": None}
                for i, s in enumerate(base_steps) if i not in used]
    return changes


def _compare(was, now):
    if was is None:
        return now.but(status="added")
    if now is None:
        return was.but(status="removed")
    attrs = dict(now.attrs)
    if "steps" in now.attrs or "steps" in was.attrs:
        attrs["step_changes"] = step_pairs(was.attrs.get("steps") or [], now.attrs.get("steps") or [])
    if was.title != now.title:
        attrs["was_title"] = was.title
    same = _comparable(was) == _comparable(now)
    if not same:
        attrs["was"] = was.attrs
    return now.but(status="same" if same else "changed", attrs=attrs)


def _comparable(node):
    return (node.kind, node.ext, {k: v for k, v in node.attrs.items() if k not in UNCOMPARED and k != "path"})


def _attach_schedules(graph):
    by_source = {}
    for rule in graph.rules:
        by_source.setdefault(rule.source, []).append(rule)
    nodes = tuple(n.but(attrs={**n.attrs, "schedule": tuple(by_source[n.id])}) if n.id in by_source else n
                  for n in graph.nodes)
    return Graph(nodes, graph.edges, graph.rules)


def _place_objects(graph):
    placed = []
    profiles = [n for n in graph.nodes if n.kind == "profile"]
    for stage in (n for n in graph.nodes if n.kind == "stage"):
        target = "target:%s" % stage.attrs["targetId"]
        hosts = [e.dst for e in graph.out_edges(target, "runs-on")] or [target]
        for profile in profiles:
            if profile.attrs["dir"] != stage.attrs["dir"] or profile.attrs["profile"] not in stage.attrs["profiles"]:
                continue
            placed.append(Edge(stage.id, profile.id, "renders"))
            for rendered in graph.out_edges(profile.id, "renders"):
                for declared in graph.out_edges(rendered.dst, "declares"):
                    if declared.label in ("", profile.attrs["profile"]):
                        placed.extend(Edge(host, declared.dst, "hosts") for host in hosts)
    return graph.merge(Graph(edges=tuple(placed)))


def _mark_external(graph):
    known = {n.id for n in graph.nodes}
    missing = [i for e in graph.edges for i in (e.src, e.dst) if i not in known]
    return graph.merge(Graph(nodes=tuple(_external(i) for i in dict.fromkeys(missing))))


def _external(node_id):
    prefix, rest = node_id.split(":", 1)
    kind = rest.split("/", 1)[0] if prefix == "k8s" else prefix
    return Node(node_id, kind, title=rest.rsplit("/", 1)[-1] or rest, ext=True)


def _last_stages(graph, side):
    stages = {}
    for node in graph.nodes:
        if node.kind == "stage" and node.on(side) is not None:
            known = stages.get(node.attrs["pipeline"])
            if known is None or _stage_number(node) > _stage_number(known):
                stages[node.attrs["pipeline"]] = node
    return stages.values()


def _stage_number(stage):
    return int(stage.id.rsplit("stage", 1)[1])
