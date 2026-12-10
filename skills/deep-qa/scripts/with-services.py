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
Exit: CMD's code; 1 on a boot failure; 2 on a usage error; 129/130/143 on SIGHUP/SIGINT/SIGTERM.
"""
import fcntl
import http.client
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
import uuid
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

POLL_SECONDS = 1
STOP_GRACE_SECONDS = 10
STOP_COMMAND_SECONDS = 300
HANDLED_SIGNALS = (signal.SIGHUP, signal.SIGINT, signal.SIGTERM)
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
            try:
                re.compile(value)
            except re.error as e:
                raise Usage(f"--fail-on {value!r} is not a regex: {e}")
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
        if not _valid_ready(s.ready):
            raise Usage(f"service {s.name}: --ready wants tcp:PORT or an http(s) URL, got {s.ready!r}")
    return services, mode, cmd, state


def _valid_ready(spec):
    if spec.startswith("tcp:"):
        return spec[4:].isdigit()
    url = urllib.parse.urlparse(spec)
    return url.scheme in ("http", "https") and bool(url.hostname)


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
    except (OSError, ValueError, http.client.HTTPException):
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
        if not _wait_gone(pgid, proc, STOP_GRACE_SECONDS):
            os.killpg(pgid, signal.SIGKILL)
            _wait_gone(pgid, proc, 5)
    except ProcessLookupError:
        pass


def _started_at(pid):
    try:
        result = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True)
    except OSError:
        return None
    return result.stdout.strip() or None


def _recycled(entry):
    recorded = entry.get("started_at")
    now = _started_at(entry["pgid"])
    return bool(recorded and now and now != recorded)


def _unblock_signals():
    signal.pthread_sigmask(signal.SIG_UNBLOCK, HANDLED_SIGNALS)


def _default_signals():
    for sig in HANDLED_SIGNALS:
        signal.signal(sig, signal.SIG_DFL)


class Stack:
    def __init__(self, state):
        self.state = Path(state)
        self.state.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = self.state.stat()
        if info.st_uid != os.getuid() or info.st_mode & 0o022:
            raise Usage(f"state dir {self.state} must be yours and writable only by you")
        self.file = self.state / "services.json"
        self.owner = uuid.uuid4().hex
        self.entries = []
        self.procs = {}
        self.docker = Docker()

    def _locked(self, change):
        with open(self.state / "services.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            entries = json.loads(self.file.read_text()) if self.file.exists() else []
            entries = change(entries)
            if entries:
                tmp = self.file.with_suffix(".tmp")
                fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, "w") as out:
                    json.dump(entries, out, indent=1)
                os.replace(tmp, self.file)
            elif self.file.exists():
                self.file.unlink()
            return entries

    def _save(self):
        self._locked(lambda entries: [e for e in entries if e.get("owner") != self.owner] + self.entries)

    def recorded(self):
        return self._locked(lambda entries: entries)

    def _log(self, name):
        return self.state / f"{name}.log"

    def up(self, services):
        for service in services:
            self._up(service)

    def _up(self, s):
        entry = {"name": s.name, "ready": s.ready, "pgid": None, "reused": False, "stop": s.stop,
                 "label": s.label, "containers": [], "cwd": s.cwd, "env": s.env, "owner": self.owner}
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
        signal.pthread_sigmask(signal.SIG_BLOCK, HANDLED_SIGNALS)
        try:
            with open(log, "wb") as out:
                try:
                    proc = subprocess.Popen(s.cmd, shell=True, cwd=s.cwd, env={**os.environ, **s.env},
                                            stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                                            start_new_session=True, preexec_fn=_unblock_signals)
                except OSError as e:
                    raise BootFailed(f"FAILED {s.name} could not start: {e.strerror} (log {log})")
            self.procs[s.name] = proc
            entry["pgid"] = proc.pid
            entry["started_at"] = _started_at(proc.pid)
            self.entries.append(entry)
            self._save()
        finally:
            signal.pthread_sigmask(signal.SIG_UNBLOCK, HANDLED_SIGNALS)
        started = time.monotonic()
        try:
            self._wait_ready(s, proc, log, started)
        finally:
            self._record_containers(entry, before)
        emit(f"STARTED {s.name} {s.ready} {int(time.monotonic() - started)}s")

    def _wait_ready(self, s, proc, log, started):
        while True:
            reason = self._boot_problem(s, proc, log)
            if reason is None and ready(s):
                return
            if reason is None and time.monotonic() - started >= s.timeout:
                reason = f"timed out after {int(s.timeout)}s"
            if reason:
                raise BootFailed(f"FAILED {s.name} {reason} (log {log})")
            time.sleep(POLL_SECONDS)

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

    def down_own(self):
        self._stop_all(self.entries)
        self.entries = []
        self._save()

    def down(self):
        taken = []
        self._locked(lambda entries: taken.extend(entries) or [])
        self._stop_all(taken)

    def _stop_all(self, entries):
        for entry in reversed(entries):
            if entry["reused"]:
                continue
            try:
                self._stop(entry)
            except OSError as e:
                emit(f"WARN {entry['name']} could not be stopped: {e}")

    def _stop(self, entry):
        proc = self.procs.get(entry["name"])
        if entry["stop"]:
            self._run_stop_command(entry)
        pgid = entry["pgid"]
        if pgid and not _group_gone(pgid, proc):
            if proc is None and _recycled(entry):
                emit(f"WARN {entry['name']} process {pgid} is no longer the one started; left alone")
            else:
                _kill_group(pgid, proc)
        if entry["label"]:
            self.docker.remove(self.docker.labelled(entry["label"]))
        else:
            self.docker.remove(entry["containers"])
        emit(f"STOPPED {entry['name']}")

    def _run_stop_command(self, entry):
        try:
            code = subprocess.run(entry["stop"], shell=True, cwd=entry.get("cwd"),
                                  env={**os.environ, **(entry.get("env") or {})}, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  preexec_fn=_default_signals, timeout=STOP_COMMAND_SECONDS).returncode
        except subprocess.TimeoutExpired:
            emit(f"WARN {entry['name']} stop command timed out after {STOP_COMMAND_SECONDS}s")
            return
        except OSError as e:
            emit(f"WARN {entry['name']} stop command could not run: {e}")
            return
        if code != 0:
            emit(f"WARN {entry['name']} stop command exited with code {code}")

    def status(self):
        for entry in self.recorded():
            probe = Service(entry["name"], ready=entry["ready"])
            emit(f"{'UP' if ready(probe) else 'DOWN'} {entry['name']} {entry['ready']} "
                 f"{'reused' if entry['reused'] else 'started'}")


def _raise_interrupted(signum, frame):
    raise Interrupted(signum)


def _ignore_signals():
    for sig in HANDLED_SIGNALS:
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


def run(services, cmd, stack):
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
        stack.down_own()


def up(services, stack):
    booted = False
    try:
        stack.up(services)
        booted = True
        return 0
    except BootFailed as e:
        emit(str(e))
        return 1
    except Interrupted as e:
        return e.code
    finally:
        if not booted:
            _ignore_signals()
            stack.down_own()


def main(argv):
    try:
        services, mode, cmd, state = parse(argv)
        stack = Stack(state or tempfile.mkdtemp(prefix="with-services-"))
    except (Usage, ValueError) as e:
        print(f"with-services.py: {e}", file=sys.stderr)
        return 2
    for sig in HANDLED_SIGNALS:
        signal.signal(sig, _raise_interrupted)
    if mode == "run":
        return run(services, cmd, stack)
    if mode == "up":
        return up(services, stack)
    if mode == "down":
        _ignore_signals()
        stack.down()
    else:
        stack.status()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
