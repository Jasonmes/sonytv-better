"""Narrow reversible mutations, durable intent journal and exact-state rollback."""
import hashlib
from pathlib import Path
import re
import shutil

from common import ANIMATIONS, ROOT, Device, SafetyError, log, package_name, read_json, require_success, run, stamp, write_json

ENABLED_COMMANDS = {0: "default-state", 1: "enable", 2: "disable", 3: "disable-user", 4: "disable-until-used"}
PROTECTED = re.compile(
    r"(^android$|^com\.sony|^com\.android\.|^com\.google\.android\.|"
    r"systemui|settings|launcher|input|drm|widevine|media|audio|bluetooth|"
    r"network|permission|keychain|remote|netflix|youtube|nekohasekai|emotn)", re.I
)


def enabled_state(dump: str) -> int:
    match = re.search(r"User 0:[^\n]*\benabled=(\d+)", dump)
    if not match or int(match[1]) not in ENABLED_COMMANDS:
        raise SafetyError("Cannot determine exact original package enabled state")
    return int(match[1])


def add_entry(device: Device, entry: dict) -> tuple[dict, dict]:
    journal = device.journal()
    active = [item for item in journal["entries"] if item["key"] == entry["key"] and item["state"] != "restored"]
    if active:
        raise SafetyError("An active change for this key exists; inspect or roll it back first")
    entry.update({"created": stamp(), "state": "prepared"})
    journal["entries"].append(entry)
    device.save_journal(journal)  # Flush original state before touching the device.
    return journal, entry


def optimize(device: Device, scale: str, apply: bool) -> None:
    current = device.settings("global")
    for key in ANIMATIONS:
        print(f"{key}: {current.get(key, '<absent>')} -> {scale}")
    if not apply:
        print("Dry-run: no TV settings changed")
        return
    device.require_backup_baseline()
    # Capture every original before the first mutation, including absent keys.
    originals = {key: current.get(key) for key in ANIMATIONS}
    write_json(device.backup / f"{stamp()}-pre-animation.json", originals)
    for key in ANIMATIONS:
        old = current.get(key)
        if old == scale:
            continue
        journal, entry = add_entry(device, {
            "kind": "setting", "key": key, "old": old, "new": scale,
            "rollback": ["settings", "delete", "global", key] if old is None else ["settings", "put", "global", key, old],
        })
        device.mutation("settings", "put", "global", key, scale)
        if device.settings("global").get(key) != scale:
            raise SafetyError("Animation readback mismatch; preserved journal supports rollback")
        entry["state"] = "applied"
        device.save_journal(journal)


def validate_plan(plan: dict, device: Device, apply: bool) -> list[str]:
    if plan.get("device_id") != device.id:
        raise SafetyError("Debloat plan is not bound to this audited device")
    if apply and (plan.get("approved_by_user") is not True or not plan.get("confirmation_reference")):
        raise SafetyError("User confirmation of this concrete debloat plan must be recorded first")
    protected = set(device.config.get("packages", {}).values())
    names = []
    for item in plan.get("packages", []):
        name = package_name(item["package"])
        if name in names:
            raise SafetyError("Duplicate package in plan")
        if name in protected or PROTECTED.search(name):
            raise SafetyError("A protected package is in the plan; it will not be changed")
        if not item.get("reason") or not item.get("dependency_evidence") or item.get("dependencies_reviewed") is not True:
            raise SafetyError("Every package requires an explicit reason and reviewed dependency evidence")
        names.append(name)
    return names


def debloat(device: Device, plan_path: Path, apply: bool) -> None:
    plan = read_json(plan_path)
    names = validate_plan(plan, device, apply)
    if not names:
        print("Empty plan; no apps selected")
        return
    if apply:
        device.require_backup_baseline()
    # Preflight the full batch before making changes.
    states = {}
    for name in names:
        dump = device.text("dumpsys", "package", name)
        uid = re.search(r"\buserId=(\d+)", dump)
        if not uid or int(uid[1]) < 10000 or "sharedUser=" in dump or "sharedUserId=" in dump:
            raise SafetyError("Unknown/system/shared UID package requires deeper dependency review")
        states[name] = enabled_state(dump)
        print(f"{name}: enabled={states[name]} -> disable-user (data preserved)")
    if not apply:
        print("Dry-run: no packages changed")
        return
    write_json(device.backup / f"{stamp()}-approved-plan.json", plan)
    for name, old in states.items():
        if old in (2, 3, 4):
            log("skip-already-disabled", device_id=device.id, package=name, enabled=old)
            continue
        journal, entry = add_entry(device, {
            "kind": "package", "key": name, "old": old, "new": 3,
            "rollback": ["pm", ENABLED_COMMANDS[old], "--user", "0", name],
        })
        device.mutation("pm", "disable-user", "--user", "0", name)
        if enabled_state(device.text("dumpsys", "package", name)) != 3:
            raise SafetyError("Package enabled-state readback mismatch")
        entry["state"] = "applied"
        device.save_journal(journal)


