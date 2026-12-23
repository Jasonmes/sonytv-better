import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from common import ANIMATIONS, SafetyError, local_endpoint, package_name, require_success
from changes import enabled_state, optimize, rollback, validate_plan
from measurements import cpu_usage, free_storage, memory_available, package_count


def result(text="", rc=0):
    return {"rc": rc, "stdout": text, "stderr": ""}


class FakeDevice:
    def __init__(self, directory):
        self.backup = directory
        self.id = "test-device"
        self.config = {"packages": {"file_manager": "org.example.files"}}
        self.values = {ANIMATIONS[0]: "1", ANIMATIONS[1]: "0.5"}
        self.data = {"device_id": self.id, "entries": []}
        self.commands = []
        self.backed_up = True
        self.fail_write = False
        self.package_state = 3

    def settings(self, namespace):
        return self.values.copy()

    def require_backup_baseline(self):
        if not self.backed_up:
            raise SafetyError("missing baseline/backup")

    def journal(self):
        return copy.deepcopy(self.data)

    def save_journal(self, data):
        self.data = copy.deepcopy(data)

    def mutation(self, *args):
        # A durable prepared record must precede each TV write.
        if not self.data["entries"]:
            raise AssertionError("mutation without original-state journal")
        self.commands.append(args)
        if self.fail_write:
            raise SafetyError("simulated transport loss")
        if args[:2] == ("settings", "put"):
            self.values[args[3]] = args[4]
        elif args[:2] == ("settings", "delete"):
            self.values.pop(args[3], None)
        elif args[0] == "pm":
            self.package_state = {"default-state": 0, "enable": 1, "disable": 2, "disable-user": 3, "disable-until-used": 4}[args[1]]
        return ""

    def text(self, *args):
        return f"User 0: installed=true hidden=false enabled={self.package_state}"


class SafetyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.device = FakeDevice(Path(self.temp.name))

    def tearDown(self):
        self.temp.cleanup()

    def test_local_addresses_only(self):
        self.assertEqual(local_endpoint("192.168.0.20:5555"), "192.168.0.20:5555")
        for value in ("8.8.8.8:5555", "0.0.0.0:5555", "127.0.0.1:5555", "192.168.1.1:99999", "host:5555", "192.168.1.1:5555;id"):
            with self.subTest(value=value), self.assertRaises((SafetyError, ValueError)):
                local_endpoint(value)

    def test_package_shell_injection_rejected(self):
        for value in ("com.app;id", "com.app/Activity", "$(id)", "--user", "com.a\nreboot"):
            with self.subTest(value=value), self.assertRaises(SafetyError):
                package_name(value)

    def test_android_error_even_with_zero_exit(self):
        with self.assertRaises(SafetyError):
            require_success(result("SecurityException: permission denied"), "settings")

    def test_dry_run_has_no_device_writes(self):
        optimize(self.device, "0", False)
        self.assertEqual(self.device.commands, [])
        self.assertEqual(self.device.data["entries"], [])
        self.assertEqual(list(self.device.backup.iterdir()), [])

    def test_backup_gate(self):
        self.device.backed_up = False
        with self.assertRaises(SafetyError):
            optimize(self.device, "0", True)
        self.assertEqual(self.device.commands, [])

    def test_originals_saved_before_writes_and_exact_rollback(self):
        original = self.device.values.copy()
        optimize(self.device, "0", True)
        before_file = next(self.device.backup.glob("*-pre-animation.json"))
        recorded = json.loads(before_file.read_text())
        self.assertEqual(recorded[ANIMATIONS[0]], "1")
        self.assertIsNone(recorded[ANIMATIONS[2]])
        rollback(self.device, True)
        self.assertEqual(self.device.values, original)
        self.assertIn(("settings", "delete", "global", ANIMATIONS[2]), self.device.commands)

    def test_repeat_optimization_does_not_replace_originals(self):
        optimize(self.device, "0", True)
        entries = copy.deepcopy(self.device.data)
        writes = len(self.device.commands)
        optimize(self.device, "0", True)
        self.assertEqual(self.device.data, entries)
        self.assertEqual(len(self.device.commands), writes)

    def test_transport_failure_keeps_prepared_original(self):
        self.device.fail_write = True
        with self.assertRaises(SafetyError):
            optimize(self.device, "0", True)
        self.assertEqual(self.device.data["entries"][0]["state"], "prepared")
        self.assertEqual(self.device.data["entries"][0]["old"], "1")

    def test_rollback_refuses_external_conflict(self):
        optimize(self.device, "0", True)
        self.device.values[ANIMATIONS[-1]] = "2"
        before = len(self.device.commands)
        with self.assertRaises(SafetyError):
            rollback(self.device, True)
        self.assertEqual(len(self.device.commands), before)

    def test_rollback_dry_run_and_repeated_apply(self):
        optimize(self.device, "0", True)
        before = len(self.device.commands)
        rollback(self.device, False)
        self.assertEqual(len(self.device.commands), before)
        rollback(self.device, True)
        after = len(self.device.commands)
        rollback(self.device, True)
        self.assertEqual(len(self.device.commands), after)

    def test_package_default_state_restored_not_forced_enabled(self):
        self.device.data["entries"] = [{"kind": "package", "key": "org.example.demo", "old": 0, "new": 3, "state": "applied"}]
        rollback(self.device, True)
        self.assertEqual(self.device.commands[-1], ("pm", "default-state", "--user", "0", "org.example.demo"))

    def test_enabled_state_requires_explicit_owner(self):
        self.assertEqual(enabled_state("User 0: installed=true enabled=0"), 0)
        with self.assertRaises(SafetyError):
            enabled_state("User 10: installed=true enabled=1")

    def plan(self, name):
        return {"device_id": self.device.id, "approved_by_user": True, "confirmation_reference": "test only", "packages": [{"package": name, "reason": "unused", "dependency_evidence": "fixture", "dependencies_reviewed": True}]}

    def test_plan_requires_device_binding(self):
        plan = self.plan("org.example.demo")
        plan["device_id"] = "different-device"
        with self.assertRaises(SafetyError):
            validate_plan(plan, self.device, False)

    def test_plan_requires_user_confirmation_for_apply(self):
        plan = self.plan("org.example.demo")
        plan["approved_by_user"] = False
        self.assertEqual(validate_plan(plan, self.device, False), ["org.example.demo"])
        with self.assertRaises(SafetyError):
            validate_plan(plan, self.device, True)

    def test_critical_and_user_selected_apps_protected(self):
        for name in ("com.sony.dtv.tvinput", "com.android.settings", "com.google.android.gms", "io.nekohasekai.sfa", "org.example.files"):
            with self.subTest(name=name), self.assertRaises(SafetyError):
                validate_plan(self.plan(name), self.device, True)

    def test_missing_dependency_review_rejected(self):
        plan = self.plan("org.example.demo")
        plan["packages"][0]["dependencies_reviewed"] = False
        with self.assertRaises(SafetyError):
            validate_plan(plan, self.device, True)

    def test_missing_metrics_are_null_not_zero(self):
        self.assertIsNone(package_count(result("Permission denied", 1)))
        self.assertIsNone(package_count(result("Error: unsupported")))
        self.assertIsNone(memory_available(result("MemFree: 1000 kB")))
        self.assertIsNone(free_storage(result("Permission denied")))
        self.assertIsNone(cpu_usage(result("denied", 1), result("denied", 1)))

    def test_metric_parsing(self):
        self.assertEqual(package_count(result("package:com.a\npackage:com.b\n")), 2)
        self.assertEqual(memory_available(result("MemAvailable:   1234 kB\n")), 1234)
        self.assertEqual(free_storage(result("Filesystem 1K-blocks Used Available Use% Mounted on\n/dev/dm-0 1000 100 900 10% /data\n")), 900)
        before = result("cpu 100 0 100 500 100 0 0 0 50 0\n")
        after = result("cpu 120 0 110 560 110 0 0 0 70 0\n")
        self.assertEqual(cpu_usage(before, after), {"busy_percent": 30.0, "iowait_percent": 10.0})


if __name__ == "__main__":
    unittest.main()
