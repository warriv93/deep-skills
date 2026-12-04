import re
from collections import defaultdict
from dataclasses import dataclass, replace
from pathlib import PurePosixPath
from typing import Dict, List, Tuple

from ..model import Graph

COLUMN = 830
LEGIBLE = 90
SAFETY = 1.15
CHARACTER = 7.8
WRAP = 200
PADDING = {"rect": 60, "cylinder": 60, "hexagon": 90, "stadium": 27}
NODE_GAP = 50
LABEL_GAP = 45
NOT_HERE = "not in this repo"
NO_PATH = "_Nothing on the path to PROD._"
SIDES = ("Before", "After")
SHAPES = {"rect": '["%s"]', "stadium": '(["%s"])', "cylinder": '[("%s")]', "hexagon": '{{"%s"}}'}
FILLS = {
    "added": "fill:#dafbe1,stroke:#2da44e,color:#116329",
    "removed": "fill:#ffebe9,stroke:#cf222e,color:#82071e",
    "changed": "fill:#fff8c5,stroke:#bf8700,color:#1f2328",
    "same": "fill:#ffffff,stroke:#8c959f,color:#1f2328",
}
LEGEND = ("<sub>Green: added · red: removed · amber: changed · white: unchanged · dashed: not in this repo. "
          "Numbers follow one release from a merge to PROD.</sub>")
DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


@dataclass(frozen=True)
class Box:
    id: str
    label: str
    shape: str = "rect"
    status: str = "same"
    ext: bool = False
    guard: bool = False

    def width(self):
        lines = self.label.split("<br/>")
        text = min(max(len(line) for line in lines) * CHARACTER, WRAP)
        return text + PADDING[self.shape]


@dataclass(frozen=True)
class Link:
    src: str
    dst: str
    label: str = ""
    dotted: bool = False

    def width(self):
        return len(self.label) * CHARACTER + LABEL_GAP if self.label else NODE_GAP


@dataclass(frozen=True)
class Diagram:
    boxes: Tuple[Box, ...]
    links: Tuple[Link, ...]
    direction: str = "LR"

    def source(self) -> str:
        lines = ["flowchart %s" % self.direction]
        for box in self.boxes:
            lines.append("  %s%s" % (box.id, SHAPES[box.shape] % box.label.replace('"', "#quot;")))
        for link in self.links:
            arrow = "-.->" if link.dotted else "-->"
            label = '|"%s"|' % link.label.replace('"', "#quot;") if link.label else ""
            lines.append("  %s %s%s %s" % (link.src, arrow, label, link.dst))
        lines.append("")
        lines += ["  classDef %s %s" % (status, style) for status, style in FILLS.items()]
        lines.append("  classDef ext stroke-dasharray:5 3")
        for status in FILLS:
            ids = [b.id for b in self.boxes if b.status == status]
            if ids:
                lines.append("  class %s %s" % (",".join(ids), status))
        outside = [b.id for b in self.boxes if b.ext]
        if outside:
            lines.append("  class %s ext" % ",".join(outside))
        return "\n".join(lines)

    def fit(self, column=COLUMN) -> List["Diagram"]:
        options = [[self], [self.turned()], self.split_guards()]
        for option in options:
            if all(d.legible(column) for d in option):
                return option
        return max(options, key=lambda option: min(d.smallest_at(column) for d in option))

    def turned(self) -> "Diagram":
        return replace(self, direction="TB")

    def legible(self, column) -> bool:
        return self.smallest_at(column) >= LEGIBLE

    def smallest_at(self, column) -> float:
        if not self.boxes:
            return float("inf")
        smallest = min(box.width() for box in self.boxes)
        return smallest * min(1.0, column / self.estimated_width())

    def estimated_width(self) -> float:
        ranks = self.ranks()
        rows = defaultdict(list)
        for box in self.boxes:
            rows[ranks[box.id]].append(box)
        if self.direction == "TB":
            return max(self._row_width(rank, row, ranks) for rank, row in rows.items()) * SAFETY
        total = sum(max(b.width() for b in row) for row in rows.values())
        for rank in range(1, len(rows)):
            total += max([l.width() for l in self.links if ranks[l.dst] == rank] or [NODE_GAP])
        return total * SAFETY

    def _row_width(self, rank, row, ranks) -> float:
        passing = [l for l in self.links if ranks[l.src] < rank < ranks[l.dst]]
        parts = [b.width() for b in row] + [l.width() - NODE_GAP for l in passing]
        return sum(parts) + NODE_GAP * (len(parts) - 1)

    def ranks(self) -> Dict[str, int]:
        ranks = {box.id: 0 for box in self.boxes}
        for _ in self.boxes:
            for link in self.links:
                ranks[link.dst] = max(ranks[link.dst], ranks[link.src] + 1)
        return ranks

    def split_guards(self) -> List["Diagram"]:
        guards = {b.id for b in self.boxes if b.guard}
        if not guards:
            return [self.turned()]
        plain = [l for l in self.links if l.src not in guards and l.dst not in guards]
        bridged = [Link(into.src, out.dst, into.label)
                   for into in self.links if into.dst in guards
                   for out in self.links if out.src == into.dst and out.dst not in guards]
        touching = [l for l in self.links if l.src in guards or l.dst in guards]
        involved = {i for l in touching for i in (l.src, l.dst)}
        main = Diagram(tuple(b for b in self.boxes if b.id not in guards), tuple(plain + bridged), "TB")
        second = Diagram(tuple(b for b in self.boxes if b.id in involved), tuple(touching), "LR")
        return [main, second.turned()]


