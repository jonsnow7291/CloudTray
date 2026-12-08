import json
import os
import stat
import sys
import tempfile
import unittest

from PyQt6.QtCore import QCoreApplication, QEventLoop, QTimer

from cloudtray import rcloneconfig

STUB = r'''#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
log = os.environ["STUB_LOG"]
def val(flag):
    return a[a.index(flag) + 1] if flag in a else None
if os.environ.get("STUB_FAIL"):
    sys.stderr.write("boom: cannot reach server\n"); sys.exit(1)
state = val("--state")
if val("--result") is not None:
    open(log, "a").write(val("--result") + "\n")
def q(next_state, name, **kw):
    print(json.dumps({"State": next_state, "Option": dict(Name=name, **kw), "Error": "", "Result": ""}))
if state is None:
    q("s1", "config_is_local", Default=True, DefaultStr="true")
elif state == "s1":
    q("s2", "config_type", Default="onedrive", DefaultStr="onedrive")
elif state == "s2":
    q("s3", "config_driveid", Help="Choose drive\nsecond line", Examples=[{"Value": "D1", "Help": "Personal"}, {"Value": "b!X", "Help": "Docs (business)"}])
else:
    print(json.dumps({"State": "", "Option": None, "Error": "", "Result": ""}))
'''


class AutoAnswerTests(unittest.TestCase):
    def test_policy(self):
        q = lambda name, **kw: {"Option": dict(Name=name, **kw)}
        self.assertEqual(rcloneconfig.auto_answer(q("config_is_local", Default=True)), "true")
        self.assertEqual(rcloneconfig.auto_answer(q("config_type", Default="onedrive", DefaultStr="onedrive")), "onedrive")
        self.assertIsNone(rcloneconfig.auto_answer(q("config_driveid")))      # nothing to default to
        one = [{"Value": "d1", "Help": "OneDrive (personal)"}]
        two = one + [{"Value": "b!x", "Help": "Docs (business)"}]
        self.assertEqual(rcloneconfig.auto_answer(q("config_driveid", Examples=one)), "d1")
        self.assertIsNone(rcloneconfig.auto_answer(q("config_driveid", Examples=two, Default="b!x")))  # must ask
        self.assertIsNone(rcloneconfig.auto_answer(q("something_else", Default="x")))  # unknown: ask the user


class FlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        stub = os.path.join(self.tmp.name, "rclone")
        with open(stub, "w") as f:
            f.write(STUB)
        os.chmod(stub, os.stat(stub).st_mode | stat.S_IEXEC)
        self.log = os.path.join(self.tmp.name, "results.log")
        self.old_path = os.environ["PATH"]
        os.environ["PATH"] = self.tmp.name + os.pathsep + self.old_path
        os.environ["STUB_LOG"] = self.log
        os.environ.pop("STUB_FAIL", None)

    def tearDown(self):
        os.environ["PATH"] = self.old_path
        os.environ.pop("STUB_FAIL", None)
        self.tmp.cleanup()

    def run_flow(self, ask):
        result = {}
        loop = QEventLoop()
        flow = rcloneconfig.ConfigFlow("r", "onedrive", ["a=b"], ask)
        flow.done.connect(lambda ok, detail: (result.update(ok=ok, detail=detail), loop.quit()))
        QTimer.singleShot(15000, loop.quit)
        flow.start()
        loop.exec()
        return result

    def answers(self):
        with open(self.log) as f:
            return f.read().split()

    def test_full_flow_asks_only_when_needed(self):
        asked = []
        result = self.run_flow(lambda opt: asked.append(opt["Name"]) or opt["Examples"][0]["Value"])
        self.assertTrue(result["ok"], result)
        self.assertEqual(asked, ["config_driveid"])                       # the other two were automatic
        self.assertEqual(self.answers(), ["true", "onedrive", "D1"])

    def test_cancel(self):
        result = self.run_flow(lambda opt: None)
        self.assertFalse(result["ok"])
        self.assertEqual(result["detail"], "cancelled")

    def test_process_failure(self):
        os.environ["STUB_FAIL"] = "1"
        result = self.run_flow(lambda opt: "x")
        self.assertFalse(result["ok"])
        self.assertIn("cannot reach server", result["detail"])


if __name__ == "__main__":
    unittest.main()
