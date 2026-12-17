"""Resolve stable Windows assets on explicit installation only."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import urllib.request
import urllib.error
import zipfile

from builds import current_build

FAST = "QwinkleTee/fastsh"
PS = "PowerShell/PowerShell"


def download(url, limit):
    req = urllib.request.Request(url, headers={"User-Agent": "codex-fastsh"})
    with urllib.request.urlopen(req, timeout=150) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Unexpected asset size")
    return data


def version(s):
    if not re.fullmatch(r"\d+\.\d+\.\d+", s):
        raise ValueError("Expected a stable release: " + s)
    return tuple(map(int, s.split(".")))


def pinned(repo):
    name, digest = current_build()
    if repo == FAST:
        return "1.5.0", name, digest, f"https://github.com/{repo}/releases/download/v1.5.0/"
    arch = "arm64" if "arm64" in name else "x64"
    hashes = {
        "arm64": "b0717912547d5ec7c1cf02ab61543fe1034ac6d1e91a4bba96d317cab5b9fe42",
        "x64": "8f4c3878c8da9a5a599c23294fd585ab3c4269a4ec140cf18b7904cdca132a48",
    }
    return "7.7.1", f"PowerShell-7.7.1-win-{arch}.zip", hashes[arch], (
        f"https://github.com/{repo}/releases/download/v7.7.1/")


def latest(repo):
    try:
        meta = json.loads(download(f"https://api.github.com/repos/{repo}/releases/latest", 4 << 20))
    except urllib.error.HTTPError as err:
        if err.code not in (403, 429):
            raise
        # Official public release redirect is sufficient when the tag is still pinned.
        with urllib.request.urlopen(f"https://github.com/{repo}/releases/latest", timeout=25) as response:
            url = response.geturl()
        baseline = pinned(repo)
        print(repo, "baseline", baseline[0], "release redirect", url)
        if url.rstrip("/") == f"https://github.com/{repo}/releases/tag/v{baseline[0]}":
            return baseline
        raise ValueError("Review the release with Codex. API rate-limited, cannot verify new asset digest.")
    tag = meta["tag_name"]
    if meta["prerelease"] or meta["draft"] or not tag.startswith("v"):
        raise ValueError("Not a stable release")
    ver = tag[1:]
    v = version(ver)
    name, _ = current_build()
    baseline = pinned(repo)
    if repo == PS:
        if v[0] != 7:
            raise ValueError("Review new PowerShell major version")
        arch = "arm64" if "arm64" in name else "x64"
        name = f"PowerShell-{ver}-win-{arch}.zip"
    elif v < (1, 5, 0):
        raise ValueError("Unsupported fastsh release")
    assets = {a["name"]: a.get("digest") for a in meta["assets"]}
    digest = assets.get(name) or ""
    if not re.fullmatch("sha256:[0-9a-f]{64}", digest):
        raise ValueError("Missing GitHub SHA256 for " + name)
    digest = digest[7:]
    if ver == baseline[0] and digest != baseline[2]:
        raise ValueError("Pinned release digest changed")
    if v < version(baseline[0]):
        raise ValueError("Release older than baseline")
    print(repo, "baseline", baseline[0], "latest stable", ver, "sha256", digest)
    return ver, name, digest, f"https://github.com/{repo}/releases/download/{tag}/"


def asset(info, local=None):
    ver, name, digest, url = info
    if local:
        data = local.read_bytes()
    else:
        if name.endswith(".exe"):
            sums = download(url + "SHA256SUMS.txt", 65536).decode("utf-8-sig")
            if [digest, name] not in [x.split() for x in sums.splitlines()]:
                raise ValueError("Checksum manifest mismatch")
        data = download(url + name, 256 << 20)
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("SHA256 mismatch: " + name)
    return data


def pwsh_version(exe):
    output = subprocess.check_output([exe, "-NoLogo", "-NoProfile", "-Version"],
                                     timeout=15, text=True).strip()
    return version(output.removeprefix("PowerShell "))


def powershell(home, apply, info=None, archive=None):
    existing = shutil.which("pwsh.exe")
    found = ()
    if existing:
        try:
            found = pwsh_version(existing)
        except (ValueError, OSError, subprocess.SubprocessError):
            pass
    if found[:1] == (7,) and (info is None or found >= version(info[0])):
        return Path(existing)
    info = info or pinned(PS)
    want = version(info[0])
    folder = home / ("codex-pwsh-" + info[0] + "-" + info[2][:12])
    exe = folder / "pwsh.exe"
    if folder.is_symlink() or folder.is_junction():
        raise ValueError("Linked PowerShell directory")
    if folder.exists():
        if exe.is_symlink() or pwsh_version(exe) != want:
            raise ValueError("Unexpected PowerShell cache")
    elif apply:
        data = asset(info, archive)
        home.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=home) as tmp:
            path = Path(tmp) / "release.zip"
            path.write_bytes(data)
            stage = Path(tmp) / "pwsh"
            with zipfile.ZipFile(path) as z:
                for item in z.namelist():
                    target = (stage / item).resolve()
                    if not target.is_relative_to(stage) or ":" in item:
                        raise ValueError("Invalid zip entry")
                z.extractall(stage)
            if pwsh_version(stage / "pwsh.exe") != want:
                raise ValueError("PowerShell version mismatch")
            stage.rename(folder)
    return exe
