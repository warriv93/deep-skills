import itertools
import re

from . import apps as app_folders
from .graph import UNCOMPARED
from .model import Hole
from .sources.gha import EXPRESSION

NEEDS_OUTPUT = re.compile(r"needs\.([A-Za-z0-9_-]+)\.outputs\b")
SECRET = re.compile(r"secrets\.([A-Za-z0-9_]+)")
DOCKER_PUSH = re.compile(r"docker\s+push\s+(?:\"([^\"]+)\"|'([^']+)'|(\S+))")
LEVELS = {"none": 0, "read": 1, "write": 2}
CI_KINDS = {"workflow", "job", "action"}


def find(graph) -> list:
    return [hole for rule in RULES for hole in rule(graph)]


def needs_skips_producer(graph) -> list:
    found = []
    for job in _present(graph, "job"):
        attrs = _after(job)
        for producer in sorted(set(NEEDS_OUTPUT.findall(repr(attrs))) - set(attrs["needs"])):
            found.append(Hole("needs_skips_producer", job.id, "job %s reads outputs of job %s without needs: %s" % (
                _job_name(job), producer, producer)))
    return found


def image_not_released(graph) -> list:
    found = []
    jobs = _present(graph, "job")
    for workflow in _present(graph, "workflow"):
        members = [j for j in jobs if j.attrs["workflow"] == workflow.id]
        env = workflow.attrs.get("env") or {}
        released = {name for job in members for name in _images(job, env, _released_refs)}
        if not released:
            continue
        for job in members:
            unreleased = sorted(_images(job, env, _pushed_refs) - released)
            if unreleased:
                found.append(Hole("image_not_released", job.id, "%s pushes %s, which no release in %s deploys" % (
                    _label(job.id), ", ".join(unreleased), _label(workflow.id))))
    return found


def target_outside_app(graph) -> list:
    apps = sorted({n.attrs["app"] for n in _present(graph, "profile")}, key=len, reverse=True)
    found = []
    for stage in _present(graph, "stage"):
        target = graph.node("target:%s" % stage.attrs["targetId"])
        if target is None or target.ext or target.status == "removed":
            continue
        home, owner = _app(apps, stage.attrs["dir"]), _app(apps, target.excerpt)
        if home and owner and home != owner:
            found.append(Hole("target_outside_app", stage.id, "%s in %s deploys %s, which %s defines" % (
                _label(stage.id), home, target.title, owner)))
    return found


def permissions_widened(graph) -> list:
    found = []
    for node in graph.nodes:
        if node.kind not in ("workflow", "job") or node.status not in ("added", "changed"):
            continue
        if _inherits(node, "before") and _inherits(node, "after"):
            continue
        before = _levels(_permissions(graph, node, "before"))
        after = _levels(_permissions(graph, node, "after"))
        widened = ["%s: %s -> %s" % (scope, _level(before, scope), _level(after, scope))
                   for scope in sorted(set(before) | set(after))
                   if LEVELS.get(_level(after, scope), 0) > LEVELS.get(_level(before, scope), 0)]
        if widened:
            found.append(Hole("permissions_widened", node.id, "%s widens permissions: %s" % (
                _label(node.id), ", ".join(widened))))
    return found


def secret_added(graph) -> list:
    before = _secret_readers(graph, _before, "added")
    new = {}
    for secret, readers in _secret_readers(graph, _after, "removed").items():
        for reader in readers - before.get(secret, set()):
            new.setdefault(reader, []).append(secret)
    return [Hole("secret_added", reader, "%s reads %s, new in this change" % (_label(reader), ", ".join(sorted(s))))
            for reader, s in sorted(new.items())]


def orphaned(graph) -> list:
    return [Hole("orphaned", e.dst, "%s stays on %s: no Target deploys it there any more, and nothing deletes it" % (
        _label(e.dst), _label(e.src))) for e in graph.edges if e.kind == "hosts" and e.status == "removed"]


