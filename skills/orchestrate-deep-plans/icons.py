#!/usr/bin/env python3
"""Emoji for milestone titles, matched from keywords so an icon pass costs one command.

icons.py [--dir <run dir>]   one `podium batch` line per open milestone whose title has no emoji yet:
                             milestone:<id> title="<emoji> <title>"
                             then `# <id> no match: <title>` and `# <id> skipped: id used twice` on stderr
icons.py --title "<text>"    the emoji for a title being written, or nothing

A title's words decide first, then its summary's; the first group in ICONS with a word that starts one of them wins.
"""
import argparse
import json
import re
import sys
from pathlib import Path

ICONS = [
    ("🐛", "bug regression broken crash fix"),
    ("🔍", "investigate research spike explore"),
    ("👀", "preview"),
    ("🔐", "login sso authent authoriz oauth oidc session privilege permission role access security password"),
    ("⏰", "time schedul timer deadline remind expir calendar recurr"),
    ("💳", "payment invoice billing price refund charge"),
    ("🔔", "push notif alert"),
    ("📱", "apps ios android mobile"),
    ("🔗", "api integration webhook endpoint"),
    ("🧹", "retire remov delet deprecat cleanup"),
    ("🎨", "ui ux restyle style design layout theme"),
    ("🛠", "refactor convention tooling config deploy only"),
    ("🧩", "shared shell component reus"),
    ("🎯", "dynamic target segment"),
    ("👥", "audience user group member team"),
    ("📝", "draft author edit record history audit"),
    ("📊", "report dashboard stats chart analytic export"),
    ("🔘", "button cta call-to-action"),
    ("🗄", "migration table schema database"),
    ("🧪", "test e2e"),
    ("🌍", "translat locale language i18n"),
    ("🚀", "release launch rollout"),
]
DONE = {"done", "dropped", "moved"}
LEADS_WITH_EMOJI = re.compile(r"^[^\w\s\"'(\[]")


def icon(text, research=False):
    if research:
        return "🔍"
    words = re.findall(r"[a-z0-9-]+", (text or "").lower())
    for emoji, keys in ICONS:
        if any(w.startswith(k) for k in keys.split() for w in words):
            return emoji
    return None


def pick(m):
    research = m.get("kind") == "research"
    return icon(m.get("title"), research) or icon(m.get("summary"))


def run_file(start):
    for d in [start, *start.parents]:
        for f in (d / "podium" / "podium.json", d / ".deep-plan" / "podium" / "podium.json"):
            if f.is_file():
                return f
    sys.exit("no podium/podium.json here or above; pass --dir <run dir>")


def milestones(data):
    return [m for E in data.get("epics", []) for m in E.get("milestones", []) or []] or data.get("milestones", [])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dir", type=Path, default=Path.cwd())
    ap.add_argument("--title")
    a = ap.parse_args(argv)
    if a.title is not None:
        print(icon(a.title) or "")
        return
    ms = milestones(json.loads(run_file(a.dir.resolve()).read_text()))
    seen = {}
    for m in ms:
        seen[m.get("id")] = seen.get(m.get("id"), 0) + 1
    for m in ms:
        title = str(m.get("title") or "")
        if m.get("status") in DONE or LEADS_WITH_EMOJI.match(title):
            continue
        if seen[m.get("id")] > 1:
            print(f"# {m.get('id')} skipped: id used twice", file=sys.stderr)
            continue
        e = pick(m)
        if e:
            print(f"milestone:{m['id']} title={json.dumps(f'{e} {title}', ensure_ascii=False)}")
        else:
            print(f"# {m['id']} no match: {title}", file=sys.stderr)


if __name__ == "__main__":
    main()
