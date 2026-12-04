import posixpath
from pathlib import Path

from ..model import Edge, Graph, Node
from ..yaml_docs import files, repo_docs


def read(repo, vars):
    repo = Path(repo)
    nodes, edges = [], []
    for path, doc in repo_docs(repo):
        if not str(doc.get("apiVersion", "")).startswith("skaffold/") or doc.get("kind") != "Config":
            continue
        rel = path.relative_to(repo).as_posix()
        folder = path.parent
        shared = _globs(doc.get("manifests"))
        for profile in doc.get("profiles") or []:
            name = str(profile.get("name", ""))
            pid = "skaffold:%s#%s" % (rel, name)
            globs = shared + _globs(profile.get("manifests"))
            nodes.append(Node(pid, "profile", title=name, lane="deploy", excerpt=rel, attrs={
                "dir": folder.relative_to(repo).as_posix(),
                "app": folder.parent.relative_to(repo).as_posix() if folder != repo else ".",
                "profile": name,
                "manifests": globs,
            }))
            for glob in globs:
                matched = _match(repo, folder, glob)
                edges.extend(Edge(pid, "file:%s" % m, "renders") for m in matched)
                if not matched:
                    edges.append(Edge(pid, "manifests:%s" % glob, "renders"))
    return Graph(tuple(nodes), tuple(edges))


def _globs(manifests):
    manifests = manifests or {}
    found = list(manifests.get("rawYaml") or [])
    found += ["kustomize:%s" % p for p in (manifests.get("kustomize") or {}).get("paths") or []]
    found += ["helm:%s" % r.get("name") for r in (manifests.get("helm") or {}).get("releases") or []]
    return found


def _match(repo, folder, glob):
    local = folder.relative_to(repo).as_posix()
    for pattern in (posixpath.normpath(posixpath.join(local, glob)), glob):
        found = files(repo, [pattern])
        if found:
            return [p.relative_to(repo).as_posix() for p in found]
    return []
