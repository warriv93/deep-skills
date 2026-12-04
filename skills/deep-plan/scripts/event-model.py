#!/usr/bin/env python3
"""Render, serve and check a plan's event model.

  event-model.py build <model.json>             writes <model>.html beside it, its notes inlined: BUILT <html>
  event-model.py serve <model.json> [--port N]  serves the page, rebuilt from disk on every load, and saves its
                                                notes to <model>-notes.json: SERVING <url>
  event-model.py check <model.json> <tasks.md>  MISSING slice <id> for a new slice no tasks.md section names in its
                                                `Event model` field, MISSING pin <slice>/spec<n> for a spec case
                                                with no test, UNKNOWN slice <id> for a name the model lacks; exit 1 on any

A model that breaks the schema prints INVALID <what> and exits 1.
"""
import http.server
import json
import os
import re
import sys

TEMPLATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "event-model.html")
NOTES_MAX = 512 * 1024


def notes_path(model):
    return re.sub(r"\.json$", "", model) + "-notes.json"


def html_path(model):
    return re.sub(r"\.json$", "", model) + ".html"


def load(model):
    with open(model) as f:
        m = json.load(f)
    problems = invalid(m)
    if problems:
        for p in problems:
            print(f"INVALID {p}")
        sys.exit(1)
    return m


def invalid(m):
    out = []
    slices = m.get("slices")
    if not isinstance(slices, list) or not slices:
        return ["slices: a non-empty list"]
    lanes = m.get("lanes") or []
    ids = [s.get("id") for s in slices]
    for s in slices:
        sid = s.get("id")
        if not sid or not s.get("title"):
            out.append(f"slice {sid or '?'}: needs id and title")
        if ids.count(sid) > 1:
            out.append(f"slice {sid}: id used twice")
        for key in ("screen", "outcome"):
            box = s.get(key)
            if box and box.get("lane") not in lanes:
                out.append(f"slice {sid} {key}: lane {box.get('lane')!r} is not in lanes")
    for sp in m.get("specs") or []:
        if sp.get("slice") not in ids:
            out.append(f"spec {sp.get('title', '?')}: slice {sp.get('slice')!r} is not a slice id")
    return list(dict.fromkeys(out))


def read_notes(model):
    try:
        with open(notes_path(model)) as f:
            notes = json.load(f)
    except (OSError, ValueError):
        notes = {}
    notes.setdefault("notes", [])
    return notes


def keep_replies(posted, saved):
    """The page posts the notes it loaded plus its edits; a reply the planner wrote since then survives the save."""
    answered = {n.get("id"): n for n in saved["notes"] if n.get("reply")}
    out = [{**n, "reply": answered[n.get("id")]["reply"]} if n.get("id") in answered else n for n in posted["notes"]]
    out += [n for i, n in answered.items() if i not in {x.get("id") for x in out}]
    return {**posted, "notes": out}


def page(model):
    def js(value):
        return json.dumps(value, ensure_ascii=False).replace("</", "<\\/")
    with open(TEMPLATE) as f:
        html = f.read()
    for token, value in (("__MODEL__", load(model)), ("__NOTES__", read_notes(model)),
                         ("__NOTES_FILE__", os.path.basename(notes_path(model)))):
        html = html.replace(token, js(value), 1)
    return html


def build(model):
    out = html_path(model)
    with open(out, "w") as f:
        f.write(page(model))
    print(f"BUILT {out}")


def serve(model, port):
    model = os.path.abspath(model)
    load(model)

    class Handler(http.server.BaseHTTPRequestHandler):
        def send(self, code, kind, body):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path.split("?")[0] not in ("/", "/index.html"):
                return self.send(404, "text/plain", b"not found")
            self.send(200, "text/html; charset=utf-8", page(model).encode())

        def do_POST(self):
            if self.path != "/notes":
                return self.send(404, "text/plain", b"not found")
            size = int(self.headers.get("Content-Length") or 0)
            if not 0 < size <= NOTES_MAX:
                return self.send(413, "text/plain", b"notes too large")
            try:
                notes = json.loads(self.rfile.read(size))
            except ValueError:
                return self.send(400, "text/plain", b"not JSON")
            if not isinstance(notes, dict) or not isinstance(notes.get("notes"), list):
                return self.send(400, "text/plain", b"needs a notes list")
            notes = keep_replies(notes, read_notes(model))
            tmp = notes_path(model) + ".tmp"
            with open(tmp, "w") as f:
                json.dump(notes, f, indent=1, ensure_ascii=False)
                f.write("\n")
            os.replace(tmp, notes_path(model))
            self.send(200, "application/json", b'{"saved": true}')

        def log_message(self, *_):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"SERVING http://127.0.0.1:{server.server_address[1]}/ notes {notes_path(model)}", flush=True)
    server.serve_forever()


def check(model, tasks):
    m = load(model)
    with open(tasks) as f:
        named = {n.strip().strip("`") for line in f for hit in re.findall(r"\*\*Event model(?:\*\*:|:\*\*)\s*(.+)", line)
                 for n in hit.split(",") if n.strip()}
    ids = {s["id"] for s in m["slices"]}
    fresh = {s["id"] for s in m["slices"] if s.get("new")}
    lines = [f"MISSING slice {i}" for i in sorted(fresh - named)]
    lines += [f"UNKNOWN slice {i}" for i in sorted(named - ids)]
    lines += [f"MISSING pin {sp['slice']}/spec{n}" for sp in m.get("specs") or [] if sp["slice"] in fresh
              for n, c in enumerate(sp.get("cases") or [], 1) if not c.get("pin")]
    print("\n".join(lines or ["COVERED"]))
    return 1 if lines else 0


def main(argv):
    if len(argv) >= 2 and argv[0] == "build":
        return build(argv[1])
    if len(argv) >= 2 and argv[0] == "serve":
        return serve(argv[1], int(argv[argv.index("--port") + 1]) if "--port" in argv else 0)
    if len(argv) == 3 and argv[0] == "check":
        return check(argv[1], argv[2])
    sys.exit(__doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