def to_markdown(diffed: Graph, compared=True) -> str:
    flows = [Flow(diffed, members) for members in _components(diffed)]
    loose = [WorkflowFlow(diffed, w) for w in _unreleased_workflows(diffed, flows)]
    if compared:
        flows = [flow for flow in flows + loose if flow.changed()]
    else:
        flows = flows or loose
    if not flows:
        return ""
    parts = []
    for flow in flows:
        if len(flows) > 1:
            parts.append("**%s**" % flow.name())
        if not compared:
            parts.append(_fenced(flow.view("After")))
        for side in SIDES if compared else ():
            parts.append("**%s**\n\n%s" % (side, _fenced(flow.view(side))))
    parts.append(LEGEND)
    return "\n\n".join(parts)


def _fenced(diagram):
    if not diagram.boxes:
        return NO_PATH
    return "\n\n".join("```mermaid\n%s\n```" % d.source() for d in diagram.fit())


def _components(diffed):
    by_folder = defaultdict(list)
    for node in diffed.nodes:
        if node.kind == "pipeline":
            by_folder[node.attrs.get("dir") or node.id].append(node)
    return [sorted(pipelines, key=lambda p: p.id) for _, pipelines in sorted(by_folder.items())]


def _unreleased_workflows(diffed, flows):
    drawn = {w for flow in flows for w in flow.workflows}
    return sorted(n.id for n in diffed.nodes if n.kind == "workflow" and n.id not in drawn)


class Flow:
    def __init__(self, diffed, pipelines):
        self.diffed = diffed
        self.nodes = {n.id: n for n in diffed.nodes}
        self.pipelines = pipelines
        self.pipeline_ids = {p.id for p in pipelines}
        self.workflows = self._workflows()

    def name(self):
        folder = self.pipelines[0].attrs.get("dir") or self.pipelines[0].title
        return PurePosixPath(folder).parent.name or folder

    def changed(self):
        return any(n.status != "same" for n in self._members())

    def view(self, side) -> Diagram:
        return _View(self, side).diagram()

    def _workflows(self):
        releasers = [e.src for e in self.diffed.edges if e.kind == "releases" and e.dst in self.pipeline_ids]
        return sorted({job.attrs["workflow"] for job in self._jobs_behind(releasers)})

    def _jobs_behind(self, ids, seen=None):
        seen = set() if seen is None else seen
        for node_id in ids:
            node = self.nodes.get(node_id)
            if node is None or node_id in seen:
                continue
            seen.add(node_id)
            if node.kind == "job":
                yield node
            users = [e.src for e in self.diffed.edges if e.kind == "uses" and e.dst == node_id]
            yield from self._jobs_behind(users, seen)

    def _members(self):
        targets = {"target:%s" % attrs["targetId"] for n in self.diffed.nodes
                   if n.kind == "stage" and n.attrs["pipeline"] in self.pipeline_ids
                   for attrs in (n.on("before"), n.on("after")) if attrs}
        for node in self.diffed.nodes:
            owner = node.attrs.get("pipeline") if node.kind == "stage" else node.attrs.get("workflow")
            if (node.id in self.pipeline_ids or node.id in self.workflows or node.id in targets or owner in self.pipeline_ids
                    or owner in self.workflows or (node.kind in ("automation", "policy") and self._guards(node.id))):
                yield node

    def _guards(self, node_id):
        kinds = {"automates", "guards"}
        return any(e.src == node_id and e.kind in kinds and e.dst in self.pipeline_ids for e in self.diffed.edges)


