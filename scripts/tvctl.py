#!/usr/bin/env python3
"""Entry point for the local Sony TV workflow. See README for staged execution."""
import argparse
from pathlib import Path
import sys

from common import ROOT, Device, SafetyError, acquire_lock, initialize, local_endpoint, log, run, stamp, write_json
from auditing import audit, backup, host_audit
from changes import debloat, install_singbox, optimize, rollback
from measurements import app_start, benchmark


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    connect = commands.add_parser("connect")
    connect.add_argument("endpoint", nargs="?")
    a = commands.add_parser("audit")
    a.add_argument("--host-only", action="store_true")
    b = commands.add_parser("backup")
    b.add_argument("--apk-package", action="append", default=[])
    o = commands.add_parser("optimize")
    o.add_argument("--scale", choices=["0", "0.5", "1"], default="0")
    d = commands.add_parser("debloat")
    d.add_argument("--plan", type=Path, default=ROOT / "config/debloat.example.json")
    i = commands.add_parser("install-singbox")
    i.add_argument("--apk", type=Path, required=True)
    i.add_argument("--sha256", required=True)
    r = commands.add_parser("rollback")
    for sub in (o, d, i, r):
        group = sub.add_mutually_exclusive_group()
        group.add_argument("--apply", action="store_true")
        group.add_argument("--dry-run", action="store_true", help="default")
    m = commands.add_parser("benchmark")
    m.add_argument("--label", choices=["before", "after", "observation"], default="before")
    m.add_argument("--repeats", type=int, choices=range(3, 11), default=3)
    m.add_argument("--interval", type=int, choices=range(5, 31), default=10)
    m.add_argument("--conditions", required=True, help="TV power/warmup, home screen, network, proxy, picture mode, temperature notes")
    m.add_argument("--launch-package", help="Explicit process-cold start test; stops only this app, keeps login data")
    return cli


def connect(endpoint):
    if endpoint:
        result = run(["adb", "connect", local_endpoint(endpoint)], timeout=15)
        write_json(ROOT / "audit" / f"{stamp()}-connect.json", result)
        if result["rc"] or "failed" in result["stdout"].lower() or "unable" in result["stdout"].lower():
            raise SafetyError("ADB connection failed; see local audit evidence")
    device = Device(endpoint)
    write_json(ROOT / "config/private/device.json", {**device.config, "adb_serial": device.serial})
    print(f"Authorized Sony TV selected: {device.identity['ro.product.model']}; device_id={device.id}")


def main():
    args = parser().parse_args()
    initialize()
    lock = acquire_lock()
    try:
        log("command-start", command=args.command)
        if args.command == "connect":
            connect(args.endpoint)
            return
        if args.command == "audit" and args.host_only:
            print(host_audit())
            return
        device = Device()
        if args.command == "audit":
            print(audit(device))
        elif args.command == "backup":
            print(backup(device, args.apk_package))
        elif args.command == "optimize":
            optimize(device, args.scale, args.apply)
        elif args.command == "debloat":
            debloat(device, args.plan, args.apply)
        elif args.command == "install-singbox":
            install_singbox(device, args.apk, args.sha256, args.apply)
        elif args.command == "rollback":
            rollback(device, args.apply)
        elif args.command == "benchmark":
            if args.launch_package:
                print(app_start(device, args.launch_package, args.repeats))
            else:
                print(benchmark(device, args.label, args.repeats, args.interval, args.conditions))
        log("command-complete", command=args.command)
    finally:
        lock.close()


if __name__ == "__main__":
    try:
        main()
    except (SafetyError, OSError, ValueError, KeyError) as exc:
        initialize()
        log("command-failed", error_type=type(exc).__name__, error=str(exc))
        print(f"STOP: {exc}", file=sys.stderr)
        sys.exit(2)
