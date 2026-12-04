import re
from pathlib import Path

from ..model import Edge, Graph, Node
from ..yaml_docs import files, read_docs

EXPRESSION = re.compile(r"\$\{\{\s*(env|matrix)\.([A-Za-z0-9_-]+)\s*\}\}")
DOCKER_FILE = re.compile(r"docker\s+build\b.*?(?:--file[= ]|-f\s+)[\"']?\.?/?([^\s\"']+)", re.S)


def read(repo, vars):
    repo = Path(repo)
    nodes, edges = [], []
    for path in files(repo, [".github/workflows/*.yml", ".github/workflows/*.yaml"]):
        for doc in read_docs(path)[:1]:
            _workflow(repo, path, doc, nodes, edges)
    for path in files(repo, [".github/**/action.yml", ".github/**/action.yaml", "action.yml", "action.yaml"]):
        for doc in read_docs(path)[:1]:
            _action(repo, path, doc, nodes, edges)
    return Graph(tuple(nodes), tuple(edges))


def workflow_id(path):
    return "workflow:%s" % Path(path).name


def triggers(doc):
    on = doc.get("on", {})
    if isinstance(on, str):
        return {on: {}}
    if isinstance(on, list):
        return {event: {} for event in on}
    return {event: (spec if isinstance(spec, dict) else {}) for event, spec in (on or {}).items()}


def _workflow(repo, path, doc, nodes, edges):
    wid = workflow_id(path)
    rel = path.relative_to(repo).as_posix()
    nodes.append(Node(
        wid, "workflow", title=str(doc.get("name") or path.name), lane="ci", excerpt=rel,
        attrs={
            "path": rel,
            "permissions": doc.get("permissions"),
            "concurrency": doc.get("concurrency"),
            "env": doc.get("env") or {},
        },
    ))
    for event, spec in triggers(doc).items():
        tid = "trigger:%s/%s" % (path.name, event)
        filt = {} if event == "schedule" else spec
        nodes.append(Node(tid, "trigger", title=_trigger_title(event, filt), lane="trigger", excerpt=rel,
                          attrs={"event": event, "filter": filt, "workflow": wid}))
        edges.append(Edge(tid, wid, "triggers"))
    jobs = doc.get("jobs") or {}
    for name, job in jobs.items():
        job = job or {}
        jid = "%s/%s" % (wid, name)
        needs = job.get("needs") or []
        needs = [needs] if isinstance(needs, str) else list(needs)
        nodes.append(Node(jid, "job", title=str(job.get("name") or name), lane="ci", excerpt=rel, attrs={
            "workflow": wid,
            "needs": needs,
            "if": job.get("if"),
            "strategy": job.get("strategy"),
            "permissions": job.get("permissions"),
            "uses": job.get("uses"),
            "with": job.get("with"),
            "runs-on": job.get("runs-on"),
            "environment": job.get("environment"),
            "steps": list(job.get("steps") or []),
        }))
        if not needs:
            edges.append(Edge(wid, jid, "runs"))
        for need in needs:
            edges.append(Edge("%s/%s" % (wid, need), jid, "needs"))
        if job.get("uses"):
            edges.append(Edge(jid, _reusable_id(job["uses"]), "calls"))
        env = {**(doc.get("env") or {}), **(job.get("env") or {})}
        edges.extend(_step_edges(jid, job.get("steps") or [], env))


def _action(repo, path, doc, nodes, edges):
    folder = path.parent.relative_to(repo).as_posix()
    aid = "action:%s" % folder
    steps = list((doc.get("runs") or {}).get("steps") or [])
    nodes.append(Node(aid, "action", title=str(doc.get("name") or folder), lane="ci",
                      excerpt=path.relative_to(repo).as_posix(),
                      attrs={"using": (doc.get("runs") or {}).get("using"), "steps": steps}))
    edges.extend(_step_edges(aid, steps, {}))


def _step_edges(owner, steps, env):
    found = []
    for step in steps:
        if not isinstance(step, dict):
            continue
        scope = {**env, **(step.get("env") or {})}
        uses = str(step.get("uses") or "")
        if uses.startswith("./"):
            found.append(Edge(owner, "action:%s" % uses[2:].rstrip("/"), "uses"))
        pipeline = (step.get("with") or {}).get("delivery_pipeline")
        if pipeline:
            found.append(Edge(owner, "pipeline:%s" % _expand(str(pipeline), scope), "releases"))
        built = DOCKER_FILE.search(str(step.get("run") or "").replace("\\\n", " "))
        if built:
            found.append(Edge(owner, "docker:%s" % built.group(1), "builds"))
    return found


def _expand(text, env):
    return EXPRESSION.sub(lambda m: str(env.get(m.group(2), m.group(0))) if m.group(1) == "env" else m.group(0), text)


def _reusable_id(uses):
    if uses.startswith("./"):
        return workflow_id(uses.split("@")[0])
    return "workflow:%s" % uses


def _trigger_title(event, filt):
    branches = filt.get("branches") if isinstance(filt, dict) else None
    return "%s %s" % (event, ", ".join(map(str, branches))) if branches else event
