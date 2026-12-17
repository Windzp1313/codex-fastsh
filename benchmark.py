"""Time identical verified local reads. No online models or user files."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import queue
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time

N = 10


def timed(read):
    start = time.perf_counter()
    read()
    return (time.perf_counter() - start) * 1000


def sample(read):
    first = timed(read)
    median = statistics.median(timed(read) for _ in range(N))
    return first, median


def native(root, names, expected, shell):
    if shell:
        cmd = [shell, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command",
               "$ErrorActionPreference='Stop'; Get-Content -LiteralPath " +
               ",".join(repr(n) for n in names)]
    else:
        cmd = [str(Path(os.environ["SystemRoot"]) / "System32/cmd.exe"), "/d", "/c",
               " & ".join("type " + n for n in names)]

    def read():
        r = subprocess.run(cmd, cwd=root, capture_output=True, timeout=30, check=True)
        if r.stdout.decode().splitlines() != expected:
            raise ValueError("Native read mismatch")
    return sample(read)


def worker(root, app, names, expected):
    start = time.perf_counter()
    cmd = [sys.executable, "-I", "-B", "-X", "utf8", app / "fastsh_io.py", "worker", root]
    with subprocess.Popen(cmd, cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        replies = queue.Queue()

        def pump():
            for line in proc.stdout:
                replies.put(line)
            replies.put(None)

        threading.Thread(target=pump, daemon=True).start()
        seq = 0

        def read():
            nonlocal seq
            seq += 1
            request = dict(id=seq, name="read_files", args=dict(paths=names))
            proc.stdin.write((json.dumps(request) + "\n").encode())
            proc.stdin.flush()
            msg = json.loads(replies.get(timeout=45) or b"{}")
            result = msg.get("result", {})
            if msg.get("id") != seq or result.get("isError", True):
                raise ValueError("MCP read failed")
            lines = result["content"][0]["text"].splitlines()
            if [x for x in lines if x.startswith("BENCH-")] != expected:
                raise ValueError("MCP content mismatch")

        try:
            read()
            first = (time.perf_counter() - start) * 1000
            return first, statistics.median(timed(read) for _ in range(N))
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.terminate()
                proc.wait(timeout=5)


@contextmanager
def measure(app, existing=False):
    with tempfile.TemporaryDirectory(prefix="fastsh-bench-") as tmp:
        root = Path(tmp).resolve()
        names = [f"sample{i}.txt" for i in range(4)]
        expected = [f"BENCH-{i}-" + "x" * 96 for i in range(4)]
        for name, line in zip(names, expected):
            (root / name).write_bytes((line + "\r\n").encode())
        shell = shutil.which("pwsh.exe")
        before = {"CMD": native(root, names, expected, None)}
        if shell:
            before["pwsh"] = native(root, names, expected, shell)
        if existing:
            print("Existing install: native baseline comparison, not previous MCP speed.")
        print("Before: 4 files per call, 10 repeats after first call", before, flush=True)
        yield
        try:
            cold, warm = worker(root, app, names, expected)
        except Exception as err:
            raise RuntimeError(f"Install finished, post-install benchmark failed: {err}") from err
        print(f"After: fastsh worker first {cold:.2f} ms, warm median {warm:.2f} ms")
        for label, (first, median) in before.items():
            print(f"{label} first {first:.2f} ms, median {median:.2f} ms -> {warm:.2f} ms | "
                  f"{median / warm:.2f}x | time saved {(1 - warm / median) * 100:.1f}%")
        print("Local worker timings only. Excludes Codex, model, approvals and network.")
