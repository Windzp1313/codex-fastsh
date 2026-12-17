"""Pinned Windows assets for QwinkleTee/fastsh."""
import os
import platform

BASE = "https://github.com/QwinkleTee/fastsh/releases/download/v1.5.0/"
HASHES = {
    "arm64": "153c1d828cb62233e84af70c5a01b8d08c96d2a15934333bcb986bc10479207b",
    "x86_64": "046610d0efe44779a141b7a0841a88f02cd82d963743ce61c731a7d918d3d89d",
}


def current_build():
    machine = os.getenv("PROCESSOR_ARCHITEW6432") or platform.machine()
    arch = {"amd64": "x86_64", "aarch64": "arm64"}.get(machine.lower(), machine.lower())
    if os.name != "nt" or arch not in HASHES:
        raise RuntimeError("Windows x64 or ARM64 required")
    return f"fastsh-windows-{arch}.exe", HASHES[arch]
