"""Black-box conversations with the public CLI, including fresh processes per turn."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/family.py"


class FamilyTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "test.db"
        self.call("demo")

    def call(self, *args, viewer=None, fail=False):
        env = os.environ.copy()
        env.pop("FAMILY_RECALL_VIEWER", None)
        if viewer:
            env["FAMILY_RECALL_VIEWER"] = viewer
        p = subprocess.run([sys.executable, SCRIPT, "--db", self.db, *args], env=env,
                           capture_output=True, text=True)
        if fail:
            self.assertNotEqual(p.returncode, 0)
            return
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)

    def test_switch_speaker(self):
        for speaker, path, value in [("he","妈妈","茉莉花茶"), ("lan","妈妈","普洱茶"), ("he","外婆","普洱茶")]:
            answer = self.call("recall","--speaker",speaker,"茶",path)
            self.assertEqual(answer["facts"][0]["value"], value)

    def test_different_paths_one_id(self):
        for path in [("爸爸","老婆"), ("外婆","女儿"), ("奶奶","媳妇"), ("阿岚",), ("林岚",)]:
            self.assertEqual(self.call("resolve","--speaker","he",*path)["id"],"lan")
        self.assertEqual(self.call("resolve","--speaker","yuan","岚岚")["id"],"lan")
        self.assertEqual(self.call("resolve","--speaker","he","岚岚")["status"],"unknown")

    def test_clarify_before_reading(self):
        self.assertEqual(self.call("recall","茶","妈妈")["status"],"need_speaker")
        result = self.call("recall","--speaker","min","茶","宝宝","妈妈")
        self.assertEqual(result["status"],"ambiguous")
        self.assertEqual({c["id"] for c in result["candidates"]},{"he","lan"})
        self.assertNotIn("facts",result)

    def test_private_and_switch(self):
        for speaker, target, viewer in [("he","妈妈",None),("he","妈妈","lan"),("lan","我","lan")]:
            self.assertEqual(self.call("recall","--speaker",speaker,"礼物",target,viewer=viewer)["facts"],[])
        self.assertTrue(self.call("recall","--speaker","he","礼物","妈妈",viewer="he")["facts"])

    def test_correct_and_rollback(self):
        self.call("link","he","老师","lan")
        self.call("correct","he","老师","lan","missing",fail=True)
        self.assertEqual(self.call("resolve","--speaker","he","老师")["id"],"lan")
        self.call("correct","he","老师","lan","min")
        self.assertEqual(self.call("resolve","--speaker","he","老师")["id"],"min")
        self.call("demo",fail=True)

    def test_shared_alias_and_updating_fact(self):
        self.call("person","an","安安")
        self.call("alias","小安","an")
        for value in ["绿茶","红茶"]:
            self.call("remember","an","an","茶",value,"--audience","family")
        self.assertEqual(self.call("recall","--speaker","min","茶","小安")["facts"],
                         [{"source":"an","value":"红茶"}])


if __name__ == "__main__":
    unittest.main()
