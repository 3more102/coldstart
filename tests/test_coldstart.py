import io
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "plugins/coldstart/skills/coldstart/scripts/check.py"
spec = importlib.util.spec_from_file_location("coldstart", SCRIPT)
cold = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cold)


def step(label, code, timeout=5):
    return {"label":label,"argv":[sys.executable,"-c",code],"timeout_s":timeout}


class CheckColdStart(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name)
        subprocess.run(["git","init","-q",str(self.repo)],check=True)
        (self.repo/"example").write_text("committed")
        subprocess.run(["git","-C",str(self.repo),"add","example"],check=True)
        subprocess.run(["git","-C",str(self.repo),"-c","user.name=Test","-c","user.email=test@example.invalid",
                        "commit","-qm","Fixture"],check=True)

    def test_ignores_dirty_and_untracked_files(self):
        (self.repo/"example").write_text("dirty")
        (self.repo/"scratch").write_text("local")
        report = cold.run(self.repo, {"ref":"HEAD","steps":[step("Check snapshot",
               "from pathlib import Path; assert Path('example').read_text()=='committed'; "
               "assert not Path('scratch').exists()")]}, True)
        self.assertEqual(report["results"][0]["status"],"passed")
        self.assertEqual((self.repo/"example").read_text(),"dirty")

    def test_replay_preserves_empty_and_spaces_only_arguments(self):
        entry = step('Check literal arguments', "import sys; assert sys.argv[1:] == ['', '  ', ' a ']")
        entry['argv'] += ['', '  ', ' a ']
        report = cold.run(self.repo, {'ref': 'HEAD', 'steps': [entry]}, True)
        self.assertEqual(report['results'][0]['status'], 'passed')

    def test_first_failure_stops_run(self):
        report = cold.run(self.repo, {"ref":"HEAD","steps":[step("Pass","pass"),
                     step("Fail","raise SystemExit(7)"),step("Never","pass")]}, True)
        self.assertEqual(report["first_blocker"],"Fail")
        self.assertEqual([s["exit_code"] for s in report["results"]],[0,7])

    def test_plan_only_and_timeout(self):
        plan = {"ref":"HEAD","steps":[step("Long", "import time; time.sleep(10)", 1)]}
        self.assertEqual(cold.run(self.repo, plan, False)["results"],[])
        self.assertEqual(cold.run(self.repo, plan, True)["results"][0]["status"],"timeout")

    def test_parent_environment_not_inherited(self):
        with patch.dict(os.environ, {"PRIVATE_DEMO_TOKEN":"fixture-only"}):
            plan = {"ref":"HEAD","steps":[step("Environment",
                    "import os; assert 'PRIVATE_DEMO_TOKEN' not in os.environ")]}
            self.assertEqual(cold.run(self.repo,plan,True)["results"][0]["status"],"passed")

    def test_rejects_path_escape_and_symlink_members(self):
        for name, typ in (("../escape",tarfile.REGTYPE),("unsafe-link",tarfile.SYMTYPE)):
            path = self.repo / "test.tar"
            with tarfile.open(path,"w") as archive:
                entry = tarfile.TarInfo(name)
                entry.type = typ
                entry.linkname = "../outside"
                archive.addfile(entry, io.BytesIO())
            with self.assertRaisesRegex(ValueError,"unsupported path"):
                cold.safe_export(path,self.repo)

    def test_invalid_step_syntax(self):
        plan = {"ref":"HEAD","steps":[{"label":"Shell string","argv":"echo hi","timeout_s":1}]}
        with self.assertRaisesRegex(ValueError,"array"):
            cold.validate(plan)
        with self.assertRaisesRegex(ValueError,"Duplicate"):
            json.loads('{"ref":"one","ref":"two"}',object_pairs_hook=cold.unique)


if __name__ == "__main__":
    unittest.main()
