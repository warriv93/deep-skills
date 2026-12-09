#!/usr/bin/env python3
"""Start services, wait until each answers, run a command, and always stop what was started.

  with-services.py [--state DIR] SERVICE... -- CMD [ARG...]   run: up, CMD, always down; exit = CMD's code
  with-services.py  --state DIR  SERVICE... up                up and leave running
  with-services.py  --state DIR down                          stop what DIR records
  with-services.py  --state DIR status                        one line per recorded service

  SERVICE = --service NAME --cmd SHELL --ready URL|tcp:PORT
            [--cwd DIR] [--env K=V]... [--timeout SECONDS (default 120)]
            [--label K=V] [--fail-on REGEX] [--stop SHELL]

Lines: REUSED <name> <ready> | STARTED <name> <ready> <n>s | FAILED <name> <reason> (log <path>)
       | STOPPED <name> | WARN <text> | UP|DOWN <name> <ready> started|reused
Exit: CMD's code; 1 on a boot failure; 2 on a usage error; 130/143 on SIGINT/SIGTERM.
"""
import json
import os
import re
import shutil
import signal
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

POLL_SECONDS = 1
STOP_GRACE_SECONDS = 10
LOCAL_HOSTS = ("localhost", "127.0.0.1")
MODES = ("up", "down", "status")


@dataclass
class Service:
    name: str
    cmd: str = ""
    ready: str = ""
    cwd: Optional[str] = None
    env: Dict[str, str] = field(default_factory=dict)
    timeout: float = 120
    label: Optional[str] = None
    fail_on: Optional[str] = None
    stop: Optional[str] = None


class Usage(Exception):
    pass


class BootFailed(Exception):
    pass


class Interrupted(Exception):
    def __init__(self, signum):
        super().__init__(signum)
        self.code = 128 + signum


def emit(line):
    print(line, flush=True)


def key_value(text, option):
    if "=" not in text:
        raise Usage(f"{option} wants K=V, got {text!r}")
    return text.split("=", 1)


def parse(argv):
    services, state, mode, cmd = [], None, "run", []
    args = list(argv)
    while args:
        arg = args.pop(0)
        if arg == "--":
            cmd = args
            break
        if arg in MODES and not args:
            mode = arg
            break
        if not args:
            raise Usage(f"{arg} needs a value")
        value = args.pop(0)
        if arg == "--state":
            state = value
        elif arg == "--service":
            services.append(Service(value))
        elif not services:
            raise Usage(f"{arg} comes before any --service")
        elif arg == "--cmd":
            services[-1].cmd = value
        elif arg == "--ready":
            services[-1].ready = value
        elif arg == "--cwd":
            services[-1].cwd = value
        elif arg == "--env":
            k, v = key_value(value, arg)
            services[-1].env[k] = v
        elif arg == "--timeout":
            services[-1].timeout = float(value)
        elif arg == "--label":
            key_value(value, arg)
            services[-1].label = value
        elif arg == "--fail-on":
            services[-1].fail_on = value
        elif arg == "--stop":
            services[-1].stop = value
        else:
            raise Usage(f"unknown option {arg}")
    if mode in MODES and not state:
        raise Usage(f"{mode} needs --state DIR")
    if mode == "run" and not cmd:
        raise Usage("give a command after --, or up, down or status")
    if mode in ("run", "up") and not services:
        raise Usage("name at least one --service")
    for s in services:
        if not s.cmd or not s.ready:
            raise Usage(f"service {s.name} needs --cmd and --ready")
    return services, mode, cmd, state


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _endpoint(ready_spec):
    if ready_spec.startswith("tcp:"):
        return "localhost", int(ready_spec[4:])
    url = urllib.parse.urlparse(ready_spec)
    return url.hostname, url.port or (443 if url.scheme == "https" else 80)


def _listening(host, port):
    try:
        with socket.create_connection((host, port), timeout=2):
            return True
    except OSError:
        return False


def ready(service):
    if service.ready.startswith("tcp:"):
        return _listening(*_endpoint(service.ready))
    handlers = [urllib.request.ProxyHandler({}), _NoRedirect()]
    if urllib.parse.urlparse(service.ready).hostname in LOCAL_HOSTS:
        handlers.append(urllib.request.HTTPSHandler(context=ssl._create_unverified_context()))
    try:
        urllib.request.build_opener(*handlers).open(service.ready, timeout=2).close()
        return True
    except urllib.error.HTTPError as e:
        return e.code < 500
    except (OSError, ValueError):
        return False


class Docker:
    def __init__(self):
        self.warned = False

    def _call(self, *args):
        if shutil.which("docker"):
            try:
                result = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=20)
                if result.returncode == 0:
                    return result.stdout.split()
            except (OSError, subprocess.TimeoutExpired):
                pass
        if not self.warned:
            self.warned = True
            emit("WARN docker is absent or not answering; containers are not tracked or removed")
        return None

    def running(self):
        return self._call("ps", "-q", "--no-trunc")

    def labelled(self, label):
        return self._call("ps", "-aq", "--filter", f"label={label}")

    def remove(self, ids):
        if ids:
            self._call("rm", "-f", *ids)


def _group_gone(pgid, proc):
    if proc is not None:
        proc.poll()
    else:
        try:
            os.waitpid(pgid, os.WNOHANG)
        except ChildProcessError:
            pass
    try:
        os.killpg(pgid, 0)
        return False
    except ProcessLookupError:
        return True
    except PermissionError:
        return False


def _wait_gone(pgid, proc, seconds):
    end = time.monotonic() + seconds
    while not _group_gone(pgid, proc):
        if time.monotonic() >= end:
            return False
        time.sleep(0.1)
    return True


