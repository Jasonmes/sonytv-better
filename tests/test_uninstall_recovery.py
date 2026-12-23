"""Regression checks for two failures observed during the real vendor rollback rehearsal."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('uninstall_reviewed', ROOT / 'scripts/uninstall_reviewed.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
PKG = 'com.sony.dtv.b2b.vendorprotocol'
APK = '/vendor/priv-app/VendorProtocol/VendorProtocol.apk'


class UninstallRecoveryTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.journal = Path(self.temp.name) / 'journal.json'
        self.installed = True
        self.calls = []
        self.journal.write_text(json.dumps({'serial': '192.0.2.10:5555', 'fingerprint': 'verified-test-fingerprint',
            'authorization': 'Fixture only; no device connection', 'items': [{'package': PKG, 'system_app': True,
            'system_apk_path': APK, 'backup': None, 'version_code': '80003', 'before': 'User 0: installed=true enabled=2',
            'attempted': True, 'verified_uninstalled': True}]}))

    def tearDown(self):
        self.temp.cleanup()

    def adb(self, args, **kwargs):
        self.assertEqual(args[:3], ['adb', '-s', '192.0.2.10:5555'])
        a = args[3:]
        self.calls.append(a)
        if a == ['shell', 'getprop', 'ro.build.fingerprint']:
            return 'verified-test-fingerprint'
        if a == ['shell', 'pm', 'list', 'packages', '-f', '-u', PKG]:
            return f'package:{APK}={PKG}'
        if a == ['shell', 'cat', '/proc/mounts']:
            return '/dev/block/dm-1 /vendor ext4 ro,seclabel 0 0'
        if a == ['shell', 'dumpsys', 'package', PKG]:
            return f'versionCode=80003\nUser 0: installed={str(self.installed).lower()} enabled=2'
        if a == ['shell', 'cmd', 'package', 'install-existing', '--user', '0', PKG]:
            self.installed = True
            return 'Package installed for user: 0'
        if a == ['shell', 'pm', 'list', 'packages', '--user', '0', PKG]:
            return 'package:' + PKG if self.installed else ''
        if a == ['shell', 'pm', 'uninstall', '-k', '--user', '0', PKG]:
            self.installed = False
            return 'Success'
        if a[:5] == ['shell', 'cmd', 'package', 'resolve-activity', '--brief']:
            return 'local.sony.minimalhome/.HomeActivity'
        self.fail(f'Unexpected or forbidden device command: {a}')

    def run_main(self, *arguments):
        with patch.object(module, 'JOURNAL', self.journal), patch.object(module.subprocess, 'check_output', self.adb), patch('sys.argv', ['test'] + list(arguments)):
            module.main()

    def test_restore_preserves_system_disabled_state_without_forbidden_setter(self):
        self.installed = False
        self.run_main('--restore', '--package', PKG, '--apply')
        self.assertTrue(self.installed)
        self.assertTrue(json.loads(self.journal.read_text())['items'][0]['restore_verified'])
        self.assertFalse(any(a[1:3] == ['pm', 'disable'] for a in self.calls))

    def test_stale_uninstalled_journal_does_not_skip_live_installed_package(self):
        self.run_main('--batch', 'dormant_professional', '--package', PKG, '--apply')
        self.assertFalse(self.installed)
        self.assertTrue(any(a[1:3] == ['pm', 'uninstall'] for a in self.calls))

    def test_registered_vendor_source_mismatch_is_rejected(self):
        record = json.loads(self.journal.read_text())
        record['items'][0]['system_apk_path'] = '/data/app/untrusted.apk'
        self.journal.write_text(json.dumps(record))
        with self.assertRaisesRegex(RuntimeError, 'No verified recovery method'):
            self.run_main('--restore', '--package', PKG, '--apply')
        self.assertFalse(any('uninstall' in a or 'install-existing' in a for a in self.calls))

if __name__ == '__main__':
    unittest.main()