class WorkflowFlow:
    def __init__(self, diffed, workflow_id):
        self.diffed = diffed
        self.workflow = diffed.node(workflow_id)

    def name(self):
        return self.workflow.id.split(":", 1)[1]

    def changed(self):
        return any(n.status != "same" for n in self._members())

    def view(self, side) -> Diagram:
        view = _View(self, side)
        if view._present(self.workflow):
            view._draw_jobs(self.workflow)
        return Diagram(tuple(view.boxes.values()), tuple(view.links))

    @property
    def nodes(self):
        return {n.id: n for n in self.diffed.nodes}

    def _members(self):
        return [self.workflow] + [n for n in self.diffed.nodes if n.attrs.get("workflow") == self.workflow.id
                                  and n.kind in ("trigger", "job")]


class _View:
    def __init__(self, flow, side):
        self.flow = flow
        self.side = side
        self.other = SIDES[1 - SIDES.index(side)]
        self.boxes: Dict[str, Box] = {}
        self.links: List[Link] = []
        self.step = 0

    def diagram(self):
        main = [w for w in self.flow.workflows if self._is_main(w)]
        for workflow in self.flow.workflows:
            if self._present(self.flow.nodes[workflow]):
                self._draw_workflow(workflow, numbered=workflow == (main[0] if main else None))
        for pipeline in self.flow.pipelines:
            if self._present(pipeline) and pipeline.id not in self.boxes:
                shown = self._box(pipeline.id, pipeline.title, status=self._pipeline_status(pipeline), ext=pipeline.ext)
                self._draw_stages(pipeline, shown, numbered=False)
        return Diagram(tuple(self.boxes.values()), tuple(self.links))

    def _present(self, node):
        return node.on(self.side.lower()) is not None

    def _edge_present(self, edge):
        return edge.on(self.side.lower())

    def _attrs(self, node):
        return node.on(self.side.lower()) or node.attrs

    def _edges(self, kind, src=None, dst=None):
        return [e for e in self.flow.diffed.edges if e.kind == kind and self._edge_present(e)
                and (src is None or e.src == src) and (dst is None or e.dst == dst)]

    def _children(self, owner, kind):
        return [n for n in self.flow.diffed.nodes if n.kind == kind and self._present(n)
                and self._attrs(n).get("workflow") == owner]

    def _box(self, key, label, shape="rect", status="same", ext=False, guard=False):
        if key not in self.boxes:
            label = label + ("<br/>" + NOT_HERE if ext else "")
            self.boxes[key] = Box("n%d" % len(self.boxes), label, shape, status, ext, guard)
        return self.boxes[key]

    def _link(self, src, dst, label="", dotted=False):
        self.links.append(Link(src.id, dst.id, label, dotted))

    def _numbered(self, numbered, text):
        if not numbered:
            return text
        self.step += 1
        return "%d · %s" % (self.step, text) if text else "%d" % self.step

    def _is_main(self, workflow):
        return any("main" in (self._attrs(t).get("filter") or {}).get("branches", [])
                   for t in self._children(workflow, "trigger") if self._attrs(t).get("event") == "push")

    def _draw_workflow(self, workflow_id, numbered):
        node = self.flow.nodes[workflow_id]
        jobs = self._children(workflow_id, "job")
        box = self._box(workflow_id, workflow_id.split(":", 1)[1], status=self._workflow_status(node, jobs))
        release = next((j for j in jobs if self._releases(j.id)), None)
        if numbered:
            entry = self._box(("developer", self.flow.name()), "Developer", "stadium")
            gate = str(self._attrs(release).get("if")) if release else ""
            via = "workflow_dispatch on main" if "workflow_dispatch" in gate else "merges to main"
            self._link(entry, box, self._numbered(True, via))
        else:
            self._link(self._stadium(workflow_id), box)
        if numbered:
            self._draw_artifacts(box, jobs)
        for edge in self._releases(release.id) if release else []:
            pipeline = self.flow.nodes[edge.dst]
            rel = self._box(pipeline.id, pipeline.title, status=self._pipeline_status(pipeline), ext=pipeline.ext)
            self._link(box, rel, self._numbered(numbered, "create release" if numbered else ""))
            self._draw_stages(pipeline, rel, numbered)

    def _releases(self, owner, seen=()):
        found = self._edges("releases", src=owner)
        for used in self._edges("uses", src=owner):
            if used.dst not in seen:
                found += self._releases(used.dst, seen + (owner,))
        return found

    def _draw_jobs(self, workflow):
        jobs = self._children(workflow.id, "job")
        box = self._box(workflow.id, self.flow.name(), status=self._workflow_status(workflow, jobs))
        for trigger in self._children(workflow.id, "trigger"):
            self._link(self._trigger_box(trigger), box)
        shown = {job.id: self._box(job.id, job.id.rsplit("/", 1)[1], status=job.status) for job in jobs}
        for job in jobs:
            needs = [e.src for e in self._edges("needs", dst=job.id) if e.src in shown]
            for need in needs:
                self._link(shown[need], shown[job.id])
            if not needs:
                self._link(box, shown[job.id])

    def _trigger_box(self, trigger):
        attrs = self._attrs(trigger)
        branches = (attrs.get("filter") or {}).get("branches") or []
        text = "%s → %s" % (attrs["event"], ", ".join(map(str, branches))) if branches else attrs["event"]
        return self._box(trigger.id, text, "stadium", status=trigger.status)

    def _stadium(self, workflow_id):
        triggers = self._children(workflow_id, "trigger")
        push = next((t for t in triggers if self._attrs(t).get("event") == "push"), triggers[0] if triggers else None)
        if push is None:
            return self._box(("entry", workflow_id), "trigger", "stadium")
        return self._trigger_box(push)

    def _workflow_status(self, node, jobs):
        if node.status in ("added", "removed"):
            return node.status
        children = jobs + self._children(node.id, "trigger")
        return "changed" if node.status == "changed" or any(c.status != "same" for c in children) else "same"

    def _draw_artifacts(self, box, jobs):
        for job in jobs:
            images = self._images(job)
            if images and self._edges("builds", src=job.id):
                label = "<br/>".join(images)
                shown = self._box(("image", job.id), label, "cylinder", status=self._image_status(job, images))
                self._link(box, shown, self._numbered(True, "push" if len(images) == 1 else "push, matrix ×%d" % len(images)))
            tag = self._tag(job)
            if tag:
                self._link(box, self._box(("tag", job.id), "git tag " + tag, status=job.status))

    def _images(self, job):
        steps = self._attrs(job).get("steps") or []
        env = self._workflow_env(job)
        for step in steps:
            found = re.search(r'--tag[= ](?:"([^"]*)"|([^\s"]+))', str(step.get("run") or ""))
            if found:
                return _expand_all(re.sub(r"^\$\{\{[^}]*\}\}/", "", found.group(1) or found.group(2)), env, self._matrix(job))
        return []

    def _tag(self, job):
        steps = [s for s in self._attrs(job).get("steps") or [] if not str(s.get("uses") or "").startswith("actions/checkout")]
        scripts = [str((s.get("with") or {}).get("script") or "") for s in steps]
        if not steps or not all("refs/tags/" in script for script in scripts):
            return ""
        found = re.search(r"refs/tags/([^'\"`]+)", scripts[0])
        return _expand_all(found.group(1), self._workflow_env(job), [{}])[0] if found else ""

    def _workflow_env(self, job):
        workflow = self.flow.nodes[self._attrs(job)["workflow"]]
        return self._attrs(workflow).get("env") or {}

    def _matrix(self, job):
        matrix = (self._attrs(job).get("strategy") or {}).get("matrix") or {}
        return [dict(entry) for entry in matrix.get("include") or []] or [{}]

    def _image_status(self, job, images):
        mine, theirs = set(images), set(_View(self.flow, self.other)._images_of(job.id))
        gone = mine - theirs
        if not mine or gone == mine:
            return "removed" if self.side == "Before" else "added"
        return "changed" if gone else "same"

    def _images_of(self, job_id):
        job = self.flow.nodes.get(job_id)
        return self._images(job) if job and self._present(job) else []

    def _pipeline_status(self, pipeline):
        if pipeline.status in ("added", "removed"):
            return pipeline.status
        stages = [s for s in self._stages(pipeline) if s.status != "same"]
        return "changed" if pipeline.status == "changed" or stages else "same"

    def _stages(self, pipeline):
        stages = [n for n in self.flow.diffed.nodes
                  if n.kind == "stage" and self._present(n) and n.attrs["pipeline"] == pipeline.id]
        return sorted(stages, key=lambda s: int(s.id.rsplit("stage", 1)[1]))

    def _draw_stages(self, pipeline, release, numbered):
        stages = self._stages(pipeline)
        boxes = []
        for stage in stages:
            attrs = self._attrs(stage)
            target = self.flow.nodes.get("target:%s" % attrs["targetId"])
            boxes.append(self._box(stage.id, self._stage_label(attrs, target), status=self._stage_status(stage),
                                   ext=target is None or target.ext))
        for n, stage in enumerate(stages):
            if n == 0:
                self._link(release, boxes[0], self._numbered(numbered, "stage 1, auto" if numbered else "auto"))
            else:
                self._promote(pipeline, stages[n - 1], stage, boxes[n - 1], boxes[n], numbered,
                              last=n == len(stages) - 1)
        for stage, box in zip(stages, boxes):
            self._draw_policies(pipeline, self._attrs(stage)["targetId"], box)

    def _stage_label(self, attrs, target):
        label = "Target %s · %s" % (attrs["targetId"], "+".join(attrs.get("profiles") or []))
        shown = self._attrs(target) if target and not target.ext else {}
        cluster = shown.get("cluster") or ""
        label += "<br/>on the %s cluster" % cluster if cluster else ""
        return label + ("<br/>needs approval" if shown.get("requireApproval") is True else "")

    def _stage_status(self, stage):
        status = self._stage_move(stage)
        target = self.flow.nodes.get("target:%s" % self._attrs(stage)["targetId"])
        return "changed" if status == "same" and target is not None and target.status != "same" else status

    def _stage_move(self, stage):
        key = self._key(stage)
        across = _View(self.flow, self.other)
        others = {across._key(s) for p in self.flow.pipelines for s in across._stages(p)}
        if self.side == "Before":
            if key not in others:
                return "removed"
            return "same" if stage.status == "removed" else stage.status
        if key not in others:
            return "added"
        return "same" if stage.status == "same" else "changed"

    def _key(self, stage):
        attrs = self._attrs(stage)
        return attrs["targetId"], tuple(attrs.get("profiles") or [])

    def _promote(self, pipeline, previous, stage, source, destination, numbered, last):
        automation = self._automation(pipeline, self._attrs(previous)["targetId"], self._attrs(stage)["targetId"])
        if automation is None:
            guarded = self._guarded(pipeline, self._attrs(stage)["targetId"])
            text = "a person promotes" + (", any hour" if last and not guarded else "")
            self._link(source, destination, self._numbered(numbered, text))
            return
        timed = self._box(automation.id, "Automation %s" % automation.title, "hexagon", automation.status, guard=True)
        self._link(source, timed, self._numbered(numbered, _schedule_label(self._attrs(automation))))
        self._link(timed, destination)

    def _automation(self, pipeline, source, destination):
        for edge in self._edges("automates", dst=pipeline.id):
            node = self.flow.nodes[edge.src]
            watched = [e.dst for e in self._edges("watches", src=node.id)]
            promoted = [e.dst for e in self._edges("promotes", src=node.id)]
            if "target:%s" % source in watched and "target:%s" % destination in promoted:
                return node
        return None

    def _guarded(self, pipeline, target):
        return bool(self._policies(pipeline, target))

    def _policies(self, pipeline, target):
        found = []
        for edge in self._edges("guards", dst=pipeline.id):
            if self._edges("guards", src=edge.src, dst="target:%s" % target):
                found.append(self.flow.nodes[edge.src])
        return found

    def _draw_policies(self, pipeline, target, destination):
        for policy in self._policies(pipeline, target):
            shown = self._box(policy.id, "DeployPolicy %s" % policy.title, "hexagon", policy.status, guard=True)
            self._link(shown, destination, _window_label(self._attrs(policy)), dotted=True)