def shared_cluster(graph) -> list:
    owners = app_folders.ids(graph)
    on_cluster = {}
    for target in _present(graph, "target"):
        app = None if target.ext else app_folders.owner(owners, target.excerpt)
        for edge in graph.out_edges(target.id, "runs-on"):
            if app and edge.status != "removed":
                on_cluster.setdefault(edge.dst, {}).setdefault(app, []).append(target.title)
    return [Hole("shared_cluster", cluster, "%s hosts Targets of %s" % (_label(cluster), ", ".join(
        "%s (%s)" % (app, ", ".join(sorted(titles))) for app, titles in sorted(by_app.items()))))
        for cluster, by_app in sorted(on_cluster.items()) if len(by_app) > 1]


RULES = (needs_skips_producer, image_not_released, target_outside_app, permissions_widened, secret_added, orphaned,
         shared_cluster)


def _present(graph, kind):
    return [n for n in graph.nodes if n.kind == kind and n.status != "removed"]


def _before(node):
    return _comparable(node.on("before"))


def _after(node):
    return _comparable(node.on("after"))


def _comparable(attrs):
    return None if attrs is None else {k: v for k, v in attrs.items() if k not in UNCOMPARED}


def _secret_readers(graph, attrs_of, absent):
    readers = {}
    for node in graph.nodes:
        attrs = attrs_of(node) if node.kind in CI_KINDS else None
        for secret in SECRET.findall(repr(attrs)) if attrs else ():
            readers.setdefault(secret, set()).add(node.id)
    for edge in graph.edges:
        if edge.status != absent and edge.dst.startswith("k8s:Secret/"):
            readers.setdefault(_label(edge.dst), set()).add(edge.src)
    return readers


def _inherits(node, side):
    attrs = node.on(side)
    return node.kind == "job" and (attrs is None or attrs.get("permissions") is None)


def _permissions(graph, node, side):
    attrs = node.on(side) or {}
    if node.kind == "job" and attrs and attrs.get("permissions") is None:
        workflow = graph.node(attrs["workflow"])
        return ((workflow.on(side) if workflow else None) or {}).get("permissions")
    return attrs.get("permissions")


def _levels(permissions):
    if isinstance(permissions, str):
        return {"*": permissions.replace("-all", "")}
    return {str(k): str(v) for k, v in (permissions or {}).items()}


def _level(levels, scope):
    return levels.get(scope, levels.get("*", "none"))


def _images(job, env, refs_of):
    names = set()
    for step in job.attrs.get("steps") or []:
        if not isinstance(step, dict):
            continue
        scope = {**env, **(step.get("env") or {})}
        for ref in refs_of(step):
            for expanded in _expansions(ref, scope, _matrix(job)):
                name = expanded.rsplit("/", 1)[-1].split("@")[0].split(":")[0]
                if name and "${{" not in name:
                    names.add(name)
    return names


def _pushed_refs(step):
    refs = ["".join(quoted) for quoted in DOCKER_PUSH.findall(str(step.get("run") or ""))]
    given = step.get("with") or {}
    if str(given.get("push")).lower() == "true":
        refs += [t for t in re.split(r"[\s,]+", str(given.get("tags") or "")) if t]
    return refs


def _released_refs(step):
    images = str((step.get("with") or {}).get("images") or "")
    return [pair.split("=", 1)[-1].strip() for pair in images.split(",") if pair.strip()]


def _matrix(job):
    matrix = (job.attrs.get("strategy") or {}).get("matrix")
    if not isinstance(matrix, dict):
        return {}
    values = {k: [str(v) for v in vs] for k, vs in matrix.items() if isinstance(vs, list) and k not in ("include", "exclude")}
    for entry in matrix.get("include") or []:
        for key, value in (entry or {}).items():
            values.setdefault(key, []).append(str(value))
    return values


def _expansions(ref, env, matrix):
    keys = sorted({m.group(2) for m in EXPRESSION.finditer(ref) if m.group(1) == "matrix" and m.group(2) in matrix})
    for combination in itertools.product(*(matrix[k] for k in keys)):
        values = {"env": env, "matrix": dict(zip(keys, combination))}
        yield EXPRESSION.sub(lambda m: str(values[m.group(1)].get(m.group(2), m.group(0))), ref)


def _app(apps, path):
    return next((app for app in apps if path == app or path.startswith(app + "/")), None)


def _job_name(job):
    return job.id.rsplit("/", 1)[-1]


def _label(node_id):
    prefix, rest = node_id.split(":", 1)
    if prefix == "k8s":
        return "%s %s" % tuple(rest.split("/", 1))
    return "%s %s" % (prefix, rest)
