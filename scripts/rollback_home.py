#!/usr/bin/env python3
"""Restore the recorded launcher only; dry-run unless --apply is specified."""
from pathlib import Path
import os
import argparse
import json
import subprocess

ROOT = Path(__file__).resolve().parents[1]
RECOVERY = Path(os.environ.get("SONYTV_RECOVERY_DIR", ROOT))
FINGERPRINT = 'Sony/BRAVIA_UR3_CN/BRAVIA_UR3:10/QTG3.200305.006.S76/661881:user/release-keys'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    saved = json.loads((RECOVERY / 'private/launcher-activation.json').read_text())
    adb = ['adb', '-s', saved['serial'], 'shell']
    actual = subprocess.check_output(adb + ['getprop', 'ro.build.fingerprint'], text=True).strip()
    if actual != FINGERPRINT:
        raise SystemExit('Refusing rollback: different device fingerprint')
    state = {0: 'default-state', 1: 'enable'}[int(saved['old_enabled'])]
    commands = [adb + ['cmd', 'package', 'install-existing', '--user', '0', saved['old_package']],
                adb + ['pm', state, '--user', '0', saved['old_package']],
                adb + ['cmd', 'package', 'set-home-activity', '--user', '0', saved['old_home']],
                adb + ['input', 'keyevent', 'KEYCODE_HOME']]
    for command in commands:
        print(' '.join(command))
        if args.apply:
            subprocess.run(command, check=True)


if __name__ == '__main__':
    main()
