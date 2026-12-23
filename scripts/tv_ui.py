#!/usr/bin/env python3
"""Click an exact, observed Android UI label without printing screen contents."""
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

from common import adb_prefix, configured_serial


def snapshot():
    for attempt in range(4):
        try:
            subprocess.run(adb_prefix() + ['shell', 'uiautomator', 'dump', '/sdcard/sony-ui.xml'], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=12)
            data = subprocess.check_output(adb_prefix() + ['exec-out', 'cat', '/sdcard/sony-ui.xml'], stderr=subprocess.DEVNULL, timeout=6)
            return ET.fromstring(data)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            subprocess.run(['adb', 'connect', configured_serial()], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=6)
            time.sleep(1)
    raise RuntimeError('ADB unavailable while reading UI')


def click_exact(label):
    for attempt in range(4):
        root = snapshot()
        if any(n.get('package') == 'com.android.vpndialogs' for n in root.iter('node')):
            raise RuntimeError('VPN consent must be confirmed by the user on the television')
        matches = [n for n in root.iter('node') if n.get('text') == label]
        if not matches:
            matches = [n for n in root.iter('node') if n.get('content-desc') == label]
        if len(matches) == 1:
            x1, y1, x2, y2 = map(int, re.findall(r'\d+', matches[0].get('bounds')))
            result = subprocess.run(adb_prefix() + ['shell', 'input', 'tap', str((x1+x2)//2), str((y1+y2)//2)])
            if result.returncode:
                expected = {'停止': '启动', '启动': '停止'}.get(label)
                refreshed = snapshot()
                if not expected or not any(n.get('content-desc') == expected for n in refreshed.iter('node')):
                    raise RuntimeError('UI action result unknown; refused to repeat click')
            print('Clicked exact label:', label, flush=True)
            return
        time.sleep(.5)
    raise RuntimeError('UI label missing or ambiguous: ' + label)


if __name__ == '__main__':
    for label in sys.argv[1:]:
        click_exact(label)
