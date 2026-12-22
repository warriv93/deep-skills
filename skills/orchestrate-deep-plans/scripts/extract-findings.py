#!/usr/bin/env python3
"""Usage: extract-findings.py <agent-output> <dest-dir> [name...]

Writes every `===== BEGIN <path> ===== ... ===== END <path> =====` block found in an agent's
output (a JSONL transcript such as tasks/<id>.output, or plain text) to <dest-dir>/<basename>,
taking the last copy of each block and removing the indent the agent added. With names, only
those files (by basename) and exit 1 if one is missing. Prints `<file> <lines>` per write.
"""
import json, os, re, sys

BLOCK = re.compile(r"===== BEGIN (\S+) =====\n(.*?)\n[ \t]*===== END \1 =====", re.S)


def strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for value in node.values():
            yield from strings(value)
    elif isinstance(node, list):
        for value in node:
            yield from strings(value)


def texts(path):
    with open(path, encoding="utf-8", errors="replace") as handle:
        raw = handle.read()
    found = False
    for line in raw.splitlines():
        if "===== BEGIN" not in line:
            continue
        try:
            record = json.loads(line)
        except ValueError:
            continue
        found = True
        yield from (s for s in strings(record) if "===== BEGIN" in s)
    if not found:
        yield raw


def dedent(body):
    lines = body.split("\n")
    indents = [len(l) - len(l.lstrip(" ")) for l in lines if l.strip()]
    cut = min(indents) if indents else 0
    return "\n".join(l[cut:] for l in lines)


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    source, dest, wanted = sys.argv[1], sys.argv[2], set(sys.argv[3:])
    blocks = {}
    for text in texts(source):
        for name, body in BLOCK.findall(text):
            blocks[os.path.basename(name)] = body
    if wanted:
        blocks = {k: v for k, v in blocks.items() if k in wanted}
    os.makedirs(dest, exist_ok=True)
    for name, body in sorted(blocks.items()):
        body = dedent(body).rstrip() + "\n"
        with open(os.path.join(dest, name), "w") as handle:
            handle.write(body)
        print(name, body.count("\n"))
    missing = wanted - set(blocks)
    if missing or not blocks:
        print("MISSING", " ".join(sorted(missing)) or "no BEGIN/END blocks")
        sys.exit(1)


if __name__ == "__main__":
    main()
