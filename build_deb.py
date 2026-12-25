#!/usr/bin/env python3
"""Build c0-video-remote as a CardputerZero .deb on Windows or Linux.

A .deb is an ar archive containing debian-binary, control.tar.gz and
data.tar.gz, so this pure-Python-packaged, architecture-independent app needs
no dpkg-deb or cross-compiler.  Files are installed under /usr/share/APPLaunch
with a launcher wrapper that restores APPLaunch after exit.
"""

from __future__ import annotations

import gzip
import hashlib
import io
from pathlib import Path
import tarfile
import time

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets" / "images"
DIST = ROOT / "dist"
APP_ID = "c0-video-remote"
APP_NAME = "C0BRC"
APP_DESC = "BLE HID video remote for iPhone/iPad with manual platform profiles"
MAINTAINER = "CardputerZero Local Build <noreply@localhost>"
SHARE = f"usr/share/APPLaunch/share/{APP_ID}"

RUNTIME_FILES = (
    "app.py", "ble_hid.py", "bt_tune.py", "device.py", "hid.py", "model.py", "ui.py",
)

WRAPPER = """#!/bin/sh
export PYTHONDONTWRITEBYTECODE=1
/usr/bin/python3 /usr/share/APPLaunch/share/c0-video-remote/app.py "$@"
rc=$?
if ! systemctl --user is-active --quiet APPLaunch 2>/dev/null; then
    systemctl --user start APPLaunch >/dev/null 2>&1 || true
fi
exit "$rc"
"""

DESKTOP = f"""[Desktop Entry]
Type=Application
Name={APP_NAME}
Comment={APP_DESC}
Exec=/usr/share/APPLaunch/bin/{APP_ID}
Terminal=false
Sysplause=true
Icon=share/images/{APP_ID}.png
Categories=Utility;
StartupNotify=false
"""


def version() -> str:
    return (ROOT / "VERSION").read_text(encoding="utf-8").strip() or "0.1.0"


def _tar_bytes(files: list[tuple[str, bytes, int]]) -> bytes:
    buf = io.BytesIO()
    now = int(time.time())
    with tarfile.open(fileobj=buf, mode="w") as tar:
        dirs = set()
        for path, data, mode in files:
            parts = path.split("/")[:-1]
            for i in range(1, len(parts) + 1):
                dirs.add("/".join(parts[:i]))
        for name in sorted(dirs):
            info = tarfile.TarInfo(name)
            info.type = tarfile.DIRTYPE
            info.mode = 0o755
            info.uid = info.gid = 0
            info.uname = info.gname = "root"
            info.mtime = now
            tar.addfile(info)
        for path, data, mode in files:
            info = tarfile.TarInfo(path)
            info.size = len(data)
            info.mode = mode
            info.uid = info.gid = 0
            info.uname = info.gname = "root"
            info.mtime = now
            tar.addfile(info, io.BytesIO(data))
    raw = buf.getvalue()
    out = io.BytesIO()
    with gzip.GzipFile(fileobj=out, mode="wb", compresslevel=9, mtime=0) as gz:
        gz.write(raw)
    return out.getvalue()


def _ar_member(name: str, payload: bytes, mode: int = 0o100644) -> bytes:
    header = (
        name.ljust(16)
        + str(int(time.time())).ljust(12)
        + "0".ljust(6)
        + "0".ljust(6)
        + f"{mode:o}".ljust(8)
        + str(len(payload)).ljust(10)
        + "`\n"
    )
    out = header.encode("ascii") + payload
    if len(payload) % 2:
        out += b"\n"
    return out


