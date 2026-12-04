import difflib
import json
import re
from dataclasses import dataclass, field

from ..model import Edge
from .schedule import display_zone, to_sheet

LANES = (("trigger", "Triggers"), ("ci", "GitHub Actions"), ("build", "Artifacts"), ("deploy", "Cloud Deploy"),
         ("guard", "Guards"), ("target", "Environments"))
OBJECT_EDGES = {"selects", "env-from", "service-account", "binds"}
OUTSIDE_EDGES = {"calls", "uses", "releases", "builds"}
UNSHOWN = {"was", "was_title", "step_changes", "steps", "path", "doc", "profiles"}
SIDE = {"same": "both", "changed": "both", "added": "after", "removed": "before"}
KIND_LANE = {"target": "target", "cluster": "target", "pipeline": "deploy", "stage": "deploy",
             "image": "build", "docker-stage": "build"}
STEP_STATE = {"same": "same", "changed": "mod", "added": "add", "removed": "del"}


@dataclass
class Sketch:
    id: str
    ids: list
    edges: list
    lanes: tuple = LANES
    place: dict = field(default_factory=dict)


def to_card(diffed, holes, path_edges, apps=None, texts=None) -> dict:
    nodes = {n.id: n for n in diffed.nodes}
    flow = _flow(path_edges, nodes)
    sketches = [flow] + [_workflow(diffed, nodes, w) for w in _changed_workflows(diffed, nodes)]
    sketches.append(_topology(diffed, nodes))
    views = [_view(s, nodes, texts or _no_texts) for s in sketches]
    card = {
        "views": views,
        "path": {"b": _path(views[0], nodes, "before"), "a": _path(views[0], nodes, "after")},
        "schedule": _schedule(diffed, compared=apps is None),
        "holes": [h.__dict__ for h in holes],
    }
    if apps is not None:
        card["apps"] = apps
    return card


def _no_texts(path):
    return None, None


def _view(sketch, nodes, texts):
    shown = [_node(nodes[i], sketch.place.get(i), texts) for i in sketch.ids]
    used = {n["lane"] for n in shown}
    known = {i for i in sketch.ids}
    return {
        "id": sketch.id,
        "lanes": [{"id": i, "t": t} for i, t in sketch.lanes if i in used],
        "nodes": shown,
        "edges": [_edge(e) for e in sketch.edges if e.src in known and e.dst in known],
    }


def _node(node, placed, texts):
    lane, group = placed or (node.lane or KIND_LANE.get(node.kind, "ci"), None)
    out = {"id": node.id, "kind": node.kind, "t": node.title, "lane": lane,
           "in": SIDE[node.status], "mod": node.status == "changed", "ext": node.ext}
    if group:
        out["group"] = group
    if node.title_on("before") != node.title:
        out["tb"] = node.title_on("before")
    for key, value in (("steps", _steps(node)), ("changes", _changes(node)), ("excerpt", _excerpt(node, texts))):
        if value:
            out[key] = value
    return out


def _edge(edge):
    return {"from": edge.src, "to": edge.dst, "kind": edge.kind, "label": edge.label, "in": SIDE[edge.status]}


def _schedule(diffed, compared):
    sides = ("before", "after") if compared else ("after",)
    rules = {side: _rules_on(diffed, side) for side in sides}
    every = [r for side in sides for r in rules[side]]
    zone = display_zone(every) if every else "UTC"
    out = {"zone": zone, "rules": [_rule(r) for r in diffed.rules]}
    out.update({side: to_sheet(rules[side], zone) for side in sides})
    return out


def _rules_on(diffed, side):
    found = [r for n in diffed.nodes for r in ((n.on(side) or {}).get("schedule") or ())]
    return list(dict.fromkeys(found))


def _rule(rule):
    return {"source": rule.source, "kind": rule.kind, "tz": rule.tz, "cron": rule.cron,
            "windows": [list(w) for w in rule.windows]}


def _steps(node):
    rows = []
    for change in node.attrs.get("step_changes") or []:
        step = change["after"] or change["before"] or {}
        label = step.get("name") or step.get("uses") or (str(step.get("run") or "").splitlines() or [""])[0]
        rows.append({"t": str(label), "st": STEP_STATE[change["status"]]})
    return rows


