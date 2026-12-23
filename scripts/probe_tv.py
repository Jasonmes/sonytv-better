#!/usr/bin/env python3
"""Read-only TV baseline; raw diagnostic output stays on this Mac."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from common import configured_serial
import subprocess
import time
from datetime import datetime

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = "Sony/BRAVIA_UR3_CN/BRAVIA_UR3:10/QTG3.200305.006.S76/661881:user/release-keys"

# All commands below are queries. No settings writes, installs, pushes or restarts.
QUERIES = {
    "identity": "date; uptime; id; getenforce; uname -a; getprop ro.build.fingerprint",
    "properties": "getprop",
    "cpu": "cat /proc/cpuinfo; cat /sys/devices/system/cpu/online; for p in /sys/devices/system/cpu/cpufreq/policy*; do echo $p; for f in cpuinfo_min_freq cpuinfo_max_freq scaling_cur_freq scaling_governor scaling_available_frequencies; do echo $f; cat $p/$f; done; done",
    "memory_kernel": "cat /proc/meminfo; cat /proc/swaps; cat /proc/pressure/memory; cat /sys/block/zram0/disksize; cat /sys/block/zram0/mm_stat; cat /proc/sys/vm/swappiness; cat /sys/module/lowmemorykiller/parameters/minfree; cat /sys/module/lowmemorykiller/parameters/adj",
    "storage": "df -k; cat /proc/partitions; cat /proc/mounts; ls -l /dev/block/by-name; du -sk /data/app /sdcard/Download /sdcard/Android/data",
    "packages": "pm list packages -f -U --show-versioncode",
    "system_packages": "pm list packages -s",
    "third_party_packages": "pm list packages -3",
    "disabled_packages": "pm list packages -d",
    "features": "pm list features; pm list libraries",
    "package_dump": "dumpsys package",
    "processes": "ps -A -o USER,PID,PPID,VSZ,RSS,STAT,NAME,ARGS",
    "cpu_usage": "dumpsys cpuinfo; top -b -n 4 -d 3 -m 40",
    "memory_pss": "dumpsys meminfo",
    "activity_services": "dumpsys activity services",
    "activity_processes": "dumpsys activity processes",
    "activity_providers": "dumpsys activity providers",
    "activity": "dumpsys activity activities",
    "jobs": "dumpsys jobscheduler",
    "alarms": "dumpsys alarm",
    "power": "dumpsys power; dumpsys deviceidle; dumpsys thermalservice",
    "battery": "dumpsys batterystats --charged",
    "home": "cmd package resolve-activity --brief -a android.intent.action.MAIN -c android.intent.category.HOME; cmd package query-activities --brief -a android.intent.action.MAIN -c android.intent.category.HOME; cmd package query-activities --brief -a android.intent.action.MAIN -c android.intent.category.LEANBACK_LAUNCHER; dumpsys shortcut",
    "graphics": "dumpsys SurfaceFlinger; dumpsys gfxinfo; wm size; wm density",
    "display": "dumpsys display",
    "network": "ip addr show; ip route show table all; ip rule; cat /proc/net/route; cat /proc/net/ipv6_route; ls -l /dev/tun /dev/net/tun; dumpsys connectivity; dumpsys ethernet; dumpsys netd; dumpsys dnsresolver",
    "settings_global": "settings list global",
    "settings_secure": "settings list secure",
    "settings_system": "settings list system",
    "binder_services": "service list; dumpsys -l",
    "drm": "dumpsys media.drm; dumpsys drm.drmManager; ls -l /vendor/lib/mediadrm /vendor/lib64/mediadrm /system/lib/mediadrm",
    "codec": "dumpsys media.codec; dumpsys media.extractor; for f in /vendor/etc/media_codecs*.xml /system/etc/media_codecs*.xml; do echo $f; cat $f; done",
    "audio": "dumpsys audio; dumpsys media.audio_flinger; dumpsys media.audio_policy",
    "tv_hdmi": "dumpsys tv_input; dumpsys hdmi_control",
    "input": "dumpsys input; dumpsys bluetooth_manager",
    "diskstats": "dumpsys diskstats; cat /proc/diskstats",
    "permissions": "ls -ld /data /data/app /data/data /system /vendor /product; cmd package help; command -v su; cat /proc/self/status; cat /proc/sys/kernel/perf_event_paranoid",
}


def main() -> None:
    os.umask(0o077)
    fingerprint = subprocess.check_output(
        ["adb", "-s", configured_serial(), "shell", "getprop ro.build.fingerprint"],
        text=True, timeout=15,
    ).strip()
    if fingerprint != EXPECTED:
        raise SystemExit("Device identity mismatch; no collection performed")
    stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S")
    dest = ROOT / "private" / "baseline" / stamp
    dest.mkdir(parents=True, mode=0o700)
    (ROOT / "private" / "latest-baseline.txt").write_text(str(dest))
    manifest = {"serial": configured_serial(), "fingerprint": fingerprint, "started": stamp, "queries": []}
    for name, command in QUERIES.items():
        started = time.monotonic()
        try:
            result = subprocess.run(
                ["adb", "-s", configured_serial(), "shell", command],
                capture_output=True, timeout=100,
            )
            stdout, stderr, rc = result.stdout, result.stderr, result.returncode
        except subprocess.TimeoutExpired as exc:
            stdout, stderr, rc = exc.stdout or b"", exc.stderr or b"", 124
        data = stdout + (b"\n--- STDERR ---\n" + stderr if stderr else b"")
        path = dest / f"{name}.txt"
        path.write_bytes(data)
        manifest["queries"].append({
            "name": name, "command": command, "returncode": rc,
            "seconds": round(time.monotonic() - started, 2),
            "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
        })
        (dest / "manifest.json").write_text(json.dumps(manifest, indent=2))
        print(f"{name}: rc={rc}, {len(data)} bytes", flush=True)
    print(f"Baseline saved: {dest}", flush=True)


if __name__ == "__main__":
    main()
