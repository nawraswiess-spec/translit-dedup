"""System tests (Unit 7): the installed command-line tool and the review service are run
as separate processes, the way a data officer runs them, and are checked only from the
outside: exit codes, messages on screen, files written, and HTTP responses.
"""

import os
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

import pytest

pytestmark = pytest.mark.system

ENV = {**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"}


def cli(*args, env=None):
    """Run `python -m translit_dedup ...` in a new process."""
    return subprocess.run([sys.executable, "-m", "translit_dedup", *map(str, args)],
                          capture_output=True, text=True, env=env or ENV, timeout=300)


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    out = tmp_path_factory.mktemp("system")
    proc = cli("demo", "--n", "400", "--seed", "9", "--out", out)
    assert proc.returncode == 0, proc.stderr
    return out, proc.stdout


def test_help_lists_only_the_public_commands():
    proc = cli("--help")
    assert proc.returncode == 0
    for command in ("demo", "run", "review", "review-stats", "bench", "calibrate",
                    "verify-log"):
        assert command in proc.stdout
    assert "SUPPRESS" not in proc.stdout and "bench-one" not in proc.stdout


def test_demo_writes_all_outputs_and_reports_metrics(demo):
    out, stdout = demo
    for name in ("matches.csv", "review_queue.csv", "quarantine.csv", "audit_log.jsonl"):
        assert (out / "normalized" / name).is_file()
    assert "auto-match F1" in stdout and "Routing" in stdout


def test_run_on_partner_files_with_ground_truth(demo, tmp_path):
    out, _ = demo
    data = out / "data"
    proc = cli("run", data / "registry_a.csv", data / "registry_b.csv",
               "--out", tmp_path / "run", "--truth", data / "truth.csv")
    assert proc.returncode == 0, proc.stderr
    assert "Evaluation" in proc.stdout and "blocking recall" in proc.stdout


def test_verify_log_passes_then_detects_tampering(demo, tmp_path):
    out, _ = demo
    log = out / "normalized" / "audit_log.jsonl"
    ok = cli("verify-log", log)
    assert ok.returncode == 0 and "intact" in ok.stdout
    lines = log.read_text(encoding="utf-8").splitlines()
    lines[2] = lines[2].replace('"id_a": "A-', '"id_a": "X-', 1)   # edit entry 3
    tampered = tmp_path / "tampered.jsonl"
    tampered.write_text("\n".join(lines) + "\n", encoding="utf-8")
    bad = cli("verify-log", tampered)
    assert bad.returncode == 1 and "ALTERED at line 3" in bad.stdout


@pytest.mark.parametrize("args, message", [
    (("run", "missing_a.csv", "missing_b.csv"), "missing_a.csv"),
    (("review-stats", "no_such_folder"), "no review.db"),
    (("verify-log", "no_such_log.jsonl"), "no_such_log.jsonl"),
], ids=["run-missing-file", "review-stats-missing-folder", "verify-log-missing-file"])
def test_user_errors_give_a_short_message_not_a_traceback(args, message, tmp_path):
    proc = cli(*args, "--out", tmp_path) if args[0] == "run" else cli(*args)
    assert proc.returncode == 1
    assert proc.stderr.startswith("Error:") and message in proc.stderr
    assert "Traceback" not in proc.stderr
    assert "[Errno" not in proc.stderr, "message shows Python internals, not plain words"


def test_review_refuses_a_non_loopback_address(demo):
    out, _ = demo
    proc = cli("review", out / "normalized", "--no-browser",
               env={**ENV, "TRANSLIT_DEDUP_HOST": "0.0.0.0"})
    assert proc.returncode == 1 and "loopback" in proc.stderr


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def http(method, url, token=None, body=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-Session-Token"] = token
    request = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, response.read().decode()
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode()


def test_review_service_runs_as_a_real_server(demo):
    """Start `translit-dedup review` as a real server, read the one-time link it prints,
    and decide one pair over HTTP."""
    out, _ = demo
    folder = out / "normalized"
    port = free_port()
    server = subprocess.Popen(
        [sys.executable, "-m", "translit_dedup", "review", str(folder), "--no-browser",
         "--port", str(port)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=ENV)
    try:
        token = None
        deadline = time.time() + 30
        while token is None and time.time() < deadline:
            line = server.stdout.readline()
            match = re.search(r"#token=([\w-]+)", line)
            token = match.group(1) if match else None
        assert token, "the service did not print its link"
        base = f"http://127.0.0.1:{port}"
        while time.time() < deadline:
            try:
                if http("GET", base + "/api/health")[0] == 200:
                    break
            except OSError:
                time.sleep(0.2)
        assert http("GET", base + "/api/pairs/next")[0] == 401
        status, body = http("GET", base + "/api/pairs/next", token)
        assert status == 200
        pair_id = int(re.search(r'"pair_id":\s*(\d+)', body).group(1))
        status, _ = http("POST", f"{base}/api/pairs/{pair_id}/decision", token,
                         b'{"decision": "not_match", "seconds": 3.5}')
        assert status == 200
    finally:
        server.terminate()
        server.wait(timeout=10)
    assert (folder / "review.db").is_file() and (folder / "final_matches.csv").is_file()
