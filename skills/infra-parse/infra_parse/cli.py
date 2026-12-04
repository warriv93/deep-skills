import argparse
import json
import shutil
import sys
from pathlib import Path

from . import flow_change, graph, holes, snapshot
from .emit import card, mermaid, schedule
from .vars import Vars


def main(argv=None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if not Path(args.repo).is_dir():
        parser.error("%s is not a directory" % args.repo)
    if args.base is not None:
        try:
            args.base = snapshot.merge_base(args.repo, args.base)
        except ValueError as error:
            parser.error(str(error))
    head = graph.build(args.repo, Vars.from_patterns(args.repo, args.vars))
    base = _base(args) if args.base is not None else None
    diffed = graph.diff(base, head)
    print(EMITS[args.emit](diffed, args))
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


def _changed(diffed, args):
    found = flow_change.changes(diffed)
    return "\n".join(c.line() for c in found) if found else "NO-FLOW-CHANGE"


def _mermaid(diffed, args):
    return mermaid.to_markdown(diffed, compared=args.base is not None)


def _schedule(diffed, args):
    return schedule.to_table(diffed.rules)


def _card(diffed, args):
    apps = sorted({n.attrs["app"] for n in diffed.nodes if n.kind == "profile"}) if not args.base else None
    texts = _texts(args.repo, args.base) if args.base else None
    return json.dumps(card.to_card(diffed, holes.find(diffed), graph.path_to_prod(diffed), apps, texts), indent=2, default=list)


def _texts(repo, base):
    def both(path):
        head = Path(repo) / path
        return snapshot.show(repo, base, path), head.read_text() if head.is_file() else None
    return both


EMITS = {"changed": _changed, "mermaid": _mermaid, "schedule": _schedule, "card": _card}

if __name__ == "__main__":
    sys.exit(main())