def _changes(node):
    if node.status != "changed":
        return []
    was = node.on("before")
    keys = sorted(k for k in set(was) | set(node.attrs) if k not in UNSHOWN and was.get(k) != node.attrs.get(k))
    return [{"k": k, "b": _short(was.get(k)), "a": _short(node.attrs.get(k))} for k in keys]


def _short(value):
    if value is None:
        return None
    text = value if isinstance(value, str) else json.dumps(value, sort_keys=True, default=str)
    return text if len(text) <= 160 else text[:159] + "…"


def _flow(path_edges, nodes):
    edges = _where_it_changed(path_edges, nodes)
    ids = list(dict.fromkeys(i for e in edges for i in (e.src, e.dst)))
    return Sketch("flow", ids, edges)


def _where_it_changed(edges, nodes):
    hubs = {i for i, n in nodes.items() if n.kind == "target"}
    parent = {}

    def find(i):
        parent.setdefault(i, i)
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def anchor(e):
        return e.dst if e.src in hubs else e.src

    for e in edges:
        if e.src not in hubs and e.dst not in hubs:
            parent[find(e.src)] = find(e.dst)
    touched = [e for e in edges if e.status != "same" or any(nodes[i].status != "same" for i in (e.src, e.dst))]
    if not touched:
        return edges
    live = {find(anchor(e)) for e in touched}
    return [e for e in edges if find(anchor(e)) in live]


def _changed_workflows(diffed, nodes):
    changed = {n.id for n in diffed.nodes if n.kind == "workflow" and n.status != "same"}
    changed.update(n.attrs["workflow"] for n in diffed.nodes
                   if n.kind in ("trigger", "job") and n.status != "same")
    return sorted(changed)


def _workflow(diffed, nodes, workflow_id):
    inside = [workflow_id] + [n.id for n in diffed.nodes
                              if n.kind in ("trigger", "job") and n.attrs["workflow"] == workflow_id]
    outside = [e.dst for e in diffed.edges if e.src in inside and e.kind in OUTSIDE_EDGES]
    ids = list(dict.fromkeys(inside + outside))
    return Sketch(workflow_id, ids, [e for e in diffed.edges if e.src in ids and e.dst in ids])


def _topology(diffed, nodes):
    units = _units(diffed, nodes)
    live = [u for u in units if u["changed"]] or units
    ids, edges, place, lanes = [], [], {}, [("deploy", "Cloud Deploy")]
    for unit in live:
        for stage in unit["stages"]:
            ids.append(stage)
            place[stage] = ("deploy", None)
        edges.extend(unit["edges"])
        for target, (host, objects) in unit["targets"].items():
            if host not in dict(lanes):
                lanes.append((host, _host_title(nodes[host])))
            for i in [target] + objects:
                if i not in place:
                    ids.append(i)
                    place[i] = (host, target)
    return Sketch("topology", ids, edges, tuple(lanes), place)


def _host_title(node):
    return "%s %s" % ("Target" if node.kind == "target" else node.kind, node.title)


def _units(diffed, nodes):
    by_pipeline = {}
    for n in diffed.nodes:
        if n.kind == "stage":
            by_pipeline.setdefault(n.id.split("/")[0], []).append(n)
    return [_unit(diffed, nodes, stages) for _, stages in sorted(by_pipeline.items())]


