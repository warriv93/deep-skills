import re
from pathlib import Path

from infra_parse import graph
from infra_parse.emit import mermaid
from infra_parse.vars import Vars

FIXTURES = Path(__file__).resolve().parent / "fixtures"
PROPERTIES = "{app}/conf/{profile}/deploy.properties"
NOT_HERE = "not in this repo"
NODE = re.compile(r'(\w+)(?:\(\[|\[\(|\[|\{\{)"(.*?)"(?:\]\)|\)\]|\]|\}\})')
CLASSES = re.compile(r"^\s*class ([\w,]+) (\w+)\s*$", re.M)
STATUSES = {"added", "removed", "changed", "same"}


def emitted(name):
    base, head = FIXTURES / name / "base", FIXTURES / name / "head"
    built = [graph.build(side, Vars.from_patterns(side, [PROPERTIES])) for side in (base, head)]
    return mermaid.to_markdown(graph.diff(*built))


def sections(markdown):
    found = {}
    for side, body in re.findall(r"\*\*(Before|After)\*\*\n(.*?)(?=\n\*\*|\n<sub>|\Z)", markdown, re.S):
        nodes = found.setdefault(side, {})
        for block in re.findall(r"```mermaid\n(.*?)```", body, re.S):
            nodes.update(_nodes(block))
    return found


def blocks(markdown):
    return re.findall(r"```mermaid\n(.*?)```", markdown, re.S)


def _nodes(block):
    labels = {node_id: label for node_id, label in NODE.findall(block)}
    classes = {}
    for ids, name in CLASSES.findall(block):
        for node_id in ids.split(","):
            classes.setdefault(node_id, set()).add(name)
    nodes = {}
    for node_id, label in labels.items():
        lines = label.split("<br/>")
        shown = tuple(line for line in lines if line != NOT_HERE)
        status = (classes.get(node_id, set()) & STATUSES) or {"same"}
        ext = NOT_HERE in lines and "ext" in classes.get(node_id, set())
        nodes[" | ".join(shown)] = (next(iter(status)), ext)
    return nodes
