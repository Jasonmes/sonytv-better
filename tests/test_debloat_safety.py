"""Check target refusal and exact rollback semantics without contacting any TV."""
import sys
from pathlib import Path
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import debloat_batch as batch


class DebloatSafetyTest(unittest.TestCase):
    def test_wrong_device_stops_before_mutation(self):
        with patch.object(batch, "adb", return_value="another-device") as adb:
            with self.assertRaisesRegex(RuntimeError,"fingerprint mismatch"):
                batch.identity()
            self.assertEqual(adb.call_args.args, ("shell", "getprop", "ro.build.fingerprint"))
            self.assertEqual(adb.call_count, 1)

    def test_home_chooser_is_not_a_valid_home(self):
        values=["com.android.tv.settings/.MainSettings", "android/com.android.internal.app.ResolverActivity"]
        with patch.object(batch,"identity"),patch.object(batch,"adb",side_effect=values):
            with self.assertRaisesRegex(RuntimeError,"not resolvable: home"):
                batch.health()

    def test_rollback_restores_default_and_preexisting_disabled_state(self):
        states={"app.first":(3,"1"),"app.second":(3,"1")}
        mutations=[]
        def adb(*args):
            mutations.append(args)
            command,package=args[2],args[-1]
            states[package]=(next(k for k,v in batch.STATES.items() if v==command),"1")
            return "ok"
        journal={"items":[
            {"package":"app.first","before":0,"version":"1","attempted":True},
            {"package":"app.second","before":2,"version":"1","attempted":True},
        ]}
        with patch.object(batch,"identity"),patch.object(batch,"state",side_effect=lambda p:states[p]),patch.object(batch,"adb",side_effect=adb):
            batch.restore_record(journal)
        self.assertEqual(states,{"app.first":(0,"1"),"app.second":(2,"1")})
        self.assertEqual([x[2] for x in mutations],["disable","default-state"])

    def test_rollback_refuses_changed_package_version(self):
        journal={"items":[{"package":"app.first","before":0,"version":"1","attempted":True}]}
        with patch.object(batch,"identity"),patch.object(batch,"state",return_value=(3,"2")),patch.object(batch,"adb") as adb:
            with self.assertRaisesRegex(RuntimeError,"Package changed"):
                batch.restore_record(journal)
            adb.assert_not_called()


if __name__=="__main__":unittest.main()
