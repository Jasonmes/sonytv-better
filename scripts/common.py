"""Local-only ADB primitives. No shell interpolation and no secret output to console."""
from __future__ import annotations

import fcntl
from functools import lru_cache
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import time
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
ANIMATIONS = ("window_animation_scale", "transition_animation_scale", "animator_duration_scale")
PACKAGE_RE = re.compile(r"[a-zA-Z][a-zA-Z0-9_]*(?:\.[a-zA-Z0-9_]+)+\Z")


class SafetyError(RuntimeError):
    pass


def stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")


def initialize() -> None:
    os.umask(0o077)
    for name in ("audit", "backups", "config/private", "logs", "reports"):
        path = ROOT / name
        path.mkdir(parents=True, exist_ok=True)
        path.chmod(0o700)


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8") as stream:
        stream.write(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    tmp.chmod(0o600)
    tmp.replace(path)


def read_json(path: Path) -> dict:
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def log(event: str, **fields: object) -> None:
    path = ROOT / "logs/actions.jsonl"
    if path.exists() and path.stat().st_size > 2 * 1024 * 1024:
        for index in (3, 2, 1):
            source = path if index == 1 else path.with_suffix(f".jsonl.{index - 1}")
            if source.exists():
                source.replace(path.with_suffix(f".jsonl.{index}"))
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"time": stamp(), "event": event, **fields}, ensure_ascii=False) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def run(args: list[str], timeout: int = 30) -> dict:
    started = time.monotonic()
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)
        data = {"rc": result.returncode, "stdout": result.stdout, "stderr": result.stderr}
    except subprocess.TimeoutExpired as exc:
        def decode(value):
            return value.decode(errors="replace") if isinstance(value, bytes) else value or ""
        data = {"rc": 124, "stdout": decode(exc.stdout), "stderr": decode(exc.stderr), "timeout": True}
    except OSError as exc:
        data = {"rc": 127, "stdout": "", "stderr": str(exc)}
    data["host_elapsed_seconds"] = round(time.monotonic() - started, 4)
    # Bound saved output; explicitly flag incomplete raw captures.
    for field in ("stdout", "stderr"):
        if len(data[field]) > 4 * 1024 * 1024:
            data[field] = data[field][:4 * 1024 * 1024]
            data["truncated"] = True
    return data


def require_success(result: dict, operation: str) -> str:
    text = result["stdout"] + result["stderr"]
    if result["rc"] or result.get("truncated") or re.search(
        r"Permission denied|SecurityException|Error:|Exception occurred|Unknown command|Can't find service", text, re.I
    ):
        # Detail is saved locally by the caller, not copied into public output.
        raise SafetyError(f"{operation} failed; inspect local audit/log evidence")
    return result["stdout"].strip()


def package_name(value: str) -> str:
    if not PACKAGE_RE.fullmatch(value):
        raise SafetyError("Invalid Android package name")
    return value


def local_endpoint(value: str) -> str:
    match = re.fullmatch(r"([0-9.]+):([0-9]+)", value)
    if not match:
        raise SafetyError("Use an explicit LAN IPv4:port address")
    address = ipaddress.IPv4Address(match[1])
    networks = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16")
    if not any(address in ipaddress.ip_network(net) for net in networks):
        raise SafetyError("Only LAN addresses are permitted")
    if not 1 <= int(match[2]) <= 65535:
        raise SafetyError("Invalid port")
    return value


@lru_cache(maxsize=1)
def configured_serial() -> str:
    """Reuse the Sony TV chosen by tvctl connect for the entire script run."""
    path = ROOT / "config/private/device.json"
    serial = read_json(path).get("adb_serial") if path.exists() else None
    if not isinstance(serial, str) or not serial.strip():
        raise SafetyError("Select an authorized TV first with scripts/connect.sh")
    return serial


def adb_prefix() -> list[str]:
    return ["adb", "-s", configured_serial()]


