from pathlib import Path

from ..model import Edge, Graph, Node, TimeRule
from ..vars import Vars
from ..yaml_docs import files, parse

FOREIGN_APIS = ("deploy.cloud.google.com/", "skaffold/")
POD_PATHS = {
    "Pod": ("spec",),
    "CronJob": ("spec", "jobTemplate", "spec", "template", "spec"),
}
WORKLOAD_POD = ("spec", "template", "spec")


def read(repo, vars):
    repo = Path(repo)
    nodes, edges, declaring, rules = {}, [], {}, []
    for path in files(repo, ["**/*.yaml", "**/*.yml"]):
        rel = path.relative_to(repo).as_posix()
        text = _text(path)
        if rel.startswith(".github/") or "apiVersion" not in text:
            continue
        declared = len(edges)
        for profile, rendered in _renderings(rel, text, vars):
            for doc in parse(rendered):
                if _is_object(doc):
                    _object(doc, rel, profile, nodes, edges)
                    rules.extend(_cron_rules(doc))
        if len(edges) > declared:
            declaring[rel] = Node("file:%s" % rel, "file", title=rel, excerpt=rel, attrs={"path": rel})
    _selector_edges(nodes.values(), edges)
    return Graph(tuple(nodes.values()) + tuple(declaring.values()), tuple(edges), tuple(dict.fromkeys(rules)))


def _text(path):
    try:
        return path.read_text()
    except (OSError, UnicodeDecodeError):
        return ""


def object_id(kind, namespace, name):
    return "k8s:%s/%s/%s" % (kind, namespace or "default", name)


def _renderings(rel, text, vars):
    if not Vars.unresolved(text):
        return [("", text)]
    apps = [app for app in vars.apps() if not app or rel.startswith(app + "/")]
    profiles = vars.profiles(apps[0]) if apps else []
    if not profiles:
        return [("", text)]
    return [(profile, vars.resolve(text, apps[0], profile)) for profile in profiles]


def _is_object(doc):
    api = str(doc.get("apiVersion", ""))
    return bool(api and doc.get("kind") and (doc.get("metadata") or {}).get("name")) and not api.startswith(FOREIGN_APIS)


def _object(doc, rel, profile, nodes, edges):
    meta = doc.get("metadata") or {}
    namespace = meta.get("namespace") or "default"
    oid = object_id(doc["kind"], namespace, meta["name"])
    known = nodes.get(oid)
    profiles = (known.attrs["profiles"] if known else []) + ([profile] if profile else [])
    nodes[oid] = Node(oid, doc["kind"], title="%s %s" % (doc["kind"], meta["name"]), lane="cluster", excerpt=rel,
                      ext=bool(Vars.unresolved(str(meta["name"]))),
                      attrs={"path": rel, "namespace": namespace, "profiles": profiles,
                             "doc": known.attrs["doc"] if known else doc})
    edges.append(Edge("file:%s" % rel, oid, "declares", label=profile))
    edges.extend(_reference_edges(oid, doc, namespace))


def _cron_rules(doc):
    spec = doc.get("spec") or {}
    if doc["kind"] != "CronJob" or not spec.get("schedule"):
        return []
    meta = doc["metadata"]
    return [TimeRule(object_id("CronJob", meta.get("namespace"), meta["name"]), "fire", str(spec.get("timeZone") or "UTC"),
                     str(spec["schedule"]))]


def _reference_edges(oid, doc, namespace):
    found = []
    pod = _dig(doc, POD_PATHS.get(doc["kind"], WORKLOAD_POD)) or {}
    if pod.get("serviceAccountName"):
        found.append(Edge(oid, object_id("ServiceAccount", namespace, pod["serviceAccountName"]), "service-account"))
    for container in (pod.get("containers") or []) + (pod.get("initContainers") or []):
        for variable in container.get("env") or []:
            reference = (variable or {}).get("valueFrom") or {}
            for key, kind in (("configMapKeyRef", "ConfigMap"), ("secretKeyRef", "Secret")):
                if (reference.get(key) or {}).get("name"):
                    found.append(Edge(oid, object_id(kind, namespace, reference[key]["name"]), "env-from"))
        for source in container.get("envFrom") or []:
            for key, kind in (("configMapRef", "ConfigMap"), ("secretRef", "Secret")):
                if (source.get(key) or {}).get("name"):
                    found.append(Edge(oid, object_id(kind, namespace, source[key]["name"]), "env-from"))
    for volume in pod.get("volumes") or []:
        for key, kind, field in (("configMap", "ConfigMap", "name"), ("secret", "Secret", "secretName"),
                                 ("persistentVolumeClaim", "PersistentVolumeClaim", "claimName")):
            if (volume.get(key) or {}).get(field):
                found.append(Edge(oid, object_id(kind, namespace, volume[key][field]), "mounts"))
    role = doc.get("roleRef") or {}
    if role.get("name"):
        scope = namespace if role.get("kind") == "Role" else ""
        found.append(Edge(oid, object_id(role.get("kind", "Role"), scope, role["name"]), "binds"))
    for subject in doc.get("subjects") or []:
        if subject.get("kind") == "ServiceAccount":
            found.append(Edge(oid, object_id("ServiceAccount", subject.get("namespace") or namespace,
                                             subject.get("name")), "binds"))
    return found


def _selector_edges(objects, edges):
    objects = list(objects)
    for service in objects:
        selector = ((service.attrs["doc"].get("spec") or {}).get("selector")) if service.kind == "Service" else None
        if not selector:
            continue
        for workload in objects:
            labels = (_dig(workload.attrs["doc"], ("spec", "template", "metadata", "labels")) or {})
            if workload.attrs["namespace"] == service.attrs["namespace"] and labels and all(
                    str(labels.get(k)) == str(v) for k, v in selector.items()):
                edges.append(Edge(service.id, workload.id, "selects"))


def _dig(value, path):
    for key in path:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value
