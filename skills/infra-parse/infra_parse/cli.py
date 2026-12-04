import argparse
import json
import shutil
import sys

from . import flow_change, graph, holes, snapshot
from .emit import card, mermaid, schedule
from .vars import Vars


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    head = graph.build(args.repo, Vars.from_patterns(args.repo, args.vars))
    base = _base(args) if args.base else None
    diffed = graph.diff(base, head)
    print(EMITS[args.emit](diffed, base is None))
    return 0


def _parser():
    parser = argparse.ArgumentParser(prog="infra-parse")
    parser.add_argument("repo")
    parser.add_argument("--base")
    parser.add_argument("--vars", action="append", default=[], metavar="PATTERN")
    parser.add_argument("--emit", required=True, choices=sorted(EMITS))
    return parser


def _base(args):
    tree = snapshot.base_tree(args.repo, args.base)
    try:
        return graph.build(tree, Vars.from_patterns(tree, args.vars))
    finally:
        shutil.rmtree(tree, ignore_errors=True)


def _changed(diffed, no_base):
    found = flow_change.changes(diffed)
    return "\n".join(c.line() for c in found) if found else "NO-FLOW-CHANGE"


def _mermaid(diffed, no_base):
    return mermaid.to_markdown(diffed)


def _schedule(diffed, no_base):
    return schedule.to_table(diffed.rules)


def _card(diffed, no_base):
    apps = sorted({n.attrs["app"] for n in diffed.nodes if n.kind == "profile"}) if no_base else None
    return json.dumps(card.to_card(diffed, holes.find(diffed), apps), indent=2, default=list)


EMITS = {"changed": _changed, "mermaid": _mermaid, "schedule": _schedule, "card": _card}

if __name__ == "__main__":
    sys.exit(main())