class Device:
    def __init__(self, serial: str | None = None):
        self.adb = shutil.which("adb")
        if not self.adb:
            raise SafetyError("ADB is not installed")
        config = ROOT / "config/private/device.json"
        self.config = read_json(config) if config.exists() else {}
        preferred = serial or self.config.get("adb_serial")
        result = run([self.adb, "devices", "-l"])
        write_json(ROOT / "audit/last-adb-devices.json", result)
        require_success(result, "adb devices")
        candidates = []
        for line in result["stdout"].splitlines()[1:]:
            fields = line.split()
            if len(fields) > 1 and fields[1] == "device":
                candidates.append(fields[0])
        if preferred:
            if preferred not in candidates:
                raise SafetyError("Configured device is not connected/authorized")
            self.serial = preferred
        elif len(candidates) == 1:
            self.serial = candidates[0]
        else:
            raise SafetyError("No uniquely selected authorized ADB device; inspect audit/last-adb-devices.json")
        self.identity = {key: self.text("getprop", key) for key in (
            "ro.product.manufacturer", "ro.product.model", "ro.serialno", "ro.boot.serialno",
            "ro.build.fingerprint", "ro.product.cpu.abilist", "ro.build.version.sdk"
        )}
        self.identity["adb_serial"] = self.serial
        if self.identity["ro.product.manufacturer"].casefold() not in ("sony", "sony corporation"):
            raise SafetyError("Selected device is not identified as Sony; no device operation performed")
        features = self.text("pm", "list", "features")
        if "android.software.leanback" not in features and "android.hardware.type.television" not in features:
            raise SafetyError("Selected device does not advertise Android TV features")
        if self.text("am", "get-current-user") != "0":
            raise SafetyError("This workflow currently supports the TV owner user 0 only")
        stable = {k: v for k, v in self.identity.items() if k != "adb_serial"}
        if not stable["ro.serialno"] and not stable["ro.boot.serialno"]:
            stable["adb_serial"] = self.serial
        self.id = hashlib.sha256(json.dumps(stable, sort_keys=True).encode()).hexdigest()[:24]
        write_json(ROOT / "audit/last-device.json", {"device_id": self.id, **self.identity})
        self.backup = ROOT / "backups" / self.id
        self.backup.mkdir(exist_ok=True)

    def shell(self, *args: str, timeout: int = 30) -> dict:
        # ADB shell parses remotely, so quote every token even without a host shell.
        return run([self.adb, "-s", self.serial, "shell", shlex.join(args)], timeout)

    def text(self, *args: str, timeout: int = 30) -> str:
        result = self.shell(*args, timeout=timeout)
        if result["rc"] or result.get("truncated"):
            write_json(ROOT / "logs/last-command-error.json", {"args": args, **result})
        return require_success(result, args[0])

    def mutation(self, *args: str) -> str:
        log("mutation-start", device_id=self.id, args=args)
        result = self.shell(*args)
        write_json(ROOT / "logs" / f"{stamp()}-mutation.json", {"args": args, **result})
        log("mutation-finish", device_id=self.id, rc=result["rc"])
        return require_success(result, args[0])

    def settings(self, namespace: str) -> dict[str, str]:
        output = self.text("settings", "list", namespace)
        return dict(line.split("=", 1) for line in output.splitlines() if "=" in line)

    def journal(self) -> dict:
        path = self.backup / "changes.json"
        return read_json(path) if path.exists() else {"device_id": self.id, "entries": []}

    def save_journal(self, journal: dict) -> None:
        write_json(self.backup / "changes.json", journal)

    def require_backup_baseline(self) -> dict:
        manifest_path = self.backup / "manifest.json"
        if not manifest_path.exists():
            raise SafetyError("Run backup.sh before changes")
        manifest = read_json(manifest_path)
        if manifest.get("device_id") != self.id or not manifest.get("complete"):
            raise SafetyError("A complete metadata backup for this device is required")
        directory = ROOT / manifest["metadata_directory"]
        for name, expected in manifest["sha256"].items():
            if hashlib.sha256((directory / name).read_bytes()).hexdigest() != expected:
                raise SafetyError("Metadata backup integrity check failed")
        baseline_path = ROOT / "audit" / f"baseline-{self.id}.json"
        baseline = read_json(baseline_path) if baseline_path.exists() else {}
        if baseline.get("device_id") != self.id or not baseline.get("valid_resource_baseline"):
            raise SafetyError("Run benchmark.sh --label before to collect three real resource samples")
        return manifest


def acquire_lock():
    lock = (ROOT / "logs/workflow.lock").open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        raise SafetyError("Another TV workflow is running") from exc
    return lock
