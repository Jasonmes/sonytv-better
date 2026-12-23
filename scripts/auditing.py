"""Read-only host/TV inventory and metadata backup."""
from pathlib import Path
import hashlib
import shutil

from common import ROOT, ANIMATIONS, Device, SafetyError, log, package_name, run, stamp, write_json

AUDIT_COMMANDS = {
    "properties": ["getprop"],
    "selinux": ["getenforce"],
    "packages-all": ["pm", "list", "packages", "-f", "-U", "--user", "0"],
    "packages-system": ["pm", "list", "packages", "-s", "-e", "--user", "0"],
    "packages-disabled": ["pm", "list", "packages", "-d", "--user", "0"],
    "package-dependencies": ["dumpsys", "package"],
    "home": ["cmd", "package", "resolve-activity", "--brief", "--user", "0", "-a", "android.intent.action.MAIN", "-c", "android.intent.category.HOME"],
    "home-candidates": ["cmd", "package", "query-activities", "--brief", "--user", "0", "-a", "android.intent.action.MAIN", "-c", "android.intent.category.HOME"],
    "boot-receivers": ["cmd", "package", "query-receivers", "--brief", "--user", "0", "-a", "android.intent.action.BOOT_COMPLETED"],
    "storage": ["df", "-k", "/data", "/sdcard"],
    "shared-storage-sizes": ["du", "-k", "-d", "1", "/sdcard"],
    "temporary-file-list": ["ls", "-la", "/data/local/tmp"],
    "diskstats-service": ["dumpsys", "diskstats"],
    "disk-counters": ["cat", "/proc/diskstats"],
    "memory": ["cat", "/proc/meminfo"],
    "pss": ["dumpsys", "meminfo"],
    "cpu": ["dumpsys", "cpuinfo"],
    "processes": ["ps", "-A"],
    "activity-processes": ["dumpsys", "activity", "processes"],
    "display-hdr": ["dumpsys", "display"],
    "hdmi": ["dumpsys", "hdmi_control"],
    "tv-inputs": ["dumpsys", "tv_input"],
    "input-devices": ["dumpsys", "input"],
    "audio": ["dumpsys", "audio"],
    "drm": ["dumpsys", "media.drm"],
    "power": ["dumpsys", "power"],
    "thermal": ["dumpsys", "thermalservice"],
    "connectivity": ["dumpsys", "connectivity"],
    "dns": ["dumpsys", "dnsresolver"],
    "net-counters": ["cat", "/proc/net/dev"],
    "alarms": ["dumpsys", "alarm"],
    "jobs": ["dumpsys", "jobscheduler"],
    "boot-events": ["logcat", "-b", "events", "-d", "-t", "1500"],
    "uptime": ["cat", "/proc/uptime"],
}


def host_audit() -> Path:
    directory = ROOT / "audit" / f"{stamp()}-host"
    directory.mkdir()
    commands = {
        "macos": ["sw_vers"], "architecture": ["uname", "-m"],
        "adb-version": ["adb", "version"], "adb-devices": ["adb", "devices", "-l"],
        "adb-mdns": ["adb", "mdns", "services"],
        "java": ["/usr/libexec/java_home", "-V"],
        "disk": ["df", "-k", str(ROOT)],
        "route": ["route", "-n", "get", "default"],
        "adb-listener": ["lsof", "-nP", "-iTCP:5037", "-sTCP:LISTEN"],
    }
    for name, args in commands.items():
        write_json(directory / f"{name}.json", {"command": args, **run(args)})
    write_json(directory / "tools.json", {name: shutil.which(name) for name in (
        "adb", "python3", "java", "javac", "gradle", "sdkmanager", "aapt", "apksigner", "git"
    )})
    log("host-audit", path=str(directory.relative_to(ROOT)))
    return directory


def audit(device: Device) -> Path:
    directory = ROOT / "audit" / f"{stamp()}-device"
    directory.mkdir()
    write_json(directory / "identity.json", {"device_id": device.id, **device.identity})
    for name, args in AUDIT_COMMANDS.items():
        print(f"Read-only audit: {name}", flush=True)
        write_json(directory / f"{name}.json", {"command": args, **device.shell(*args, timeout=45)})
    write_json(directory / "animations.json", {key: device.text("settings", "get", "global", key) for key in ANIMATIONS})
    log("device-audit", device_id=device.id, path=str(directory.relative_to(ROOT)))
    return directory


def backup(device: Device, packages: list[str]) -> Path:
    manifest_path = device.backup / "manifest.json"
    if manifest_path.exists():
        from common import read_json
        manifest = read_json(manifest_path)
        if not manifest.get("complete"):
            raise SafetyError("Existing incomplete backup requires inspection; original files are preserved")
    else:
        directory = device.backup / (stamp() + "-metadata")
        directory.mkdir()
        saved = {}
        for namespace in ("global", "secure", "system"):
            values = device.settings(namespace)
            write_json(directory / f"settings-{namespace}.json", values)
            saved[namespace] = values
        package_dump = device.text("dumpsys", "package", timeout=45)
        (directory / "packages.txt").write_text(package_dump, encoding="utf-8")
        home = device.text("cmd", "package", "resolve-activity", "--brief", "--user", "0", "-a", "android.intent.action.MAIN", "-c", "android.intent.category.HOME")
        manifest = {
            "device_id": device.id, "identity": device.identity, "created": stamp(),
            "metadata_directory": str(directory.relative_to(ROOT)),
            "original_home_resolution": home,
            "original_animation_settings": {k: saved["global"].get(k) for k in ANIMATIONS},
            "complete": True, "scope": "readable settings and package metadata ONLY",
            "unavailable": ["private app data", "login tokens", "DRM keys", "system partition image", "complete Sony calibration/channel/settings data"],
        }
        manifest["sha256"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in directory.iterdir() if p.is_file()}
        write_json(manifest_path, manifest)
    for name in packages:
        package = package_name(name)
        target = device.backup / "apks" / (stamp() + "-" + package)
        target.mkdir(parents=True)
        paths = device.text("pm", "path", package).splitlines()
        if not paths or any(not path.startswith("package:/") for path in paths):
            raise SafetyError("Could not resolve APK paths")
        hashes = {}
        for index, line in enumerate(paths):
            remote = line.removeprefix("package:")
            local = target / f"{index:02d}-{Path(remote).name}"
            result = run([device.adb, "-s", device.serial, "pull", remote, str(local)], timeout=180)
            write_json(target / f"{index:02d}-pull.json", result)
            if result["rc"] or not local.exists():
                raise SafetyError("APK pull failed; incomplete capture preserved")
            hashes[local.name] = hashlib.sha256(local.read_bytes()).hexdigest()
        write_json(target / "manifest.json", {"package": package, "sha256": hashes, "includes_app_data": False})
    log("metadata-backup", device_id=device.id, manifest=str(manifest_path.relative_to(ROOT)))
    return manifest_path
