"""Optional low-latency BLE connection tuning for C0BRC.

As a BLE peripheral we cannot force the connection parameters: the iPad is
the central.  BlueZ leaves the link at its default 30-50 ms interval unless
we send a connection-update request.  CPZ Cat uses the same approach through
the BlueZ `hcitool lecup` helper; here it is run in a daemon thread so the UI
never blocks while the central answers.

`hcitool` needs cap_net_admin + cap_net_raw for the normal desktop user:
    sudo setcap cap_net_admin,cap_net_raw+ep /usr/bin/hcitool
Without those capabilities tuning fails harmlessly and the link still works
at its default interval.  A BlueZ package upgrade may reset the capability.
"""

from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import subprocess
import time

LE_CONNECTION_RE = re.compile(
    r"LE\s+\S+\s+handle\s+(\d+)\s+state\s+\d+\s+lm\s+PERIPHERAL\b"
    r".*\bENCRYPT\b",
    re.IGNORECASE,
)


def tuning_enabled() -> bool:
    return os.environ.get("C0BRC_BT_TUNE", "1").strip().lower() not in (
        "0", "false", "off", "no",
    )


def parse_le_handles(con_output: str) -> list[int]:
    """Return handles of encrypted LE connections where we are the peripheral."""
    return [int(match.group(1)) for match in LE_CONNECTION_RE.finditer(con_output)]


def build_lecup_command(hcitool: str, handle: int) -> list[str]:
    # 12 units = 15 ms.  CPZ Cat verified that iPad accepts min=max=15 ms,
    # latency 0, with a 6 s supervision timeout; max=24 was negotiated at
    # 30 ms, so request 12..12 first for the lowest latency.
    return [
        hcitool, "lecup", "--handle", f"0x{handle:04X}",
        "--min", "12", "--max", "12", "--latency", "0", "--timeout", "600",
    ]


def _find_hcitool() -> str | None:
    found = shutil.which("hcitool")
    if found:
        return found
    for path in ("/usr/bin/hcitool", "/usr/sbin/hcitool", "/bin/hcitool",
                 "/sbin/hcitool"):
        if Path(path).is_file() and os.access(path, os.X_OK):
            return path
    return None


def request_low_latency(log) -> str:
    """Find our encrypted LE link and request 15 ms interval, latency 0.

    Returns a short result state for logging/tests.  This function blocks for
    at most a few seconds, so callers must run it outside the GLib main loop.
    """

    if not tuning_enabled():
        log.info("BLE tuning disabled by C0BRC_BT_TUNE")
        return "disabled"
    hcitool = _find_hcitool()
    if not hcitool:
        log.info("BLE tuning skipped: hcitool not installed")
        return "no_hcitool"
    try:
        con = subprocess.run(
            [hcitool, "con"], capture_output=True, text=True, timeout=3,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        log.info("BLE tuning skipped: hcitool con failed: %s", exc)
        return "error"
    handles = parse_le_handles(con.stdout)
    if not handles:
        detail = (con.stderr or con.stdout).strip().splitlines()
        log.info(
            "BLE tuning skipped: no encrypted LE peripheral connection (%s)",
            detail[0][:120] if detail else f"rc={con.returncode}",
        )
        return "no_handle"

    handle = handles[0]
    try:
        result = subprocess.run(
            build_lecup_command(hcitool, handle),
            capture_output=True, text=True, timeout=10, check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        log.info("BLE tuning request failed for handle %s: %s", handle, exc)
        return "error"
    if result.returncode == 0:
        log.info(
            "BLE low-latency request accepted: handle=%s interval=15ms latency=0 timeout=6000ms",
            handle,
        )
        return "tuned"
    detail = (result.stderr or result.stdout).strip().splitlines()
    first = detail[0][:160] if detail else f"rc={result.returncode}"
    if "timed out" in first.lower() or "110" in first:
        # hcitool sometimes misses the HCI Command Complete event although
        # the central accepted the update.  Do not retry in that case.
        log.info(
            "BLE low-latency request sent: handle=%s (hcitool timeout %s; likely applied)",
            handle, first,
        )
        return "likely_applied"
    log.info(
        "BLE low-latency request failed: handle=%s %s (grant capability once: "
        "sudo setcap cap_net_admin,cap_net_raw+ep /usr/bin/hcitool)",
        handle, first,
    )
    return "failed"


def request_after_ready(log) -> str:
    """Called from a worker thread after StartNotify becomes active."""
    # Let GATT discovery and encryption settle before asking for new timing.
    # This delay runs in the worker thread, never in the GLib UI loop.
    time.sleep(1.2)
    return request_low_latency(log)
