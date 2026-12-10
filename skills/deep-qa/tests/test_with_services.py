import http.server
import json
import os
import re
import shlex
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "with-services.py"
PY = shlex.quote(sys.executable)
SLEEP = "/bin/sleep"

LINE = re.compile(
    r"^(REUSED \S+ \S+"
    r"|STARTED \S+ \S+ \d+s"
    r"|FAILED \S+ .+ \(log \S+\)"
    r"|FAILED \S+ port \d+ is taken by something else"
    r"|STOPPED \S+"
    r"|WARN .+"
    r"|(UP|DOWN) \S+ \S+ (started|reused))$")

FAKE_DOCKER = """#!/bin/sh
echo "$*" >> "$FAKE_DOCKER_LOG"
[ -n "$FAKE_DOCKER_FAIL" ] && exit 1
case "$1" in ps) cat "$FAKE_DOCKER_PS" 2>/dev/null ;; esac
exit 0
"""


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def answers(url):
    try:
        urllib.request.urlopen(url, timeout=1)
        return True
    except urllib.error.HTTPError:
        return True
    except OSError:
        return False


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


def group_alive(pgid):
    try:
        os.killpg(pgid, 0)
        return True
    except ProcessLookupError:
        return False


def eventually(check, seconds=5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.1)
    return check()


class WithServicesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        docker = self.bin / "docker"
        docker.write_text(FAKE_DOCKER)
        docker.chmod(0o755)
        self.docker_log = self.tmp / "docker.log"
        self.docker_ps = self.tmp / "docker.ps"
        self.docker_ps.write_text("")
        self.env = dict(os.environ, PATH=f"{self.bin}{os.pathsep}{os.environ['PATH']}",
                        FAKE_DOCKER_LOG=str(self.docker_log), FAKE_DOCKER_PS=str(self.docker_ps))
        self.state = self.tmp / "state"
        self.leftovers = []

    def tearDown(self):
        for proc in self.leftovers:
            if proc.poll() is None:
                proc.kill()
            proc.communicate()
        subprocess.run([sys.executable, str(SCRIPT), "--state", str(self.state), "down"],
                       env=self.env, capture_output=True)

    def http_service(self, name, port=None, before=""):
        port = port or free_port()
        url = f"http://127.0.0.1:{port}/"
        pidfile = self.tmp / f"{name}.pgid"
        cmd = f"echo $$ > {pidfile}; {before}exec {PY} -m http.server {port} --bind 127.0.0.1"
        return ["--service", name, "--cmd", cmd, "--ready", url, "--timeout", "15"], url, pidfile

    def run_engine(self, *args, env=None):
        result = subprocess.run([sys.executable, str(SCRIPT), *args], env=env or self.env,
                                capture_output=True, text=True, timeout=60)
        return result.returncode, result.stdout.splitlines(), result.stderr

    def spawn(self, *args):
        proc = subprocess.Popen([sys.executable, str(SCRIPT), *args], env=self.env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.leftovers.append(proc)
        return proc

    def assertGrammar(self, lines):
        for line in lines:
            self.assertRegex(line, LINE)

    def background_server(self, handler=None):
        handler = handler or Quiet
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_address[1]

    def test_run_starts_each_service_in_order_runs_the_command_and_stops_in_reverse(self):
        a, a_url, a_pgid = self.http_service("a")
        probe = f"{PY} -c 'import urllib.request; urllib.request.urlopen(\"{a_url}\")' && "
        b, b_url, b_pgid = self.http_service("b", before=probe)

        code, lines, _ = self.run_engine(*a, *b, "--", "sh", "-c", "exit 3")

        self.assertEqual(3, code)
        self.assertGrammar(lines)
        events = [l for l in lines if not l.startswith("WARN")]
        self.assertRegex(events[0], rf"^STARTED a {re.escape(a_url)} \d+s$")
        self.assertRegex(events[1], rf"^STARTED b {re.escape(b_url)} \d+s$")
        self.assertEqual(["STOPPED b", "STOPPED a"], events[2:])
        for pgid in (a_pgid, b_pgid):
            self.assertTrue(eventually(lambda: not group_alive(int(pgid.read_text())), 2))
        self.assertFalse(answers(a_url) or answers(b_url))

    def test_a_service_already_answering_is_reused_and_left_running(self):
        port = self.background_server()
        a, url, pgid = self.http_service("a", port)

        code, lines, _ = self.run_engine(*a, "--", "true")

        self.assertEqual(0, code)
        self.assertGrammar(lines)
        self.assertIn(f"REUSED a {url}", lines)
        self.assertFalse([l for l in lines if l.startswith(("STARTED", "STOPPED"))])
        self.assertFalse(pgid.exists())
        self.assertTrue(answers(url))

    def test_a_port_held_by_something_that_does_not_answer_http_fails_without_running_the_command(self):
        port = free_port()
        holder = socket.socket()
        holder.bind(("127.0.0.1", port))
        holder.listen()
        self.addCleanup(holder.close)
        a, _, pgid = self.http_service("a", port)
        marker = self.tmp / "ran"

        code, lines, _ = self.run_engine(*a, "--", "touch", str(marker))

        self.assertEqual(1, code)
        self.assertGrammar(lines)
        self.assertIn(f"FAILED a port {port} is taken by something else", lines)
        self.assertFalse(marker.exists())
        self.assertFalse(pgid.exists())

    def test_a_port_answering_5xx_counts_as_taken(self):
        class Broken(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(503)
                self.end_headers()

            def log_message(self, *args):
                pass

        port = self.background_server(Broken)
        a, _, _ = self.http_service("a", port)

        code, lines, _ = self.run_engine(*a, "--", "true")

        self.assertEqual(1, code)
        self.assertIn(f"FAILED a port {port} is taken by something else", lines)

    def test_a_port_held_by_something_that_does_not_speak_http_counts_as_taken(self):
        port = free_port()
        holder = socket.socket()
        holder.bind(("127.0.0.1", port))
        holder.listen()
        self.addCleanup(holder.close)

        def answer_garbage():
            while True:
                try:
                    conn, _ = holder.accept()
                except OSError:
                    return
                conn.sendall(b"hello\r\n\r\n")
                conn.close()

        threading.Thread(target=answer_garbage, daemon=True).start()
        a, _, _ = self.http_service("a", port)

        code, lines, err = self.run_engine(*a, "--", "true")

        self.assertEqual(1, code)
        self.assertNotIn("Traceback", err)
        self.assertIn(f"FAILED a port {port} is taken by something else", lines)

    def assertBootFailure(self, service, reason):
        a, _, a_pgid = self.http_service("a")
        marker = self.tmp / "ran"

        code, lines, _ = self.run_engine("--state", str(self.state), *a, *service, "--", "touch", str(marker))

        self.assertEqual(1, code)
        self.assertGrammar(lines)
        failed = [l for l in lines if l.startswith("FAILED")]
        self.assertEqual(1, len(failed))
        self.assertRegex(failed[0], rf"^FAILED b .*{reason}.* \(log {re.escape(str(self.state))}/b\.log\)$")
        self.assertFalse(marker.exists())
        self.assertIn("STOPPED a", lines)
        self.assertTrue(eventually(lambda: not group_alive(int(a_pgid.read_text())), 2))

    def test_a_service_that_never_becomes_ready_times_out(self):
        self.assertBootFailure(["--service", "b", "--cmd", f"{SLEEP} 100", "--ready", f"tcp:{free_port()}",
                                "--timeout", "2"], "timed out")

    def test_a_service_that_exits_before_ready_fails(self):
        self.assertBootFailure(["--service", "b", "--cmd", "exit 4", "--ready", f"tcp:{free_port()}"], "exited")

    def test_a_log_line_matching_fail_on_fails(self):
        self.assertBootFailure(["--service", "b", "--cmd", f"echo 'fatal: BOOM'; {SLEEP} 100",
                                "--ready", f"tcp:{free_port()}", "--fail-on", "fatal: .*"], "matched")

    def assertSignalTearsDown(self, sig, during_cmd):
        if during_cmd:
            a, url, pgid = self.http_service("a")
        else:
            a, url, pgid = self.http_service("a", before=f"{SLEEP} 30; ")
        proc = self.spawn("--state", str(self.state), *a, "--", SLEEP, "30")
        if during_cmd:
            self.assertTrue(eventually(lambda: answers(url), 15))
            time.sleep(0.5)
        else:
            self.assertTrue(eventually(lambda: pgid.exists() and (self.state / "services.json").exists(), 10))
        proc.send_signal(sig)
        out, _ = proc.communicate(timeout=20)
        lines = out.splitlines()

        self.assertEqual(128 + sig, proc.returncode)
        self.assertGrammar(lines)
        self.assertEqual("STOPPED a", lines[-1])
        self.assertTrue(eventually(lambda: not group_alive(int(pgid.read_text())), 2))

    def test_sigint_during_the_command_stops_services(self):
        self.assertSignalTearsDown(signal.SIGINT, during_cmd=True)

    def test_sigterm_during_the_command_stops_services(self):
        self.assertSignalTearsDown(signal.SIGTERM, during_cmd=True)

    def test_sigint_during_the_wait_stops_services(self):
        self.assertSignalTearsDown(signal.SIGINT, during_cmd=False)

    def test_sigterm_during_the_wait_stops_services(self):
        self.assertSignalTearsDown(signal.SIGTERM, during_cmd=False)

    def test_sighup_during_the_command_stops_services(self):
        self.assertSignalTearsDown(signal.SIGHUP, during_cmd=True)

    def test_stop_sends_term_that_the_service_can_handle(self):
        port = free_port()
        url = f"http://127.0.0.1:{port}/"
        marker = self.tmp / "got-term"
        cmd = f"trap 'touch {marker}; exit 0' TERM; {PY} -m http.server {port} --bind 127.0.0.1 & wait"

        code, lines, _ = self.run_engine("--service", "a", "--cmd", cmd, "--ready", url, "--", "true")

        self.assertEqual(0, code)
        self.assertIn("STOPPED a", lines)
        self.assertTrue(marker.exists())

    def test_stop_kills_a_grandchild_that_ignores_term(self):
        grandchild = self.tmp / "grandchild.pid"
        spawn = f"sh -c 'trap \"\" TERM; echo $$ > {grandchild}; while :; do {SLEEP} 1; done' & "
        a, _, _ = self.http_service("a", before=spawn)

        code, lines, _ = self.run_engine(*a, "--", "true")

        self.assertEqual(0, code)
        self.assertIn("STOPPED a", lines)
        self.assertTrue(eventually(lambda: not alive(int(grandchild.read_text())), 3))

    def test_one_shot_service_is_stopped_with_its_stop_command(self):
        port = free_port()
        url = f"http://127.0.0.1:{port}/"
        pidfile = self.tmp / "server.pid"
        stopped = self.tmp / "stopped"
        start = f"{PY} -m http.server {port} --bind 127.0.0.1 >/dev/null 2>&1 & echo $! > {pidfile}"
        stop = f"touch {stopped}; kill $(cat {pidfile})"

        code, lines, _ = self.run_engine("--service", "a", "--cmd", start, "--ready", url, "--stop", stop,
                                         "--", "true")

        self.assertEqual(0, code)
        self.assertGrammar(lines)
        self.assertRegex(lines[0], rf"^STARTED a {re.escape(url)} \d+s$")
        self.assertIn("STOPPED a", lines)
        self.assertTrue(stopped.exists())
        self.assertTrue(eventually(lambda: not answers(url), 3))

    def test_a_one_shot_service_still_running_after_its_stop_command_is_killed(self):
        a, url, pgid = self.http_service("a")

        code, lines, _ = self.run_engine(*a, "--stop", "true", "--", "true")

        self.assertEqual(0, code)
        self.assertIn("STOPPED a", lines)
        self.assertTrue(eventually(lambda: not group_alive(int(pgid.read_text())), 2))
        self.assertFalse(answers(url))

    def test_down_goes_on_past_a_stop_command_that_cannot_run(self):
        a, a_url, _ = self.http_service("a")
        gone = self.tmp / "gone"
        gone.mkdir()
        b, b_url, _ = self.http_service("b")
        self.run_engine("--state", str(self.state), *a, *b, "--cwd", str(gone), "--stop", "true", "up")
        gone.rmdir()

        code, lines, _ = self.run_engine("--state", str(self.state), "down")

        self.assertEqual(0, code)
        self.assertGrammar(lines)
        self.assertIn("STOPPED a", lines)
        self.assertFalse(answers(a_url) or answers(b_url))

    def test_down_leaves_alone_a_recorded_process_group_that_is_no_longer_the_one_started(self):
        stranger = subprocess.Popen([SLEEP, "30"], start_new_session=True)
        self.leftovers.append(stranger)
        self.state.mkdir(mode=0o700)
        (self.state / "services.json").write_text(json.dumps([
            {"name": "a", "ready": "tcp:1", "pgid": stranger.pid, "reused": False, "stop": None,
             "label": None, "containers": [], "started_at": "Thu Jan  1 00:00:00 1970"}]))

        code, lines, _ = self.run_engine("--state", str(self.state), "down")

        self.assertEqual(0, code)
        self.assertTrue([l for l in lines if l.startswith("WARN a ")])
        self.assertIsNone(stranger.poll())

    def test_a_run_sharing_state_with_an_earlier_up_stops_only_what_it_started(self):
        a, a_url, _ = self.http_service("a")
        b, b_url, _ = self.http_service("b")
        self.run_engine("--state", str(self.state), *a, "up")

        code, lines, _ = self.run_engine("--state", str(self.state), *b, "--", "true")

        self.assertEqual(0, code)
        self.assertEqual(["STOPPED b"], [l for l in lines if l.startswith("STOPPED")])
        self.assertTrue(answers(a_url))
        self.assertFalse(answers(b_url))
        code, lines, _ = self.run_engine("--state", str(self.state), "status")
        self.assertEqual([f"UP a {a_url} started"], lines)

    def test_containers_with_the_label_are_removed(self):
        self.docker_ps.write_text("c1\nc2\n")
        a, _, _ = self.http_service("a")

        code, lines, _ = self.run_engine(*a, "--label", "stack=qa", "--", "true")

        self.assertEqual(0, code)
        log = self.docker_log.read_text().splitlines()
        self.assertIn("ps -aq --filter label=stack=qa", log)
        self.assertIn("rm -f c1 c2", log)
        self.assertIn("STOPPED a", lines)

    def test_containers_that_appeared_during_start_are_removed(self):
        self.docker_ps.write_text("old\n")
        a, _, _ = self.http_service("a", before=f"echo new >> {self.docker_ps}; ")

        code, _, _ = self.run_engine(*a, "--", "true")

        self.assertEqual(0, code)
        removals = [l for l in self.docker_log.read_text().splitlines() if l.startswith("rm")]
        self.assertEqual(["rm -f new"], removals)

    def test_without_docker_it_warns_and_still_stops_processes(self):
        a, url, pgid = self.http_service("a")
        empty = self.tmp / "empty"
        empty.mkdir()

        code, lines, _ = self.run_engine(*a, "--label", "stack=qa", "--", "/usr/bin/true",
                                         env=dict(self.env, PATH=str(empty)))

        self.assertEqual(0, code)
        self.assertGrammar(lines)
        self.assertTrue([l for l in lines if l.startswith("WARN")])
        self.assertIn("STOPPED a", lines)
        self.assertFalse(answers(url))

    def test_docker_not_answering_warns(self):
        a, _, _ = self.http_service("a")

        code, lines, _ = self.run_engine(*a, "--", "true", env=dict(self.env, FAKE_DOCKER_FAIL="1"))

        self.assertEqual(0, code)
        self.assertTrue([l for l in lines if l.startswith("WARN")])
        self.assertIn("STOPPED a", lines)

    def test_up_status_and_down_across_invocations(self):
        a, url, pgid = self.http_service("a")
        port = self.background_server()
        reused_url = f"http://127.0.0.1:{port}/"
        b = ["--service", "b", "--cmd", "true", "--ready", reused_url]

        code, lines, _ = self.run_engine("--state", str(self.state), *a, *b, "up")
        self.assertEqual(0, code)
        self.assertGrammar(lines)
        self.assertTrue(answers(url))

        code, lines, _ = self.run_engine("--state", str(self.state), "status")
        self.assertEqual(0, code)
        self.assertEqual([f"UP a {url} started", f"UP b {reused_url} reused"], lines)

        code, lines, _ = self.run_engine("--state", str(self.state), "down")
        self.assertEqual(0, code)
        self.assertEqual(["STOPPED a"], [l for l in lines if not l.startswith("WARN")])
        self.assertTrue(eventually(lambda: not group_alive(int(pgid.read_text())), 2))
        self.assertTrue(answers(reused_url))

    def test_state_records_each_service(self):
        a, url, pgid = self.http_service("a")

        self.run_engine("--state", str(self.state), *a, "--label", "stack=qa", "up")

        [entry] = json.loads((self.state / "services.json").read_text())
        self.assertEqual({"name": "a", "ready": url, "pgid": int(pgid.read_text()), "reused": False,
                          "stop": None, "label": "stack=qa"},
                         {k: entry[k] for k in ("name", "ready", "pgid", "reused", "stop", "label")})

    def test_a_run_killed_with_sigkill_is_cleaned_up_by_down(self):
        a, url, pgid = self.http_service("a")
        proc = self.spawn("--state", str(self.state), *a, "--", SLEEP, "30")
        self.assertTrue(eventually(lambda: answers(url), 15))
        proc.kill()
        proc.wait()
        self.assertTrue(answers(url))

        code, lines, _ = self.run_engine("--state", str(self.state), "down")

        self.assertEqual(0, code)
        self.assertIn("STOPPED a", lines)
        self.assertTrue(eventually(lambda: not group_alive(int(pgid.read_text())), 2))

    def test_a_command_that_is_not_found_still_stops_services(self):
        a, url, _ = self.http_service("a")

        code, lines, err = self.run_engine(*a, "--", "no-such-command-anywhere")

        self.assertEqual(127, code)
        self.assertIn("no-such-command-anywhere", err)
        self.assertIn("STOPPED a", lines)
        self.assertFalse(answers(url))

    def test_a_bad_fail_on_or_ready_is_a_usage_error(self):
        a, _, pgid = self.http_service("a")
        for bad in (["--fail-on", "("], ["--ready", "tcp:abc"], ["--ready", "localhost:80"]):
            code, _, err = self.run_engine(*a, *bad, "--", "true")
            self.assertEqual(2, code, bad)
            self.assertNotIn("Traceback", err)
        self.assertFalse(pgid.exists())

    def test_a_state_dir_others_can_write_is_refused(self):
        self.state.mkdir()
        self.state.chmod(0o777)

        code, _, err = self.run_engine("--state", str(self.state), "down")

        self.assertEqual(2, code)
        self.assertIn("writable only by you", err)
        self.state.chmod(0o700)

    def test_up_without_state_is_a_usage_error(self):
        a, _, _ = self.http_service("a")

        code, lines, err = self.run_engine(*a, "up")

        self.assertEqual(2, code)
        self.assertIn("--state", err)


if __name__ == "__main__":
    unittest.main()
