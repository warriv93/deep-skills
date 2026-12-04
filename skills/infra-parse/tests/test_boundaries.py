import ast
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
PACKAGE = SKILL / "infra_parse"
CLOUD_CLIS = {"gcloud", "kubectl", "kustomize", "helm"}


def modules():
    for path in sorted(PACKAGE.rglob("*.py")):
        yield path.relative_to(PACKAGE).with_suffix("").as_posix().replace("/", "."), ast.parse(path.read_text())


def imported(name, tree):
    package = name.split(".")[:-1]
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level:
            stem = package[:len(package) - node.level + 1] + ([node.module] if node.module else [])
            base = ".".join(stem)
            found.update(("%s.%s" % (base, a.name)).strip(".") for a in node.names)
            found.add(base)
        elif isinstance(node, ast.ImportFrom) and (node.module or "").startswith("infra_parse"):
            found.add(node.module[len("infra_parse."):])
            found.update("%s.%s" % (node.module[len("infra_parse."):], a.name) for a in node.names)
        elif isinstance(node, ast.Import):
            found.update(a.name[len("infra_parse."):] for a in node.names if a.name.startswith("infra_parse."))
    return {m for m in found if m and (PACKAGE / (m.replace(".", "/") + ".py")).exists()}


def subprocess_calls(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and isinstance(node.func.value, ast.Name) and node.func.value.id in ("subprocess", "os"):
            yield node


def words(call):
    return {n.value.split()[0] for n in ast.walk(call) if isinstance(n, ast.Constant) and isinstance(n.value, str)
            and n.value.strip()}


class Boundaries(unittest.TestCase):
    def test_layers(self):
        allowed = {"sources": {"model", "vars", "yaml_docs"}, "emit": {"model", "emit"}}
        for name, tree in modules():
            deps = imported(name, tree)
            layer = name.split(".")[0]
            if layer in allowed:
                strays = {d for d in deps if d.split(".")[0] not in allowed[layer]}
                self.assertEqual(set(), strays, name)
            self.assertNotIn("cli", deps, name)

    def test_no_cloud_cli(self):
        runners = set()
        for name, tree in modules():
            for call in subprocess_calls(tree):
                self.assertEqual(set(), words(call) & CLOUD_CLIS, name)
                if "git" in words(call):
                    runners.add(name)
            self.assertNotIn("subprocess", {a.name for n in ast.walk(tree) if isinstance(n, ast.Import)
                                            for a in n.names} - ({"subprocess"} if name == "snapshot" else set()),
                             name)
        self.assertEqual({"snapshot"}, runners)


if __name__ == "__main__":
    unittest.main()