def install_singbox(device: Device, apk: Path, expected_sha256: str, apply: bool) -> None:
    if not apk.is_file() or apk.suffix.lower() != ".apk":
        raise SafetyError("A local official APK is required")
    digest = hashlib.sha256(apk.read_bytes()).hexdigest()
    if not re.fullmatch(r"[a-fA-F0-9]{64}", expected_sha256) or digest != expected_sha256.lower():
        raise SafetyError("APK SHA-256 mismatch")
    aapt, apksigner = shutil.which("aapt"), shutil.which("apksigner")
    if not aapt or not apksigner:
        raise SafetyError("Android build-tools aapt and apksigner are required for package/signature verification")
    signature = run([apksigner, "verify", "--verbose", "--print-certs", str(apk)])
    badging = run([aapt, "dump", "badging", str(apk)])
    write_json(ROOT / "audit" / f"{stamp()}-sfa-apk.json", {"sha256": digest, "signature": signature, "badging": badging})
    require_success(signature, "APK signature")
    text = require_success(badging, "APK metadata")
    package_match = re.search(r"^package: name='([^']+)'", text, re.M)
    min_sdk = re.search(r"^sdkVersion:'(\d+)'", text, re.M)
    if not package_match or package_match[1] != "io.nekohasekai.sfa" or not min_sdk:
        raise SafetyError("APK is not the expected official SFA package")
    if int(min_sdk[1]) > int(device.identity["ro.build.version.sdk"]):
        raise SafetyError("APK requires a newer Android version")
    native = re.search(r"^native-code: (.+)$", text, re.M)
    if native:
        supported = set(device.identity["ro.product.cpu.abilist"].split(","))
        if not supported.intersection(re.findall(r"'([^']+)'", native[1])):
            raise SafetyError("APK ABI does not match the TV")
    name = package_match[1]
    existing = device.text("pm", "list", "packages", "--user", "0", name)
    if f"package:{name}" in existing.splitlines():
        raise SafetyError("SFA already exists; inspect/export its current configuration before any update")
    print(f"Verified APK structure/signature, package={name}, sha256={digest}")
    print("Hash provenance must come from the official release; a self-computed hash alone is not publisher authentication")
    if not apply:
        print("Dry-run: APK not installed")
        return
    device.require_backup_baseline()
    journal, entry = add_entry(device, {
        "kind": "install", "key": name, "old": None, "new": "installed", "sha256": digest,
        "rollback": ["pm", "disable-user", "--user", "0", name],
        "rollback_scope": "Disable only; retain new app and user data. No automatic uninstall.",
    })
    log("install-start", device_id=device.id, package=name, sha256=digest)
    result = run([device.adb, "-s", device.serial, "install", "--user", "0", str(apk)], timeout=180)
    write_json(ROOT / "logs" / f"{stamp()}-install.json", result)
    require_success(result, "SFA install")
    if "Success" not in result["stdout"]:
        raise SafetyError("Install did not report success")
    entry["state"] = "applied"
    device.save_journal(journal)
    print("SFA installed. VPN consent, local profile import and start/stop still require device validation.")


def rollback(device: Device, apply: bool) -> None:
    journal = device.journal()
    for entry in reversed(journal["entries"]):
        if entry["state"] == "restored":
            continue
        if entry["kind"] == "setting":
            current = device.settings("global").get(entry["key"])
        elif entry["kind"] == "package":
            current = enabled_state(device.text("dumpsys", "package", entry["key"]))
        elif entry["kind"] == "install":
            present = device.text("pm", "list", "packages", "--user", "0", entry["key"])
            current = "installed" if f"package:{entry['key']}" in present.splitlines() else None
        else:
            raise SafetyError("Unknown journal entry kind")
        if current == entry["old"]:
            if apply:
                entry["state"] = "restored"
                device.save_journal(journal)
            continue
        if current != entry["new"]:
            raise SafetyError("State changed outside this workflow; refusing to overwrite it")
        # Derive the command from validated journal fields; do not execute arbitrary journal commands.
        if entry["kind"] == "setting":
            if entry["key"] not in ANIMATIONS:
                raise SafetyError("Unknown setting in journal")
            old = entry["old"]
            if old is not None and not re.fullmatch(r"\d+(?:\.\d+)?", old):
                raise SafetyError("Unexpected original animation value")
            command = ["settings", "delete", "global", entry["key"]] if old is None else ["settings", "put", "global", entry["key"], old]
        else:
            name = package_name(entry["key"])
            state = 3 if entry["kind"] == "install" else entry["old"]
            if state not in ENABLED_COMMANDS:
                raise SafetyError("Unknown original enabled state")
            command = ["pm", ENABLED_COMMANDS[state], "--user", "0", name]
        print("Restore:", " ".join(command))
        if apply:
            device.mutation(*command)
            if entry["kind"] == "setting":
                actual = device.settings("global").get(entry["key"])
                expected = entry["old"]
            else:
                actual = enabled_state(device.text("dumpsys", "package", entry["key"]))
                expected = 3 if entry["kind"] == "install" else entry["old"]
            if actual != expected:
                raise SafetyError("Rollback readback failed")
            entry["state"] = "restored"
            entry["restored_at"] = stamp()
            device.save_journal(journal)