def build() -> Path:
    ver = version()
    DIST.mkdir(exist_ok=True)
    data_files: list[tuple[str, bytes, int]] = []

    def add_file(path: str, payload: bytes, mode: int = 0o644) -> None:
        data_files.append((path, payload, mode))

    # Runtime modules + version.
    for name in RUNTIME_FILES:
        src = ROOT / "src" / name
        if not src.is_file():
            raise SystemExit(f"missing runtime file: {src}")
        add_file(f"{SHARE}/{name}", src.read_bytes(), 0o755 if name == "app.py" else 0o644)
    add_file(f"{SHARE}/VERSION", (ver + "\n").encode("utf-8"))

    # Documentation + license/notices.
    doc_dir = f"usr/share/doc/{APP_ID}"
    for name in ("README.md", "LICENSE", "NOTICE"):
        src = ROOT / name
        if not src.is_file():
            raise SystemExit(f"missing {src}")
        add_file(f"{doc_dir}/{name}", src.read_bytes())
    third = ROOT / "third_party"
    if third.is_dir():
        for src in sorted(third.glob("*.txt")):
            add_file(f"{doc_dir}/third_party/{src.name}", src.read_bytes())

    # Launcher entry, wrapper, and APPLaunch icons.
    add_file(f"usr/share/APPLaunch/bin/{APP_ID}", WRAPPER.encode("utf-8"), 0o755)
    add_file(f"usr/share/APPLaunch/applications/{APP_ID}.desktop", DESKTOP.encode("utf-8"))
    icon_sources = {
        f"{APP_ID}.png": "icon-100.png",
        f"{APP_ID}_100.png": "icon-100.png",
        f"{APP_ID}_80.png": "icon-80.png",
        f"{APP_ID}_256.png": "icon-256.png",
    }
    for target_name, source_name in icon_sources.items():
        src = ASSETS / source_name
        if not src.is_file():
            raise SystemExit(f"missing icon {src}; run tools/make_icon.py")
        add_file(f"usr/share/APPLaunch/share/images/{target_name}", src.read_bytes())
    add_file(f"{SHARE}/icon-256.png", (ASSETS / "icon-256.png").read_bytes())

    md5_lines = []
    for path, payload, _mode in data_files:
        digest = hashlib.md5(payload).hexdigest()
        md5_lines.append(f"{digest}  {path}\n")
    data_tar = _tar_bytes(data_files)

    control = (
        f"Package: {APP_ID}\n"
        f"Version: {ver}\n"
        "Architecture: all\n"
        f"Maintainer: {MAINTAINER}\n"
        f"Installed-Size: {sum(len(d) for _, d, _ in data_files) // 1024 + 1}\n"
        "Depends: python3, python3-pil, python3-dbus, python3-gi, bluez, fonts-noto-cjk\n"
        "Section: misc\n"
        "Priority: optional\n"
        f"Description: {APP_NAME} - {APP_DESC}\n"
        " BLE HOGP keyboard/media remote for connecting CardputerZero to an\n"
        " iPhone or iPad. Platform profiles are selected manually with keys 4-7;\n"
        " actions send the selected app's HID shortcuts. No host-side app needed.\n"
    )
    control_files = [
        ("./control", control.encode("utf-8"), 0o644),
        ("./md5sums", "".join(md5_lines).encode("utf-8"), 0o644),
    ]
    # control.tar.gz members are ./control and ./md5sums (no directory records).
    cbuf = io.BytesIO()
    with tarfile.open(fileobj=cbuf, mode="w") as tar:
        now = int(time.time())
        for name, payload, mode in control_files:
            info = tarfile.TarInfo(name)
            info.size = len(payload)
            info.mode = mode
            info.uid = info.gid = 0
            info.uname = info.gname = "root"
            info.mtime = now
            tar.addfile(info, io.BytesIO(payload))
    out_buf = io.BytesIO()
    with gzip.GzipFile(fileobj=out_buf, mode="wb", compresslevel=9, mtime=0) as gz:
        gz.write(cbuf.getvalue())
    control_tar = out_buf.getvalue()

    out = DIST / f"{APP_ID}_{ver}_all.deb"
    with open(out, "wb") as f:
        f.write(b"!<arch>\n")
        f.write(_ar_member("debian-binary", b"2.0\n"))
        f.write(_ar_member("control.tar.gz", control_tar))
        f.write(_ar_member("data.tar.gz", data_tar))
    print(f"OK {out} ({out.stat().st_size / 1024:.1f} KB)")
    return out


if __name__ == "__main__":
    build()
