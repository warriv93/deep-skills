import re
from pathlib import Path

from ..model import Edge, Graph, Node
from ..yaml_docs import files

FROM = re.compile(r"^FROM\s+(?:--\S+\s+)*(\S+)(?:\s+AS\s+(\S+))?", re.I)
ARG = re.compile(r"^ARG\s+([A-Za-z_][A-Za-z0-9_]*)(?:=(.*))?", re.I)
COPY_FROM = re.compile(r"^COPY\s+.*--from=(\S+)", re.I)


def read(repo, vars):
    repo = Path(repo)
    nodes, edges = [], []
    for path in files(repo, ["**/Dockerfile", "**/Dockerfile.*", "**/*.Dockerfile"]):
        _dockerfile(path.relative_to(repo).as_posix(), path.read_text(), nodes, edges)
    return Graph(tuple(nodes), tuple(edges))


def _dockerfile(rel, text, nodes, edges):
    image = "docker:%s" % rel
    stages, global_args = [], {}
    for line in _instructions(text):
        start = FROM.match(line)
        if start:
            stages.append({"name": start.group(2) or str(len(stages)), "from": start.group(1), "args": {}, "copies": []})
            continue
        arg = ARG.match(line)
        if arg:
            (stages[-1]["args"] if stages else global_args)[arg.group(1)] = (arg.group(2) or "").strip()
            continue
        copy = COPY_FROM.match(line)
        if copy and stages:
            stages[-1]["copies"].append(copy.group(1))
    nodes.append(Node(image, "image", title=rel, lane="build", excerpt=rel,
                      attrs={"args": global_args, "stages": [s["name"] for s in stages]}))
    names = {s["name"] for s in stages}
    for stage in stages:
        sid = "%s#%s" % (image, stage["name"])
        nodes.append(Node(sid, "docker-stage", title=stage["name"], lane="build", excerpt=rel,
                          attrs={"from": stage["from"], "args": stage["args"]}))
        if stage["from"] in names:
            edges.append(Edge("%s#%s" % (image, stage["from"]), sid, "from"))
        for source in stage["copies"]:
            if source in names:
                edges.append(Edge("%s#%s" % (image, source), sid, "copies"))
    if stages:
        edges.append(Edge(image, "%s#%s" % (image, stages[-1]["name"]), "target"))


def _instructions(text):
    joined = re.sub(r"\\\s*\n", " ", text)
    return [line.strip() for line in joined.splitlines() if line.strip() and not line.strip().startswith("#")]