def _kill_group(pgid, proc):
    try:
        os.killpg(pgid, signal.SIGTERM)
    except ProcessLookupError:
        return
    if not _wait_gone(pgid, proc, STOP_GRACE_SECONDS):
        try:
            os.killpg(pgid, signal.SIGKILL)
        except ProcessLookupError:
            return
        _wait_gone(pgid, proc, 5)


class Stack:
    def __init__(self, state):
        self.state = Path(state)
        self.state.mkdir(parents=True, exist_ok=True)
        self.file = self.state / "services.json"
        self.entries = json.loads(self.file.read_text()) if self.file.exists() else []
        self.procs = {}
        self.docker = Docker()

    def _save(self):
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.entries, indent=1))
        os.replace(tmp, self.file)

    def _log(self, name):
        return self.state / f"{name}.log"

    def up(self, services):
        for service in services:
            self._up(service)

    def _up(self, s):
        entry = {"name": s.name, "ready": s.ready, "pgid": None, "reused": False, "stop": s.stop,
                 "label": s.label, "containers": [], "cwd": s.cwd, "env": s.env}
        if ready(s):
            entry["reused"] = True
            self.entries.append(entry)
            self._save()
            emit(f"REUSED {s.name} {s.ready}")
            return
        host, port = _endpoint(s.ready)
        if _listening(host, port):
            raise BootFailed(f"FAILED {s.name} port {port} is taken by something else")
        before = None if s.label else self.docker.running()
        log = self._log(s.name)
        with open(log, "wb") as out:
            try:
                proc = subprocess.Popen(s.cmd, shell=True, cwd=s.cwd, env={**os.environ, **s.env},
                                        stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                                        start_new_session=True)
            except OSError as e:
                raise BootFailed(f"FAILED {s.name} could not start: {e.strerror} (log {log})")
        self.procs[s.name] = proc
        entry["pgid"] = proc.pid
        self.entries.append(entry)
        self._save()
        started = time.monotonic()
        while True:
            reason = self._boot_problem(s, proc, log)
            if reason is None and ready(s):
                break
            elapsed = time.monotonic() - started
            if reason is None and elapsed >= s.timeout:
                reason = f"timed out after {int(s.timeout)}s"
            if reason:
                self._record_containers(entry, before)
                raise BootFailed(f"FAILED {s.name} {reason} (log {log})")
            time.sleep(POLL_SECONDS)
        self._record_containers(entry, before)
        emit(f"STARTED {s.name} {s.ready} {int(time.monotonic() - started)}s")

    def _boot_problem(self, s, proc, log):
        if s.fail_on:
            match = re.search(s.fail_on, log.read_text(errors="replace"), re.M)
            if match:
                return f"log matched {match.group(0)!r}"
        code = proc.poll()
        if code is not None and (code != 0 or not s.stop):
            return f"exited with code {code} before it was ready"
        return None

    def _record_containers(self, entry, before):
        if before is None:
            return
        after = self.docker.running()
        if after is not None:
            entry["containers"] = sorted(set(after) - set(before))
            self._save()

    def down(self):
        for entry in reversed(self.entries):
            if not entry["reused"]:
                self._stop(entry)
        self.entries = []
        if self.file.exists():
            self.file.unlink()

    def _stop(self, entry):
        if entry["stop"]:
            subprocess.run(entry["stop"], shell=True, cwd=entry.get("cwd"),
                           env={**os.environ, **(entry.get("env") or {})},
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            proc = self.procs.get(entry["name"])
            if proc is not None:
                proc.poll()
        elif entry["pgid"]:
            _kill_group(entry["pgid"], self.procs.get(entry["name"]))
        if entry["label"]:
            self.docker.remove(self.docker.labelled(entry["label"]))
        else:
            self.docker.remove(entry["containers"])
        emit(f"STOPPED {entry['name']}")

    def status(self):
        for entry in self.entries:
            probe = Service(entry["name"], ready=entry["ready"])
            emit(f"{'UP' if ready(probe) else 'DOWN'} {entry['name']} {entry['ready']} "
                 f"{'reused' if entry['reused'] else 'started'}")


def _raise_interrupted(signum, frame):
    raise Interrupted(signum)


def _ignore_signals():
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, signal.SIG_IGN)


def _end(proc):
    if proc is None or proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def _run_command(cmd):
    try:
        child = subprocess.Popen(cmd)
    except FileNotFoundError:
        print(f"with-services.py: command not found: {cmd[0]}", file=sys.stderr)
        return 127
    try:
        code = child.wait()
    except BaseException:
        _end(child)
        raise
    return 128 - code if code < 0 else code


def run(services, cmd, state):
    stack = Stack(state or tempfile.mkdtemp(prefix="with-services-"))
    try:
        stack.up(services)
        return _run_command(cmd)
    except BootFailed as e:
        emit(str(e))
        return 1
    except Interrupted as e:
        return e.code
    finally:
        _ignore_signals()
        stack.down()


def up(services, state):
    stack = Stack(state)
    try:
        stack.up(services)
        return 0
    except BootFailed as e:
        emit(str(e))
        code = 1
    except Interrupted as e:
        code = e.code
    _ignore_signals()
    stack.down()
    return code


def main(argv):
    try:
        services, mode, cmd, state = parse(argv)
    except (Usage, ValueError) as e:
        print(f"with-services.py: {e}", file=sys.stderr)
        return 2
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, _raise_interrupted)
    if mode == "run":
        return run(services, cmd, state)
    if mode == "up":
        return up(services, state)
    if mode == "down":
        _ignore_signals()
        Stack(state).down()
    else:
        Stack(state).status()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
