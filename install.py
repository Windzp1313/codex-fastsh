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
import urllib.request

SRC = Path(__file__).resolve().parent
sys.path.insert(0, str(SRC))
from builds import BASE, current_build

TOOLS = ("read_files", "list_files", "search_files")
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


def plan(home):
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
    for tool in TOOLS:
        lines.extend([f"[mcp_servers.fastsh_io.tools.{tool}]", 'approval_mode = "writes"'])
    block = "\n".join(lines)
    servers = obj.get("mcp_servers", {})
    expected = tomllib.loads(block)["mcp_servers"]["fastsh_io"]
    changes = {}
    if "fastsh_io" in servers:
        check(servers["fastsh_io"] == expected, "Existing fastsh_io differs. Review with Codex; do not overwrite.")
    else:
        new = append(before, block)
        obj.setdefault("mcp_servers", {})["fastsh_io"] = expected
        check(tomllib.loads(new.decode("utf-8-sig")) == obj, "TOML conflict")
        changes[cfg] = (before, new)

    raw = read(target)
    text = (raw or b"").decode("utf-8-sig").replace("\r\n", "\n")
    rule = (SRC / "rules.md").read_text(encoding="utf8").strip()
    print("Global rules:", target)
    if "codex-fastsh:" in text:
        check(text.count(rule) == 1 and text.count("codex-fastsh:") == 2,
              "Managed rules edited or duplicated. Review with Codex.")
    else:
        check("fastsh_io" not in text, "Existing fastsh_io instructions need manual merging.")
        changes[target] = (raw, append(raw, rule))
    for file in FILES:
        path = app / file
        original = read(path)
        data = (SRC / file).read_bytes()
        check(original in (None, data), f"Existing script differs: {file}")
        if original is None:
            changes[path] = (None, data)
    return changes


def binary(source):
    name, digest = current_build()
    if source:
        data = source.read_bytes()
    else:
        with urllib.request.urlopen(BASE + "SHA256SUMS.txt", timeout=30) as r:
            sums = r.read(8192).decode()
        check([digest, name] in [s.split() for s in sums.splitlines()], "Checksum manifest mismatch")
        with urllib.request.urlopen(BASE + name, timeout=90) as r:
            data = r.read(32 * 1024 * 1024)
    check(sha(data) == digest, "Unexpected fastsh SHA256")
    return data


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


def install(home, apply, source):
    check(home.is_absolute() and home.parent != home, "Use an absolute Codex home")
    name, digest = current_build()
    print("Asset:", name, digest)
    app = home / APP
    changes = plan(home)
    exe = app / "fastsh.exe"
    raw = read(exe)
    check(raw is None or sha(raw) == digest, "Existing binary differs; review manually")
    if raw is None:
        print("Add:", exe)
    for path in changes:
        print("Update:", path)
    if raw is not None and not changes:
        print("Already installed")
        return
    if not apply:
        print("Preview only. Review existing instructions and rules.md before --apply.")
        return
    if raw is None:
        changes[exe] = (None, binary(source))
    home.mkdir(parents=True, exist_ok=True)
    app.mkdir(exist_ok=True)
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
    options = parser.parse_args()
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser().resolve()
    try:
        check(sys.version_info >= (3, 13) and os.name == "nt", "Requires Windows and Python 3.13+")
        if options.restore:
            restore(home, options.restore.absolute())
        else:
            install(home, options.apply, options.binary)
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as err:
        sys.exit(str(err))
