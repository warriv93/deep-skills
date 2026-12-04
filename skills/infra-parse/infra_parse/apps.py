from pathlib import PurePosixPath

GUARD_EDGES = {"automates", "guards"}


def find(graph) -> list:
    pipelines = [n for n in graph.nodes if n.kind == "pipeline"]
    owned = {}
    for pipeline in pipelines:
        owned.setdefault(_pipeline_app(graph, pipeline), []).append(pipeline)
    for app in ids(graph):
        owned.setdefault(app, [])
    return [{"id": app, "title": PurePosixPath(app).name or app, "nodes": _members(graph, app, owned[app])}
            for app in sorted(owned)]


def ids(graph) -> list:
    found = {n.attrs["app"] for n in graph.nodes if n.kind == "profile"}
    found.update(_pipeline_app(graph, n) for n in graph.nodes if n.kind == "pipeline")
    return sorted(found)


def owner(apps, path):
    inside = [app for app in apps if app == "." or path == app or path.startswith(app + "/")]
    return max(inside, key=lambda app: (app != ".", len(app)), default=None)


def _pipeline_app(graph, pipeline):
    folder = pipeline.attrs.get("dir") or "."
    return next((n.attrs["app"] for n in graph.nodes if n.kind == "profile" and n.attrs["dir"] == folder), folder)


def _members(graph, app, pipelines):
    pipeline_ids = {p.id for p in pipelines}
    stages = [n for n in graph.nodes if n.kind == "stage" and n.attrs["pipeline"] in pipeline_ids]
    targets = {e.dst for s in stages for e in graph.out_edges(s.id, "deploys")}
    profiles = {e.dst for s in stages for e in graph.out_edges(s.id, "renders")}
    profiles.update(n.id for n in graph.nodes if n.kind == "profile" and n.attrs["app"] == app)
    hosts = targets | {e.dst for t in targets for e in graph.out_edges(t, "runs-on")}
    hosted = {e.dst for e in graph.edges if e.kind == "hosts" and e.src in hosts}
    rendered = {d.dst for p in profiles for r in graph.out_edges(p, "renders") for d in graph.out_edges(r.dst, "declares")}
    guards = {e.src for e in graph.edges if e.kind in GUARD_EDGES and _guards(graph, e.src, pipeline_ids, targets)}
    members = pipeline_ids | {s.id for s in stages} | targets | (rendered & hosted) | guards
    members |= _releasers(graph, pipeline_ids)
    known = graph._index()
    return sorted(i for i in members if i in known)


def _guards(graph, guard, pipeline_ids, targets):
    guarded = {e.dst for e in graph.out_edges(guard) if e.kind in GUARD_EDGES}
    pipelines = {i for i in guarded if i.startswith("pipeline:")}
    return bool(pipelines & pipeline_ids) if pipelines else bool(guarded & targets)


def _releasers(graph, pipeline_ids):
    known = graph._index()
    found, queue = set(), [e.src for e in graph.edges if e.kind == "releases" and e.dst in pipeline_ids]
    while queue:
        node_id = queue.pop()
        node = known.get(node_id)
        if node is None or node_id in found:
            continue
        found.add(node_id)
        queue.extend(e.src for e in graph.in_edges(node_id, "uses"))
        if node.kind == "job":
            workflow = node.attrs["workflow"]
            found.add(workflow)
            found.update(n.id for n in graph.nodes if n.kind in ("trigger", "job") and n.attrs.get("workflow") == workflow)
    return found