def _unit(diffed, nodes, stages):
    ids = [s.id for s in stages]
    edges = [e for e in diffed.edges if e.kind in ("next", "deploys") and e.src in ids]
    targets = {}
    for stage in stages:
        target = "target:%s" % stage.attrs["targetId"]
        host = next((e.dst for e in diffed.out_edges(target, "runs-on")), target)
        targets.setdefault(target, (host, []))[1].extend(_objects(diffed, stage))
    objects = {o for _, (_, objs) in targets.items() for o in objs}
    edges += [e for e in diffed.edges if e.kind in OBJECT_EDGES and e.src in objects and e.dst in objects]
    for target, (host, objs) in targets.items():
        objs[:] = list(dict.fromkeys(objs))
        targeted = {e.dst for e in edges if e.dst in objs and e.kind in OBJECT_EDGES}
        edges += [Edge(target, o, "hosts", status=_status_of(nodes[o])) for o in objs if o not in targeted]
    touched = [nodes[i] for i in ids + list(targets) + list(objects) if i in nodes]
    changed = any(n.status != "same" for n in touched) or any(e.status != "same" for e in edges) or any(
        e.status != "same" for o in objects for e in diffed.in_edges(o, "hosts"))
    return {"stages": ids, "edges": edges, "targets": targets, "changed": changed}


def _status_of(node):
    return node.status if node.status in ("added", "removed") else "same"


def _objects(diffed, stage):
    found = []
    for rendering in diffed.out_edges(stage.id, "renders"):
        profile = rendering.dst
        for rendered in diffed.out_edges(profile, "renders"):
            for declared in diffed.out_edges(rendered.dst, "declares"):
                if declared.label in ("", _profile_name(diffed, profile)):
                    found.append(declared.dst)
    return found


def _profile_name(diffed, profile_id):
    return diffed.node(profile_id).attrs["profile"]


def _path(view, nodes, side):
    other = "after" if side == "before" else "before"
    ids = [n["id"] for n in view["nodes"] if n["in"] != other]
    edges = [(e["from"], e["to"]) for e in view["edges"] if e["in"] != other and e["from"] in ids and e["to"] in ids]
    rank = dict.fromkeys(ids, 0)
    for _ in ids:
        for src, dst in edges:
            if rank[dst] <= rank[src] < len(ids):
                rank[dst] = rank[src] + 1
    ordered = sorted(ids, key=lambda i: (rank[i], ids.index(i)))
    return [[nodes[i].title_on(side), nodes[i].status] for i in ordered]


def _excerpt(node, texts):
    path = node.excerpt
    if node.status == "same" or node.ext or not path:
        return ""
    old, new = texts(path)
    key = node.id.rsplit("/", 1)[-1]
    if node.status == "removed":
        return _cite(path, _own_block(node, key, old) or _whole(old), old=True)
    return _cite(path, _own_block(node, key, new) or _changed_span(old, new))


def _cite(path, span, old=False):
    if not span:
        return ""
    return "%s %d-%d%s" % (path, span[0], span[1], " L" if old or span[2] else "")


def _whole(text):
    lines = (text or "").splitlines()
    return (1, len(lines), False) if lines else None


def _own_block(node, key, text):
    if not text or node.kind not in ("job", "trigger"):
        return None
    lines = text.splitlines()
    scope = "jobs" if node.kind == "job" else "on"
    start = _block(lines, scope, 0, len(lines))
    if start is None:
        return None
    inner = _block(lines, key, start[0], start[1] + 1)
    found = inner or (start if node.kind == "trigger" else None)
    return (found[0] + 1, found[1] + 1, False) if found else None


def _block(lines, key, lo, hi):
    opener = re.compile(r"^(\s*)[\"']?%s[\"']?\s*:" % re.escape(key))
    for i in range(lo, hi):
        m = opener.match(lines[i]) if i < len(lines) else None
        if m and (key in ("jobs", "on") or i > lo):
            indent = len(m.group(1))
            end = i
            for j in range(i + 1, min(hi, len(lines))):
                if lines[j].strip() and len(lines[j]) - len(lines[j].lstrip()) <= indent:
                    break
                end = j
            return i, end
    return None


def _changed_span(old, new):
    old_lines, new_lines = (old or "").splitlines(), (new or "").splitlines()
    ops = [o for o in difflib.SequenceMatcher(None, old_lines, new_lines, autojunk=False).get_opcodes()
           if o[0] != "equal"]
    added = [o for o in ops if o[4] > o[3]]
    if added:
        return min(o[3] for o in added) + 1, max(o[4] for o in added), False
    removed = [o for o in ops if o[2] > o[1]]
    if removed:
        return min(o[1] for o in removed) + 1, max(o[2] for o in removed), True
    return None
