from dataclasses import dataclass

from .graph import step_pairs

JOB_KEYS = ("needs", "if", "strategy", "permissions", "uses", "with", "environment")
WORKFLOW_KEYS = ("permissions", "concurrency")
STEP_COSMETIC = {"name", "run"}
GUARD_KEYS = ("selector", "selectors", "suspended")
TIMING = {"schedule", "timeZone", "timeWindows"}


@dataclass(frozen=True, order=True)
class FlowChange:
    kind: str
    id: str

    def line(self):
        return "FLOW-CHANGED %s %s" % (self.kind, self.id)


def changes(diffed) -> list:
    workflows = {n.id: n.status for n in diffed.nodes if n.kind == "workflow"}
    found = set()
    for node in diffed.nodes:
        if node.status == "same":
            continue
        if _schedule_moved(node):
            found.add(FlowChange("schedule", node.id))
        found.update(KINDS.get(node.kind, _nothing)(node, workflows))
    return sorted(found)


def _trigger(node, workflows):
    if workflows.get(node.attrs["workflow"]) in ("added", "removed"):
        return []
    return [FlowChange("trigger", node.attrs["workflow"])]


def _workflow(node, workflows):
    if node.status != "changed" or _differs(node, WORKFLOW_KEYS):
        return [FlowChange("job-graph", node.id)]
    return []


def _job(node, workflows):
    if node.status != "changed" or _differs(node, JOB_KEYS) or _steps_reshaped(node):
        return [FlowChange("job-graph", node.attrs["workflow"])]
    return []


def _action(node, workflows):
    if node.status != "changed" or _steps_reshaped(node):
        return [FlowChange("job-graph", node.id)]
    return []


def _stage(node, workflows):
    return [FlowChange("stage", node.id)]


def _target(node, workflows):
    return [FlowChange("target", node.id)]


def _guard(node, workflows):
    if node.status != "changed" or _differs(node, GUARD_KEYS):
        return [FlowChange("stage", node.id)]
    if _untimed(_before(node).get("rules")) != _untimed(node.attrs.get("rules")):
        return [FlowChange("stage", node.id)]
    return []


def _nothing(node, workflows):
    return []


def _before(node):
    return node.attrs.get("was", {}) if node.status == "changed" else {}


def _differs(node, keys):
    was = _before(node)
    return any(was.get(k) != node.attrs.get(k) for k in keys)


def _schedule_moved(node):
    if node.status == "changed":
        return _before(node).get("schedule", ()) != node.attrs.get("schedule", ())
    return bool(node.attrs.get("schedule"))


def _untimed(value):
    if isinstance(value, dict):
        return {k: _untimed(v) for k, v in value.items() if k not in TIMING}
    if isinstance(value, list):
        return [_untimed(v) for v in value]
    return value


def _steps_reshaped(node):
    pairs = node.attrs.get("step_changes")
    if pairs is None:
        pairs = step_pairs(_before(node).get("steps") or [], node.attrs.get("steps") or [])
    return any(p["status"] in ("added", "removed") or set(p["fields"]) - STEP_COSMETIC for p in pairs)


KINDS = {
    "trigger": _trigger,
    "workflow": _workflow,
    "job": _job,
    "action": _action,
    "stage": _stage,
    "target": _target,
    "automation": _guard,
    "policy": _guard,
}
