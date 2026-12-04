import functools
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "vendor"))

import yaml  # noqa: E402

from .snapshot import listed_files  # noqa: E402

BOOL = "tag:yaml.org,2002:bool"
TIMESTAMP = "tag:yaml.org,2002:timestamp"
INT = "tag:yaml.org,2002:int"
FLOAT = "tag:yaml.org,2002:float"
PLACEHOLDER = re.compile(r"(?<!\$)\{\{\s*([A-Za-z_][A-Za-z0-9_.-]*)\s*\}\}")
SKIPPED_DIRS = {".git", "node_modules"}
MASK = re.compile(r"__tpl_([A-Za-z_][A-Za-z0-9_.-]*?)__")


class _Loader(yaml.SafeLoader):
    pass


_Loader.yaml_implicit_resolvers = {
    first: [(tag, rx) for tag, rx in resolvers if tag not in (BOOL, TIMESTAMP, INT, FLOAT)]
    for first, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
_Loader.add_implicit_resolver(BOOL, re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$"), list("tTfF"))
_Loader.add_implicit_resolver(INT, re.compile(
    r"^(?:[-+]?0b[0-1_]+|[-+]?0[0-7_]+|[-+]?(?:0|[1-9][0-9_]*)|[-+]?0x[0-9a-fA-F_]+)$"), list("-+0123456789"))
_Loader.add_implicit_resolver(FLOAT, re.compile(
    r"^(?:[-+]?(?:[0-9][0-9_]*)\.[0-9_]*(?:[eE][-+][0-9]+)?|\.[0-9][0-9_]*(?:[eE][-+][0-9]+)?"
    r"|[-+]?\.(?:inf|Inf|INF)|\.(?:nan|NaN|NAN))$"), list("-+0123456789."))


def parse(text):
    masked = PLACEHOLDER.sub(lambda m: "__tpl_%s__" % m.group(1), text)
    try:
        docs = list(yaml.load_all(masked, Loader=_Loader))
    except yaml.YAMLError:
        return []
    return [_unmask(d) for d in docs if isinstance(d, dict)]


def read_docs(path, marker=""):
    try:
        text = Path(path).read_text()
    except (OSError, UnicodeDecodeError):
        return []
    return parse(text) if marker in text else []


def files(repo, patterns):
    repo = Path(repo)
    shapes = [glob_regex(p) for p in patterns]
    return [repo / rel for rel in listing(str(repo)) if any(shape.match(rel) for shape in shapes)]


@functools.lru_cache(maxsize=8)
def listing(repo):
    return tuple(walk(repo))


def walk(repo):
    listed = listed_files(repo)
    if listed is None:
        return _walked(repo)
    return (name for name in listed if not SKIPPED_DIRS & set(name.split("/")[:-1]) and _plain_file(repo, name))


def _walked(repo):
    for root, dirs, names in os.walk(repo):
        dirs[:] = sorted(d for d in dirs if d not in SKIPPED_DIRS)
        base = Path(root).relative_to(repo).as_posix()
        for name in sorted(names):
            if not os.path.islink(os.path.join(root, name)):
                yield name if base == "." else "%s/%s" % (base, name)


def _plain_file(repo, name):
    path = os.path.join(repo, name)
    return os.path.isfile(path) and not os.path.islink(path)


def glob_regex(pattern):
    parts = re.split(r"(\*\*/|\*\*|\*|\?)", pattern)
    wild = {"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*", "?": "[^/]"}
    return re.compile("^" + "".join(wild.get(part, re.escape(part)) for part in parts) + "$")


def repo_docs(repo):
    found = []
    for path in files(repo, ["**/*.yaml", "**/*.yml"]):
        if not path.relative_to(repo).as_posix().startswith(".github/"):
            found.extend((path, doc) for doc in read_docs(path, marker="apiVersion"))
    return found


def _unmask(value):
    if isinstance(value, str):
        return MASK.sub(lambda m: "{{%s}}" % m.group(1), value)
    if isinstance(value, list):
        return [_unmask(v) for v in value]
    if isinstance(value, dict):
        return {_unmask(k): _unmask(v) for k, v in value.items()}
    return value
