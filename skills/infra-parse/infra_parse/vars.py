import re
from pathlib import Path

from .yaml_docs import PLACEHOLDER, files


class Vars:
    def __init__(self, table=None):
        self._table = table or {}

    @classmethod
    def empty(cls):
        return cls()

    @classmethod
    def from_patterns(cls, repo, patterns):
        repo = Path(repo)
        table = {}
        for pattern in patterns:
            shape = re.compile(
                "^" + re.escape(pattern).replace(r"\{app\}", "(?P<app>.+?)").replace(r"\{profile\}", "(?P<profile>[^/]+)") + "$"
            )
            for path in files(repo, [pattern.replace("{app}", "**").replace("{profile}", "*")]):
                match = shape.match(path.relative_to(repo).as_posix())
                if match and path.is_file():
                    key = (match.groupdict().get("app", ""), match.groupdict().get("profile", ""))
                    table.setdefault(key, {}).update(_properties(path.read_text()))
        return cls(table)

    def apps(self):
        return sorted({a for a, _ in self._table}, key=len, reverse=True)

    def profiles(self, app):
        return sorted(p for a, p in self._table if a == app)

    def resolve(self, text, app, profile):
        values = self._table.get((app, profile), {})
        return PLACEHOLDER.sub(lambda m: values.get(m.group(1), m.group(0)), text)

    @staticmethod
    def unresolved(text):
        return sorted(set(PLACEHOLDER.findall(text)))


def _properties(text):
    values = {}
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith(("#", "!")) and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    return values
