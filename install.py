"""Personal Codex fastsh setup. Preview by default, never modify permission policies."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import tomllib

SRC = Path(__file__).resolve().parent
sys.path.insert(0, str(SRC))
from builds import BASE, current_build
import releases
import contextlib

APP = "codex-fastsh-v1"
FILES = ("fastsh_io.py", "builds.py")


def check(value, reason):
    if not value:
        raise ValueError(reason)


def sha(data):
    return None if data is None else hashlib.sha256(data).hexdigest()


def read(path):
    check(not path.is_symlink() and not path.is_junction(), f"Review linked path: {path}")
    return path.read_bytes() if path.exists() else None


def write(path, before, after):
    check(read(path) == before, f"Concurrent edit: {path}")
    if after is None:
        path.unlink()
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        stream.write(after)
        stream.flush()
        os.fsync(stream.fileno())
    tmp = Path(stream.name)
    try:
        check(read(path) == before, f"Concurrent edit: {path}")
        if before is None:
            tmp.rename(path)
        else:
            tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    check(read(path) == after, f"Write failed: {path}")


def append(raw, block):
    raw = raw or b""
    text = raw.decode("utf-8-sig")
    check("\0" not in text, "UTF-8 required")
    last = list(re.finditer(r"\r\n|\n", text))
    nl = last[-1][0] if last else "\n"
    gap = "" if not text or text.endswith("\n\n") or text.endswith("\r\n\r\n") else (
        "\n" if text.endswith("\n") else "\n\n")
    return raw + (gap + block.rstrip() + "\n").replace("\n", nl).encode()


def plan(home, shell=None, digest=None):
    name, pinned = current_build()
    digest = digest or pinned
    app = home / APP
    check(not app.is_symlink() and not app.is_junction(), "Review installation directory")
    override = home / "AGENTS.override.md"
    target = override if (read(override) or b"").decode("utf-8-sig").strip() else home / "AGENTS.md"
    cfg = home / "config.toml"
    before = read(cfg)
    obj = tomllib.loads((before or b"").decode("utf-8-sig"))
    args = ["-I", "-B", "-X", "utf8", str(app / FILES[0])]
    lines = ["[mcp_servers.fastsh_io]", "command = " + json.dumps(sys.executable, ensure_ascii=False),
             "args = " + json.dumps(args, ensure_ascii=False),
             "startup_timeout_sec = 15", "tool_timeout_sec = 100"]
    block = "\n".join(lines)
    servers = obj.get("mcp_servers", {})
    expected = tomllib.loads(block)["mcp_servers"]["fastsh_io"]
    changes = {}
    if "fastsh_io" in servers:
        actual = servers["fastsh_io"]
        check(isinstance(actual, dict) and all(actual.get(k) == expected[k] for k in ("command", "args")), "Existing fastsh_io differs. Review with Codex; do not overwrite.")
    else:
        new = append(before, block)
        obj.setdefault("mcp_servers", {})["fastsh_io"] = expected
        check(tomllib.loads(new.decode("utf-8-sig")) == obj, "TOML conflict")
        changes[cfg] = (before, new)

    raw = read(target)
    text = (raw or b"").decode("utf-8-sig").replace("\r\n", "\n")
    rule = (SRC / "rules.md").read_text(encoding="utf8").strip()
    if shell:
        hint = f"- PowerShell 7 路径为 `{shell}`。"
        rule = rule.replace("<!-- codex-fastsh:end -->", hint + "\n<!-- codex-fastsh:end -->")
    print("Global rules:", target)
    if "codex-fastsh:" in text:
        matches = list(re.finditer(r"<!-- codex-fastsh:start -->.*?<!-- codex-fastsh:end -->", text, re.S))
        check(len(matches) == 1 and text.count("codex-fastsh:") == 2, "Review managed markers")
        prev = matches[0][0]
        if prev != rule:
            stock = re.sub(r"(?m)^- PowerShell 7 路径为 `[^\n]+`。\n", "", prev)
            check(sha((stock + "\n").encode()) in {
                "3fabcd5b5c20db09d82ac2c7008ebe88de0ca79b7b0e1f5ccc91b2fb713602d1",
                "ffe6b0b9d76afc31df93b7ae232137e75844e48a5489bf050dfafaf8e8907cd4"}, "Custom fastsh_io rules. Review with Codex.")
            nl = "\r\n" if b"\r\n" in raw else "\n"
            key = prev.replace("\n", nl).encode()
            check(raw.count(key) == 1, "Mixed line endings in managed block")
            changes[target] = (raw, raw.replace(key, rule.replace("\n", nl).encode()))
    else:
        check("fastsh_io" not in text, "Existing fastsh_io instructions need manual merging.")
        changes[target] = (raw, append(raw, rule))
    for file in FILES:
        path = app / file
        original = read(path)
        data = (SRC / file).read_bytes()
        if file == "builds.py":
            old = read(app / "fastsh.exe")
            known = data.replace(pinned.encode(), sha(old).encode()) if old else data
            check(original in (None, data, known), "Modified builds.py. Review manually.")
            data = data.replace(pinned.encode(), digest.encode())
        else:
            check(original in (None, data), f"Existing script differs: {file}")
        if original != data:
            changes[path] = (original, data)
    return changes


def binary(source):
    name, digest = current_build()
    return releases.asset(("1.5.0", name, digest, BASE), source)


def smoke(app):
    # Verify actual batch responses before committing client configuration.
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        (root / "one.txt").write_bytes(b"fastsh-test")
        args = [sys.executable, "-I", "-B", "-X", "utf8", app / FILES[0], "worker", root]
        calls = [("read_files", {"paths": ["one.txt"]}),
                 ("search_files", {"queries": [dict(folder=".", glob="*.txt", term="fastsh-test")]}),
                 ("copy_files", {"files": [dict(source="one.txt", target="two.txt")]})]
        body = "".join(json.dumps(dict(id=i, name=k, args=v)) + "\n" for i,(k,v) in enumerate(calls))
        run = subprocess.run(args, input=body.encode(), capture_output=True, cwd=root, timeout=60, check=True)
        results = [json.loads(x)["result"] for x in run.stdout.splitlines()]
        check(len(results) == len(calls) and not any(r["isError"] for r in results), "MCP batch failed")
        check("fastsh-test" in results[0]["content"][0]["text"] and
              "one.txt" in results[1]["content"][0]["text"] and
              (root / "two.txt").read_bytes() == b"fastsh-test", "Unexpected MCP results")


def restore(home, folder):
    check(folder.parent == home and folder.name.startswith("fastsh-backup-")
          and not folder.is_junction() and not folder.is_symlink(), "Invalid backup path")
    manifest = json.loads(read(folder / "manifest.json"))
    allowed = {"config.toml", "AGENTS.md", "AGENTS.override.md"}
    allowed.update(APP + "/" + v for v in (*FILES, "fastsh.exe"))
    todo = []
    check(not (home / APP).is_junction() and not (home / APP).is_symlink(), "Linked installation directory")
    for key, record in manifest.items():
        check(key in allowed, "Unexpected backup item")
        path = home / key
        original = read(folder / path.name)
        check(sha(original) == record["before"], "Damaged backup")
        current = read(path)
        if current != original:
            check(sha(current) == record["after"], f"Edited since install: {path}. Merge manually.")
            todo.append((path, current, original))
    for row in reversed(todo):
        write(*row)
    print("Restored:", folder)


def install(home, apply, source, *, with_ps=False, updates=None, archive=None, benchmark=False):
    check(home.is_absolute() and home.parent != home, "Use an absolute Codex home")
    info, ps_info = updates or (None, None)
    name, digest = info[1:3] if info else current_build()
    print("Asset:", name, digest)
    app = home / APP
    shell = releases.powershell(home, False, ps_info) if with_ps else None
    if shell:
        print("PowerShell:", shell)
    changes = plan(home, shell, digest)
    exe = app / "fastsh.exe"
    raw = read(exe)
    replace = sha(raw) != digest
    if replace:
        if raw is not None:
            check(info and sha(raw).encode() in (read(app / "builds.py") or b""),
                  "Existing binary differs; review manually")
        print("Install:", exe)
    for path in changes:
        print("Update:", path)
    if not replace and not changes and (not shell or shell.exists()) and not benchmark:
        print("Already installed")
        return
    if not apply:
        print("Preview only. Review existing instructions and rules.md before --apply.")
        return
    if benchmark:
        from benchmark import measure
        context = measure(app, existing=raw is not None)
    else:
        context = contextlib.nullcontext()
    with context:
        if replace:
            changes[exe] = (raw, releases.asset(info, source) if info else binary(source))
        if shell and not shell.exists():
            check(releases.powershell(home, True, ps_info, archive) == shell, "PowerShell path changed")
        commit(home, app, changes, exe)


def commit(home, app, changes, exe):
    home.mkdir(parents=True, exist_ok=True)
    app.mkdir(exist_ok=True)
    if not changes:
        return
    folder = Path(tempfile.mkdtemp(prefix="fastsh-backup-", dir=home))
    print("Backup:", folder, flush=True)
    manifest = {}
    for path, (old, new) in changes.items():
        if old is not None:
            (folder / path.name).write_bytes(old)
            check(read(folder / path.name) == old, "Backup mismatch")
        manifest[path.relative_to(home).as_posix()] = dict(before=sha(old), after=sha(new))
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf8")
    try:
        for path, (old, new) in changes.items():
            if path.parent == app:
                write(path, old, new)
        subprocess.run([exe, "--version"], check=True, timeout=10)
        smoke(app)
        for path, (old, new) in changes.items():
            if path.parent == home:
                write(path, old, new)
    except Exception:
        restore(home, folder)
        raise
    print("Installed. Start a new Codex session to test MCP.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--restore", type=Path)
    parser.add_argument("--binary", type=Path, help="Use a local pinned executable")
    mode.add_argument("--check-updates", action="store_true", help="Compare upstream releases only")
    parser.add_argument("--latest", action="store_true", help="Use current stable releases after review")
    parser.add_argument("--benchmark", action="store_true", help="Compare local reads before and after --apply")
    parser.add_argument("--pwsh-zip", type=Path, help="Local zip matching the latest stable GitHub digest")
    options = parser.parse_args()
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser().resolve()
    try:
        check(sys.version_info >= (3, 13) and os.name == "nt", "Requires Windows and Python 3.13+")
        check(not options.benchmark or options.apply, "--benchmark requires --apply")
        check(not options.latest or not (options.binary or options.restore or options.check_updates),
              "Use --latest only with online preview or --apply")
        if options.restore:
            restore(home, options.restore.absolute())
        else:
            updates = None
            if options.check_updates or options.latest:
                updates = (releases.latest(releases.FAST), releases.latest(releases.PS))
                if options.check_updates:
                    sys.exit(0)
            install(home, options.apply, options.binary, with_ps=True, updates=updates,
                    archive=options.pwsh_zip, benchmark=options.benchmark)
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as err:
        sys.exit(str(err))
