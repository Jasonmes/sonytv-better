#!/usr/bin/env python3
"""Pull installed APKs read-only, inspect manifests, preserve rollback binaries."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from common import configured_serial
import re
import subprocess

from loguru import logger
from androguard.core.apk import APK
from lxml import etree

from probe_tv import EXPECTED, ROOT

ANDROID = "{http://schemas.android.com/apk/res/android}"


def inspect_apk(path: Path) -> dict:
    apk = APK(str(path))
    manifest = apk.get_android_manifest_xml()
    components = {}
    for kind in ["activity", "activity-alias", "service", "receiver", "provider"]:
        components[kind] = []
        for item in manifest.findall("application/" + kind):
            attrs = {k.removeprefix(ANDROID): v for k, v in item.attrib.items()}
            attrs["actions"] = [x.get(ANDROID + "name") for x in item.findall("intent-filter/action")]
            attrs["categories"] = [x.get(ANDROID + "name") for x in item.findall("intent-filter/category")]
            components[kind].append(attrs)
    return {
        "package": apk.get_package(), "label": apk.get_app_name(),
        "version": apk.get_androidversion_name(), "version_code": apk.get_androidversion_code(),
        "min_sdk": apk.get_min_sdk_version(), "target_sdk": apk.get_target_sdk_version(),
        "permissions": apk.get_permissions(), "components": components,
        "application": {k.removeprefix(ANDROID):v for k,v in manifest.find("application").attrib.items()},
        "uses_libraries": [{k.removeprefix(ANDROID):v for k,v in el.attrib.items()} for el in manifest.findall("application/uses-library")],
        "abis": sorted({n.split('/')[1] for n in apk.get_files() if n.startswith('lib/') and n.endswith('.so')}),
        "certificate_sha256": [hashlib.sha256(c).hexdigest() for c in apk.get_certificates_der_v2() + apk.get_certificates_der_v3()],
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "bytes": path.stat().st_size,
        "manifest_xml": etree.tostring(manifest, encoding="unicode", pretty_print=True),
    }


def main() -> None:
    logger.remove()
    os.umask(0o077)
    fp = subprocess.check_output(["adb", "-s", configured_serial(), "shell", "getprop ro.build.fingerprint"], text=True).strip()
    if fp != EXPECTED:
        raise SystemExit("Wrong device")
    baseline = Path((ROOT / "private/latest-baseline.txt").read_text())
    dest = ROOT / "private/apk-backup"
    meta = baseline / "apk-metadata"
    dest.mkdir(parents=True, exist_ok=True)
    meta.mkdir(exist_ok=True)
    rows = []
    for line in (baseline / "packages.txt").read_text().splitlines():
        match = re.fullmatch(r"package:(.+)=([^ =]+) versionCode:(\d+) uid:(\d+)", line)
        if not match:
            raise ValueError("Unexpected package-list format")
        remote, package, version, uid = match.groups()
        paths = subprocess.check_output(["adb", "-s", configured_serial(), "shell", "pm", "path", package], text=True).splitlines()
        package_dir = dest / package
        package_dir.mkdir(exist_ok=True)
        for number, entry in enumerate(paths):
            source = entry.removeprefix("package:").strip()
            path = package_dir / ("base.apk" if number == 0 else Path(source).name)
            if not path.exists():
                result = subprocess.run(["adb", "-s", configured_serial(), "pull", source, str(path)], capture_output=True, timeout=180)
                if result.returncode:
                    (meta / f"{package}.pull-error.txt").write_bytes(result.stdout + result.stderr)
                    print(f"UNREADABLE: {package}; retained package-manager evidence", flush=True)
                    break
            if number == 0:
                metadata_file = meta / f"{package}.json"
                if metadata_file.exists():
                    data = json.loads(metadata_file.read_text())
                else:
                    data = inspect_apk(path)
                    if data["package"] != package:
                        raise ValueError("APK identity mismatch")
                    xml = data.pop("manifest_xml")
                    (meta / f"{package}.xml").write_text(xml)
                    data.update({"uid": int(uid), "remote_path": remote, "backup_path": str(path)})
                    metadata_file.write_text(json.dumps(data, indent=2, ensure_ascii=False))
                rows.append({k: data[k] for k in ["package", "label", "version", "bytes"]})
                print(f"{len(rows):03d}: {package} | {data['label']}", flush=True)
    (baseline / "apk-index.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2))
    print("Complete:", len(rows), "APK manifests", flush=True)


if __name__ == "__main__":
    main()
