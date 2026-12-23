"""Resource sampling. Missing metrics stay null; never substitute Mac timings."""
import re
import statistics
import time

from common import ROOT, Device, SafetyError, log, package_name, stamp, write_json


def package_count(result: dict):
    if result["rc"] or result.get("truncated"):
        return None
    lines = [line for line in result["stdout"].splitlines() if line.strip()]
    if any(not line.startswith("package:") for line in lines):
        return None
    return len(lines)


def memory_available(result: dict):
    match = re.search(r"^MemAvailable:\s+(\d+)\s+kB$", result["stdout"], re.M)
    return int(match[1]) if match and result["rc"] == 0 else None


def cpu_ticks(result: dict):
    match = re.search(r"^cpu\s+([\d ]+)$", result["stdout"], re.M)
    if result["rc"] or not match:
        return None
    numbers = [int(value) for value in match[1].split()]
    if len(numbers) < 4:
        return None
    # Guest times are already included in user/nice. Treat iowait separately.
    return sum(numbers[:8]), numbers[3], numbers[4] if len(numbers) > 4 else 0


def cpu_usage(first: dict, second: dict):
    before, after = cpu_ticks(first), cpu_ticks(second)
    if before is None or after is None:
        return None
    delta = after[0] - before[0]
    if delta <= 0:
        return None
    idle = after[1] - before[1]
    iowait = after[2] - before[2]
    if idle < 0 or iowait < 0 or idle + iowait > delta:
        return None
    return {"busy_percent": round(100 * (delta - idle - iowait) / delta, 3),
            "iowait_percent": round(100 * iowait / delta, 3)}


def free_storage(result: dict):
    if result["rc"]:
        return None
    for line in result["stdout"].splitlines():
        cols = line.split()
        if len(cols) >= 6 and cols[-1] == "/data" and cols[3].isdigit():
            return int(cols[3])
    return None


def summary(values):
    valid = [v for v in values if v is not None]
    return {"n": len(valid), "median": statistics.median(valid) if valid else None,
            "min": min(valid) if valid else None, "max": max(valid) if valid else None}


def benchmark(device: Device, label: str, repeats: int, interval: int, conditions: str):
    if label == "before" and device.journal()["entries"]:
        raise SafetyError("Changes exist; cannot relabel an optimized device as the original baseline")
    directory = ROOT / "audit" / f"{stamp()}-benchmark-{label}"
    directory.mkdir()
    rows = []
    for index in range(repeats):
        print(f"Resource sample {index + 1}/{repeats}; quiet interval {interval}s", flush=True)
        first = device.shell("cat", "/proc/stat")
        disk_first = device.shell("cat", "/proc/diskstats")
        time.sleep(interval)
        second = device.shell("cat", "/proc/stat")
        raw = {
            "cpu_first": first, "cpu_second": second,
            "disk_first": disk_first, "disk_second": device.shell("cat", "/proc/diskstats"),
            "memory": device.shell("cat", "/proc/meminfo"),
            "storage": device.shell("df", "-k", "/data"),
            "packages": device.shell("pm", "list", "packages", "--user", "0"),
            "system_enabled": device.shell("pm", "list", "packages", "-s", "-e", "--user", "0"),
            "processes": device.shell("ps", "-A"),
            "power": device.shell("dumpsys", "power"),
            "thermal": device.shell("dumpsys", "thermalservice"),
            "cpuinfo": device.shell("dumpsys", "cpuinfo"),
            "pss": device.shell("dumpsys", "meminfo"),
            "activity_processes": device.shell("dumpsys", "activity", "processes"),
        }
        sing = device.config.get("packages", {}).get("sing_box")
        if sing:
            raw["sing_box_pss"] = device.shell("dumpsys", "meminfo", package_name(sing))
        write_json(directory / f"sample-{index + 1}.json", raw)
        cpu = cpu_usage(first, second)
        rows.append({
            "installed_apps": package_count(raw["packages"]),
            "enabled_system_apps": package_count(raw["system_enabled"]),
            "idle_workload_cpu_busy_percent": cpu["busy_percent"] if cpu else None,
            "iowait_percent": cpu["iowait_percent"] if cpu else None,
            "available_memory_kib": memory_available(raw["memory"]),
            "free_data_storage_kib": free_storage(raw["storage"]),
            # A ps count is not the number of background application processes.
            "background_processes": None, "system_app_pss_kib": None,
            "cold_boot_seconds": None, "home_load_ms": None,
            "youtube_cold_start_ms": None, "netflix_cold_start_ms": None,
            "ui_jank_percent": None, "dns_response_ms": None,
            "video_stalls": None, "sing_box_pss_kib": None, "sing_box_cpu_percent": None,
        })
    aggregate = {key: summary([row[key] for row in rows]) for key in rows[0]}
    valid = all(aggregate[key]["n"] >= 3 for key in (
        "installed_apps", "enabled_system_apps", "available_memory_kib", "free_data_storage_kib"
    ))
    report = {
        "device_id": device.id, "label": label, "created": stamp(), "conditions": conditions,
        "interval_seconds": interval, "repeats": repeats, "samples": rows, "summary": aggregate,
        "evidence": str(directory.relative_to(ROOT)), "valid_resource_baseline": valid,
        "limitations": "ADB sampling adds overhead. Resource baseline only; launch, network, audiovisual and power-cycle tests require separate evidence. Unknown values remain null.",
    }
    write_json(directory / "summary.json", report)
    if label == "before":
        marker = ROOT / "audit" / f"baseline-{device.id}.json"
        # Keep the first baseline. An invalid one requires inspection, not replacement.
        if not marker.exists():
            write_json(marker, report)
    log("benchmark", device_id=device.id, label=label, path=str(directory.relative_to(ROOT)))
    return directory


def app_start(device: Device, package: str, repeats: int):
    package = package_name(package)
    component = device.text("cmd", "package", "resolve-activity", "--brief", "--user", "0", "-a", "android.intent.action.MAIN", "-c", "android.intent.category.LEANBACK_LAUNCHER", package).splitlines()[-1]
    if not re.fullmatch(r"[A-Za-z0-9_.$]+/[A-Za-z0-9_.$]+", component):
        raise SafetyError("No unambiguous TV launch activity found")
    directory = ROOT / "audit" / f"{stamp()}-app-start"
    directory.mkdir()
    for index in range(repeats):
        # Force-stop is explicit and scoped to the requested app; never clear app data.
        device.mutation("am", "force-stop", "--user", "0", package)
        time.sleep(3)
        result = device.shell("am", "start", "-W", "--user", "0", "-n", component, timeout=45)
        write_json(directory / f"run-{index + 1}.json", result)
        time.sleep(10)
        write_json(directory / f"gfx-{index + 1}.json", device.shell("dumpsys", "gfxinfo", package, "framestats"))
    write_json(directory / "method.json", {"package": package, "definition": "Process cold start using force-stop; warm filesystem cache. am -W TotalTime is not video readiness or power-on time. Gfx counters are cumulative and not an isolated jank benchmark."})
    return directory
