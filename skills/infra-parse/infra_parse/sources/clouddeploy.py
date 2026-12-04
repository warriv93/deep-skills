from pathlib import Path

from ..model import Edge, Graph, Node
from ..yaml_docs import repo_docs

API = "deploy.cloud.google.com/"


def read(repo, vars):
    repo = Path(repo)
    nodes, edges, onward = [], [], []
    for path, doc in repo_docs(repo):
        if not str(doc.get("apiVersion", "")).startswith(API):
            continue
        reader = READERS.get(doc.get("kind"))
        if reader:
            reader(doc, path.relative_to(repo).as_posix(), nodes, edges, onward)
    edges.extend(_next_promotions(nodes, onward))
    return Graph(tuple(nodes), tuple(edges))


def _name(doc):
    return str((doc.get("metadata") or {}).get("name", ""))


def _pipeline(doc, rel, nodes, edges, onward):
    pid = "pipeline:%s" % _name(doc)
    folder = str(Path(rel).parent.as_posix())
    nodes.append(Node(pid, "pipeline", title=_name(doc), lane="deploy", excerpt=rel, attrs={"dir": folder}))
    stages = ((doc.get("serialPipeline") or {}).get("stages")) or []
    previous = pid
    for n, stage in enumerate(stages, 1):
        sid = "%s/stage%d" % (pid, n)
        target = str(stage.get("targetId", ""))
        nodes.append(Node(sid, "stage", title="%d. %s" % (n, target), lane="deploy", excerpt=rel, attrs={
            "pipeline": pid,
            "dir": folder,
            "targetId": target,
            "profiles": list(stage.get("profiles") or []),
            "strategy": stage.get("strategy"),
            "deployParameters": stage.get("deployParameters"),
        }))
        edges.append(Edge(previous, sid, "starts" if previous == pid else "next"))
        edges.append(Edge(sid, "target:%s" % target, "deploys"))
        previous = sid


def _target(doc, rel, nodes, edges, onward):
    tid = "target:%s" % _name(doc)
    where = _cluster(doc)
    nodes.append(Node(tid, "target", title=_name(doc), lane="target", excerpt=rel, attrs={
        "cluster": where,
        "requireApproval": doc.get("requireApproval", False),
        "multiTarget": doc.get("multiTarget"),
    }))
    if where:
        edges.append(Edge(tid, "cluster:%s" % where, "runs-on"))
    for child in ((doc.get("multiTarget") or {}).get("targetIds")) or []:
        edges.append(Edge(tid, "target:%s" % child, "includes"))


def _cluster(doc):
    for key, field in (("gke", "cluster"), ("anthosCluster", "membership"), ("run", "location")):
        value = (doc.get(key) or {}).get(field)
        if value:
            return str(value).rstrip("/").rsplit("/", 1)[-1]
    return ""


def _automation(doc, rel, nodes, edges, onward):
    aid = "automation:%s" % _name(doc)
    selected = [str(t.get("id")) for t in ((doc.get("selector") or {}).get("targets")) or [] if t.get("id")]
    rules = doc.get("rules") or []
    nodes.append(Node(aid, "automation", title=_name(doc).rsplit("/", 1)[-1], lane="guard", excerpt=rel, attrs={
        "suspended": doc.get("suspended", False),
        "selector": selected,
        "rules": rules,
    }))
    pipeline = _name(doc).split("/", 1)[0]
    if "/" in _name(doc):
        edges.append(Edge(aid, "pipeline:%s" % pipeline, "automates"))
    for target in selected:
        if target != "*":
            edges.append(Edge(aid, "target:%s" % target, "watches"))
    if doc.get("suspended") is True:
        return
    for rule in rules:
        for spec in (rule or {}).values():
            destination = str((spec or {}).get("destinationTargetId") or "")
            if destination == "@next":
                onward.extend((aid, "pipeline:%s" % pipeline, t) for t in selected if t != "*")
            elif destination and not destination.startswith("@"):
                edges.append(Edge(aid, "target:%s" % destination, "promotes"))


def _policy(doc, rel, nodes, edges, onward):
    pid = "policy:%s" % _name(doc)
    nodes.append(Node(pid, "policy", title=_name(doc), lane="guard", excerpt=rel, attrs={
        "selectors": doc.get("selectors") or [],
        "rules": doc.get("rules") or [],
        "suspended": doc.get("suspended", False),
    }))
    for selector in doc.get("selectors") or []:
        pipeline = ((selector or {}).get("deliveryPipeline") or {}).get("id")
        target = ((selector or {}).get("target") or {}).get("id")
        if pipeline and pipeline != "*":
            edges.append(Edge(pid, "pipeline:%s" % pipeline, "guards"))
        if target and target != "*":
            edges.append(Edge(pid, "target:%s" % target, "guards"))


def _next_promotions(nodes, onward):
    order = {}
    for node in nodes:
        if node.kind == "stage":
            order.setdefault(node.attrs["pipeline"], []).append(node.attrs["targetId"])
    found = []
    for aid, pipeline, source in onward:
        targets = order.get(pipeline, [])
        if source in targets[:-1]:
            found.append(Edge(aid, "target:%s" % targets[targets.index(source) + 1], "promotes"))
    return found


READERS = {
    "DeliveryPipeline": _pipeline,
    "Target": _target,
    "Automation": _automation,
    "DeployPolicy": _policy,
}
