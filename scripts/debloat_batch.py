#!/usr/bin/env python3
"""Dry-run by default; apply only a reviewed batch with an explicit approval record.

No uninstall, settings, filesystem deletion or arbitrary package arguments exist.
Rollback restores the exact prior enabled state, including default (0).
"""
from __future__ import annotations
import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
from common import configured_serial
import re
import subprocess

from probe_tv import EXPECTED, ROOT

STATES = {0: "default-state", 1: "enable", 2: "disable", 3: "disable-user", 4: "disable-until-used"}


def adb(*args: str) -> str:
    result = subprocess.run(["adb", "-s", configured_serial(), *args], capture_output=True, text=True, timeout=35)
    if result.returncode:
        raise RuntimeError("ADB command failed: " + " ".join(args[:4]))
    return result.stdout.strip()


def identity() -> None:
    if adb("shell", "getprop", "ro.build.fingerprint") != EXPECTED:
        raise RuntimeError("Device fingerprint mismatch; refused")


def state(package: str) -> tuple[int, str]:
    dump = adb("shell", "dumpsys", "package", package)
    match = re.search(r"User 0: [^\n]* installed=true [^\n]* enabled=(\d+)", dump)
    version = re.search(r"versionCode=(\d+)", dump)
    if not match or not version:
        raise RuntimeError("Cannot determine installed package state: " + package)
    return int(match[1]), version[1]


def health() -> dict:
    identity()
    result = {}
    for name, args in {
        "settings": ["shell","cmd","package","resolve-activity","--brief","-a","android.settings.SETTINGS"],
        "home": ["shell","cmd","package","resolve-activity","--brief","-a","android.intent.action.MAIN","-c","android.intent.category.HOME"],
        "network": ["shell","ip","addr","show","eth0"],
    }.items():
        value = adb(*args)
        result[name] = value
        if name in {"settings","home"} and ("No activity" in value or "/" not in value or "ResolverActivity" in value):
            raise RuntimeError("Required activity is not resolvable: " + name)
        if name == "network" and f"inet {configured_serial().split(':')[0]}/" not in value:
            raise RuntimeError("Expected Ethernet address missing")
    return result


def restore_record(record: dict) -> None:
    for item in reversed(record["items"]):
        # Include attempted writes: command success may have been lost on disconnect.
        if not item.get("attempted"):
            continue
        identity()
        _, current_version = state(item["package"])
        if current_version != item["version"]:
            raise RuntimeError("Package changed since journal; inspect before rollback")
        adb("shell","pm",STATES[item["before"]],"--user","0",item["package"])
        if state(item["package"])[0] != item["before"]:
            raise RuntimeError("Rollback state mismatch: " + item["package"])


def main() -> None:
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", choices=["A","B","C"])
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--approval", type=Path)
    parser.add_argument("--rollback", type=Path)
    args = parser.parse_args()
    identity()
    if args.rollback:
        record = json.loads(args.rollback.read_text())
        if record.get("serial") != configured_serial() or record.get("fingerprint") != EXPECTED:
            raise RuntimeError("Rollback journal is for a different device")
        restore_record(record)
        print("Rollback verified")
        return
    if not args.batch:
        parser.error("--batch is required")
    plan_path = ROOT / "reports/app-classification.json"
    plan_bytes = plan_path.read_bytes()
    plan_hash = hashlib.sha256(plan_bytes).hexdigest()
    rows = [r for r in json.loads(plan_bytes) if r["class"] == "DISABLE" and r["batch"] == args.batch]
    if not rows:
        raise RuntimeError("Reviewed batch is empty")
    print("Plan SHA256:", plan_hash)
    record = {"serial":configured_serial(),"fingerprint":EXPECTED,"plan_sha256":plan_hash,"batch":args.batch,"items":[]}
    for row in rows:
        package = row["package"]
        if not re.fullmatch(r"[a-zA-Z0-9_.]+",package):raise RuntimeError("Invalid package ID")
        before, version = state(package)
        if not row["baseline"] or row["uid"] < 10000:
            raise RuntimeError("Core/shared system UID or new package cannot be debloated")
        if not row["apk_backup"] or not Path(row["apk_backup"]).is_file():
            raise RuntimeError("APK recovery binary missing: " + package)
        meta_path = Path((ROOT/"private/latest-baseline.txt").read_text())/"apk-metadata"/(package+".json")
        meta = json.loads(meta_path.read_text())
        if hashlib.sha256(Path(row["apk_backup"]).read_bytes()).hexdigest() != meta["sha256"]:
            raise RuntimeError("Backup integrity check failed: " + package)
        if version != str(meta["version_code"]):raise RuntimeError("Package version changed since review")
        record["items"].append({"package":package,"before":before,"version":version,"attempted":False})
        print("WOULD disable-user:",package,"previous enabled=",before)
    health()
    if not args.apply:
        print("Dry run only; no state changed")
        return
    if not args.approval:
        raise RuntimeError("--apply requires a local record of the user's explicit approval")
    approval = json.loads(args.approval.read_text())
    if approval.get("plan_sha256") != plan_hash or args.batch not in approval.get("approved_batches",[]):
        raise RuntimeError("Approval does not match this plan and batch")
    if not approval.get("user_message"):
        raise RuntimeError("Explicit user confirmation is missing")
    if args.batch in {"B","C"} and not approval.get("prerequisites_passed",{}).get(args.batch):
        raise RuntimeError("Batch prerequisite functional checks have not been recorded")
    directory = ROOT/"private/change-journals";directory.mkdir(parents=True,exist_ok=True)
    journal = directory/(datetime.now().strftime("%Y%m%d-%H%M%S")+"-"+args.batch+".json")
    def save() -> None:
        temporary=journal.with_suffix(".tmp");temporary.write_text(json.dumps(record,ensure_ascii=False,indent=2));temporary.replace(journal)
    save()
    try:
        for item in record["items"]:
            identity()
            item["attempted"]=True;save()
            adb("shell","pm","disable-user","--user","0",item["package"])
            if state(item["package"])[0] != 3:raise RuntimeError("Disable verification failed")
            item["verified"]=True;save()
        record["health"]=health();save()
    except Exception:
        record["failed"]=True;save()
        restore_record(record)
        record["rolled_back"]=True;save()
        raise
    print("Batch disabled and basic checks passed; TV/HDMI/remote/playback verification still required.")
    print("Journal:",journal)


if __name__ == "__main__":main()
