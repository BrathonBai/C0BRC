#!/usr/bin/env python3
"""Sanity-check the built .deb without dpkg (useful on Windows)."""

from __future__ import annotations

import gzip
import hashlib
import io
from pathlib import Path
import sys
import tarfile

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


def read_ar(path: Path):
    data = path.read_bytes()
    if not data.startswith(b"!<arch>\n"):
        raise ValueError("not an ar archive")
    pos = 8
    members = {}
    while pos < len(data):
        if pos + 60 > len(data):
            raise ValueError("truncated ar header")
        header = data[pos:pos + 60]
        pos += 60
        name = header[:16].decode("ascii").strip().rstrip("/")
        size = int(header[48:58].decode("ascii").strip())
        members[name] = data[pos:pos + size]
        pos += size + (size % 2)
    return members


def read_tgz(payload: bytes):
    return tarfile.open(fileobj=io.BytesIO(gzip.decompress(payload)), mode="r:")


def check(path: Path) -> None:
    members = read_ar(path)
    for need in ("debian-binary", "control.tar.gz", "data.tar.gz"):
        if need not in members:
            raise SystemExit(f"missing ar member: {need}")
    if members["debian-binary"] != b"2.0\n":
        raise SystemExit("bad debian-binary")
    ctar = read_tgz(members["control.tar.gz"])
    control = ctar.extractfile("./control").read().decode("utf-8")
    fields = {}
    for line in control.splitlines():
        if ": " in line and not line.startswith(" "):
            k, v = line.split(": ", 1)
            fields[k] = v
    for key in ("Package", "Version", "Architecture", "Depends", "Description"):
        if key not in fields:
            raise SystemExit(f"control missing {key}")
    dver = fields["Version"]
    if f"_{dver}_all.deb" not in path.name:
        raise SystemExit("deb filename version mismatch")
    if fields["Architecture"] != "all":
        raise SystemExit("expected Architecture: all")
    md5s = ctar.extractfile("./md5sums").read().decode("utf-8").splitlines()
    dtar = read_tgz(members["data.tar.gz"])
    names = {m.name.lstrip("./"): m for m in dtar.getmembers() if m.isfile()}
    expected = {
        "usr/share/APPLaunch/bin/c0-video-remote",
        "usr/share/APPLaunch/applications/c0-video-remote.desktop",
        "usr/share/APPLaunch/share/c0-video-remote/app.py",
        "usr/share/APPLaunch/share/c0-video-remote/ble_hid.py",
        "usr/share/APPLaunch/share/c0-video-remote/ui.py",
        "usr/share/APPLaunch/share/images/c0-video-remote.png",
        "usr/share/APPLaunch/share/images/c0-video-remote_256.png",
    }
    missing = sorted(expected - set(names))
    if missing:
        raise SystemExit(f"missing package files: {missing}")
    if any("__pycache__" in n or n.endswith(".pyc") for n in names):
        raise SystemExit("bytecode found in package")
    if "postinst" in ctar.getnames() or "prerm" in ctar.getnames():
        raise SystemExit("unexpected maintainer script")
    for line in md5s:
        digest, name = line.split("  ", 1)
        m = names.get(name)
        if m is None:
            raise SystemExit(f"md5sums names missing file {name}")
        raw = dtar.extractfile(m).read()
        if hashlib.md5(raw).hexdigest() != digest:
            raise SystemExit(f"md5 mismatch {name}")
    # Verify Python files compile, and desktop Exec target exists.
    for name in sorted(n for n in names if n.endswith(".py") and "/usr/share/APPLaunch/share/" in n):
        compile(dtar.extractfile(names[name]).read(), name, "exec")
    desktop = dtar.extractfile(names["usr/share/APPLaunch/applications/c0-video-remote.desktop"]).read().decode()
    for line in desktop.splitlines():
        if line.startswith("Exec="):
            exe = line[5:].strip()
            if exe.lstrip("/") not in names:
                raise SystemExit(f"desktop Exec target not in package: {exe}")
    for name, m in names.items():
        if "/share/images/" in name and name.endswith(".png"):
            img = Image.open(io.BytesIO(dtar.extractfile(m).read()))
            img.verify()
    print(f"OK {path.name} ({path.stat().st_size} bytes, {len(names)} files)")
    print("  " + fields["Package"], fields["Version"], fields["Architecture"])
    print("  " + fields["Depends"])


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else sorted((ROOT / "dist").glob("*.deb"))[-1]
    check(target)