def _expand_all(template, env, matrices):
    out = []
    for entry in matrices:
        text = template
        for _ in range(3):
            text = re.sub(r"\$\{\{\s*env\.([A-Za-z0-9_-]+)\s*\}\}", lambda m: str(env.get(m.group(1), m.group(0))), text)
            text = re.sub(r"\$\{\{\s*matrix\.([A-Za-z0-9_-]+)\s*\}\}", lambda m: str(entry.get(m.group(1), m.group(0))), text)
            text = re.sub(r"\$\{\{\s*github\.run_number\s*\}\}", "N", text)
        out.append(text)
    return list(dict.fromkeys(out))


def _schedule_label(attrs) -> str:
    for rule in attrs.get("schedule") or ():
        if rule.kind == "fire" and rule.cron:
            return _cron_label(rule.cron)
    return "on a schedule"


def _cron_label(cron) -> str:
    fields = cron.split()
    if len(fields) != 5 or not (fields[0].isdigit() and fields[1].isdigit()):
        return cron
    clock = "%02d:%02d" % (int(fields[1]), int(fields[0]))
    days = fields[4]
    found = re.fullmatch(r"([0-7])-([0-7])", days)
    if found:
        return "%s %s–%s" % (clock, DAYS[int(found.group(1))], DAYS[int(found.group(2))])
    if days == "*":
        return "%s daily" % clock
    return "%s %s" % (clock, days)


def _window_label(attrs) -> str:
    for rule in attrs.get("schedule") or ():
        for window in rule.windows:
            if window[0] == "weekly":
                return "blocks %s–%s" % (window[2], window[3])
    return "blocks"
