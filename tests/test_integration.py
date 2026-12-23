"""Integration checks use temporary files and never invoke ADB or read real keys."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import common
import signing
import uninstall_reviewed


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        common.configured_serial.cache_clear()
        self.addCleanup(common.configured_serial.cache_clear)

    def test_no_implicit_tv_for_model_specific_scripts(self):
        with patch.object(common, "ROOT", self.root):
            with self.assertRaises(common.SafetyError):
                common.adb_prefix()

    def test_tools_use_the_selected_tv_for_the_whole_run(self):
        config = self.root / "config/private/device.json"
        config.parent.mkdir(parents=True)
        config.write_text(json.dumps({"adb_serial": "192.0.2.9:5555"}))
        with patch.object(common, "ROOT", self.root):
            self.assertEqual(common.adb_prefix(), ["adb", "-s", "192.0.2.9:5555"])
            config.write_text("{}")
            self.assertEqual(common.configured_serial(), "192.0.2.9:5555")

    def test_external_key_directory_never_generates_replacements(self):
        with patch.dict(os.environ, SONYTV_SIGNING_DIR=str(self.root)):
            (self.root / "launcher.crt").touch()
            with self.assertRaises(FileNotFoundError):
                signing.signing_directory("launcher")
            (self.root / "launcher.pk8").touch()
            self.assertEqual(signing.signing_directory("launcher"), self.root.resolve())

    def test_relocated_backups_keep_their_path_under_the_archive(self):
        with patch.object(uninstall_reviewed, "RECOVERY", self.root):
            self.assertEqual(
                uninstall_reviewed.backup_path("/old/private/apk-backup/org.example/base.apk"),
                self.root / "private/apk-backup/org.example/base.apk",
            )
            with self.assertRaises(RuntimeError):
                uninstall_reviewed.backup_path("/old/private/apk-backup/../other/base.apk")
