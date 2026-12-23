#!/usr/bin/env python3
"""Execute the user's recorded uninstall request in small, verified batches.

Preserve app data (-k) for rollback; never delete firmware partition files.
"""
from pathlib import Path
import os
import argparse
import hashlib
import json
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
RECOVERY = Path(os.environ.get("SONYTV_RECOVERY_DIR", ROOT))
JOURNAL = RECOVERY / 'private/change-journals/user0-uninstall-20261126.json'
BATCHES = {
    'dormant_professional': ['com.sony.dtv.b2b.vendorprotocol', 'com.sony.dtv.b2b.softap'],
    'sony_frontends': ['com.sony.dtv.appassistant', 'com.sony.dtv.notificationcenter'],
    'frontends': ['com.dangbei.TVHomeLauncher', 'com.ktcp.tvvideo', 'com.sony.dangbeimarket', 'com.sony.dtv.mysony'],
    'extras': ['com.sony.dtv.livingfit', 'com.sony.dtv.searchapp', 'com.jd.smartservicetwo',
               'com.tiktok.tv', 'com.mcat.tvd1', 'com.nvidia.geforcenow', 'com.ziison.tplayer'],
    'legacy': ['screnmirroring.com', 'com.github.kr328.clash', 'com.github.metacubex.clash.meta'],
}


def backup_path(recorded):
    """Resolve historical APK paths after moving a recovery archive."""
    path = Path(recorded)
    if RECOVERY == ROOT:
        return path
    for parent in path.parents:
        if parent.name == "apk-backup" and parent.parent.name == "private":
            relative = path.relative_to(parent)
            if ".." not in relative.parts:
                return RECOVERY / "private/apk-backup" / relative
    raise RuntimeError("Unrecognized backup location")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--batch', choices=BATCHES)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--restore', action='store_true')
    parser.add_argument('--package', choices=[p for values in BATCHES.values() for p in values])
    args = parser.parse_args()
    record = json.loads(JOURNAL.read_text())
    prefix = ['adb', '-s', record['serial']]

    def adb(*arguments):
        return subprocess.check_output(prefix + list(arguments), text=True, timeout=45).strip()

    def identity():
        if adb('shell', 'getprop', 'ro.build.fingerprint') != record['fingerprint']:
            raise RuntimeError('Wrong device; refused')

    def save():
        temp = JOURNAL.with_suffix('.tmp')
        temp.write_text(json.dumps(record, ensure_ascii=False, indent=2))
        temp.replace(JOURNAL)

    identity()
    if not record.get('authorization'):
        raise RuntimeError('Missing recorded user instruction')
    if not args.restore and not args.batch:
        parser.error('--batch or --restore required')
    if args.batch == 'legacy' and args.apply and not record.get('sfa_reboot_and_wake_verified'):
        raise RuntimeError('SFA reboot/wake checks must pass before removing old proxy apps')
    selected = [x for x in record['items'] if (x.get('attempted') if args.restore else x['package'] in BATCHES[args.batch])]
    if args.package:
        selected = [item for item in selected if item['package'] == args.package]
    for item in selected:
        package = item['package']
        if item.get('backup'):
            if hashlib.sha256(backup_path(item['backup']).read_bytes()).hexdigest() != item['backup_sha256']:
                raise RuntimeError('Recovery APK changed: ' + package)
        else:
            # Narrow exception: immutable vendor APK remains registered with PackageManager.
            expected = '/vendor/priv-app/VendorProtocol/VendorProtocol.apk'
            if package != 'com.sony.dtv.b2b.vendorprotocol' or not item.get('system_app') or item.get('system_apk_path') != expected:
                raise RuntimeError('No verified recovery method: ' + package)
            if 'package:' + expected + '=' + package not in adb('shell', 'pm', 'list', 'packages', '-f', '-u', package).splitlines():
                raise RuntimeError('Vendor recovery source changed')
            mounts = adb('shell', 'cat', '/proc/mounts').splitlines()
            if not any(line.split()[1] == '/vendor' and 'ro' in line.split()[3].split(',') for line in mounts):
                raise RuntimeError('Vendor recovery partition is not read-only')
            dump = adb('shell', 'dumpsys', 'package', package)
            if re.search(r'versionCode=(\d+)', dump)[1] != item['version_code']:
                raise RuntimeError('Vendor recovery version changed')
        identity()
        if args.restore:
            print('RESTORE', package, flush=True)
            if args.apply:
                if item['system_app']:
                    value = adb('shell', 'cmd', 'package', 'install-existing', '--user', '0', package)
                else:
                    value = adb('install', '--no-incremental', '-r', '--user', '0', str(backup_path(item['backup'])))
                before = int(re.search(r'enabled=(\d+)', item['before'])[1])
                restored_dump = adb('shell', 'dumpsys', 'package', package)
                restored_line = next(line for line in restored_dump.splitlines() if line.strip().startswith('User 0:'))
                restored_state = int(re.search(r'enabled=(\d+)', restored_line)[1])
                if restored_state != before:
                    adb('shell', 'pm', {0: 'default-state', 1: 'enable', 2: 'disable', 3: 'disable-user'}[before], '--user', '0', package)
                current = adb('shell', 'pm', 'list', 'packages', '--user', '0', package).splitlines()
                if 'package:' + package not in current:
                    raise RuntimeError('Restore not visible for user: ' + package)
                item['restored'] = True
                item['verified_uninstalled'] = False
                item['restore_verified'] = True
                save()
            continue
        if item.get('verified_uninstalled'):
            present = 'package:' + package in adb('shell', 'pm', 'list', 'packages', '--user', '0', package).splitlines()
            if not present:
                print('ALREADY UNINSTALLED', package)
                continue
            item['verified_uninstalled'] = False
            save()
        dump = adb('shell', 'dumpsys', 'package', package)
        if re.search(r'versionCode=(\d+)', dump)[1] != item['version_code']:
            raise RuntimeError('Version changed: ' + package)
        print('UNINSTALL current user; retain recovery data:', package, flush=True)
        if not args.apply:
            continue
        item['attempted'] = True
        item['restored'] = False
        save()
        result = adb('shell', 'pm', 'uninstall', '-k', '--user', '0', package)
        item['result'] = result
        save()
        installed = adb('shell', 'pm', 'list', 'packages', '--user', '0', package).splitlines()
        if result != 'Success' or 'package:' + package in installed:
            raise RuntimeError('Uninstall failed: ' + package)
        item['verified_uninstalled'] = True
        save()
    if args.apply:
        home = adb('shell', 'cmd', 'package', 'resolve-activity', '--brief', '-a', 'android.intent.action.MAIN', '-c', 'android.intent.category.HOME')
        if 'local.sony.minimalhome/.HomeActivity' not in home:
            raise RuntimeError('Default home verification failed')
        print('Batch complete; default home verified')


if __name__ == '__main__':
    main()
