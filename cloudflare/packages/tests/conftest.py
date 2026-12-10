"""Starts `wrangler dev` once per test session against an isolated local state directory,
with D1 migrations applied and R2 seeded from scripts/seed.py.

Set WORKER_TEST_KEEP=1 to keep the temporary state directory (path is printed at the end).
"""

from __future__ import annotations

import os
import shutil
import signal
import socket
import subprocess
import tempfile
import time
from pathlib import Path

import pytest

import seed
from helpers import DB_NAME, Worker, run


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def worker() -> Worker:
    if not Path(seed.WRANGLER).exists():
        pytest.exit("wrangler not installed; run `npm install` first", returncode=1)

    persist = Path(tempfile.mkdtemp(prefix="wpilib-packages-test-"))
    run([seed.WRANGLER, "d1", "migrations", "apply", DB_NAME, "--local", "--persist-to", str(persist)])
    seed.seed(str(persist), quiet=True)

    port = _free_port()
    log_path = persist / "wrangler-dev.log"
    with open(log_path, "w") as log:
        proc = subprocess.Popen(
            [seed.WRANGLER, "dev", "--ip", "127.0.0.1", "--port", str(port), "--persist-to", str(persist),
             "--show-interactive-dev-session=false"],
            cwd=seed.ROOT, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True,
        )
    w = Worker(port, persist)
    try:
        deadline = time.time() + 60
        while True:
            if proc.poll() is not None:
                pytest.exit("wrangler dev exited early:\n" + log_path.read_text(), returncode=1)
            try:
                w.request("GET", "/")
                break
            except OSError:
                if time.time() > deadline:
                    pytest.exit("wrangler dev did not become ready in 60s:\n" + log_path.read_text(), returncode=1)
                time.sleep(0.5)
        yield w
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
        if os.environ.get("WORKER_TEST_KEEP"):
            print(f"\nkept test state in {persist}")
        else:
            shutil.rmtree(persist, ignore_errors=True)
