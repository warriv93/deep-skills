import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from infra_parse.emit.mermaid import Box, Diagram, Link

from .flow_fixture import blocks, emitted

COLUMN = 830
MINIMUM = 90
NPX_MMDC = ["npx", "--yes", "@mermaid-js/mermaid-cli@11"]
NUMBER = r"-?\d+(?:\.\d+)?"


def mmdc_command(version):
    return ["mmdc"] if version and version.strip().lstrip("v").split(".")[0] == "11" else NPX_MMDC


def installed_mmdc_version():
    if not shutil.which("mmdc"):
        return None
    try:
        return subprocess.run(["mmdc", "--version"], capture_output=True, text=True, timeout=120).stdout
    except (OSError, subprocess.SubprocessError):
        return None


MMDC = mmdc_command(installed_mmdc_version())


def render(source, workdir):
    (workdir / "in.mmd").write_text(source)
    (workdir / "puppeteer.json").write_text(json.dumps({"args": ["--no-sandbox"]}))
    subprocess.run(MMDC + ["-i", "in.mmd", "-o", "out.svg", "-p", "puppeteer.json", "-q"],
                   cwd=workdir, check=True, capture_output=True, timeout=180)
    return (workdir / "out.svg").read_text()


def node_widths(svg):
    widths = []
    for node in re.findall(r'<g class="node[^"]*".*?</g>\s*(?=<g class="node|</g>\s*</g>\s*</g>)', svg, re.S):
        widths.append(_box_width(node))
    return [w for w in widths if w]


def _box_width(node):
    rect = re.search(r'<rect[^>]*class="[^"]*label-container[^"]*"[^>]*\bwidth="(%s)"' % NUMBER, node)
    if rect:
        return float(rect.group(1))
    polygon = re.search(r'<polygon points="([^"]*)"', node)
    if polygon:
        xs = [float(x) for x in re.findall(NUMBER, polygon.group(1))[::2]]
        return max(xs) - min(xs)
    arc = re.search(r'<path d="M0,[^"]* a(%s)' % NUMBER, node)
    if arc:
        return 2 * float(arc.group(1))
    path = re.search(r'<path d="([^"]*)"', node)
    xs = [float(x) for x in re.findall(NUMBER, path.group(1))[::2]]
    return max(xs) - min(xs)


def smallest_node_at_column_width(svg):
    page = float(re.search(r'viewBox="0 0 (%s)' % NUMBER, svg).group(1))
    return min(node_widths(svg)) * min(1.0, COLUMN / page)


def rendering_available():
    try:
        subprocess.run(MMDC + ["--version"], check=True, capture_output=True, timeout=120)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


class Legibility(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not rendering_available():
            if os.environ.get("INFRA_PARSE_REQUIRE_MMDC") == "1":
                raise AssertionError("mermaid-cli is required and could not be run")
            raise unittest.SkipTest("mermaid-cli is not available")

    def test_every_node_at_least_90px(self):
        for name in ("app-a", "app-b"):
            diagrams = blocks(emitted(name))
            self.assertTrue(diagrams, name)
            for number, source in enumerate(diagrams):
                with self.subTest(fixture=name, diagram=number), tempfile.TemporaryDirectory() as tmp:
                    svg = render(source, Path(tmp))
                    self.assertGreaterEqual(smallest_node_at_column_width(svg), MINIMUM)


class Renderer(unittest.TestCase):
    def test_only_mermaid_cli_11_runs_from_the_path(self):
        self.assertEqual(["mmdc"], mmdc_command("11.4.2\n"))
        self.assertEqual(NPX_MMDC, mmdc_command("10.9.1\n"))
        self.assertEqual(NPX_MMDC, mmdc_command(None))


class Fit(unittest.TestCase):
    def test_a_short_chain_stays_left_to_right(self):
        chain = Diagram((Box("a", "build"), Box("b", "deploy")), (Link("a", "b", "then"),))
        self.assertEqual(["LR"], [d.direction for d in chain.fit()])

    def test_a_long_chain_turns_top_to_bottom(self):
        names = ["workflow-number-%d.yml" % n for n in range(8)]
        chain = Diagram(tuple(Box("n%d" % i, name) for i, name in enumerate(names)),
                        tuple(Link("n%d" % i, "n%d" % (i + 1), "then") for i in range(7)))
        self.assertEqual(["TB"], [d.direction for d in chain.fit()])

    def test_guards_move_to_a_second_diagram_when_turning_is_not_enough(self):
        wide = Diagram(
            (Box("r", "root"), Box("s1", "a sibling box with a long name"), Box("s2", "another sibling with a long name"),
             Box("t", "target"), Box("g", "DeployPolicy freeze", "hexagon", guard=True)),
            (Link("r", "s1"), Link("r", "s2"), Link("s1", "t"), Link("g", "t", "blocks 06:00–23:00", dotted=True)),
        )
        main, guards = wide.fit()
        self.assertEqual({"r", "s1", "s2", "t"}, {b.id for b in main.boxes})
        self.assertEqual({"g", "t"}, {b.id for b in guards.boxes})


if __name__ == "__main__":
    unittest.main()
