import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS_DIR = (
    Path(__file__).resolve().parent.parent
    / "skills"
    / "lemmings-orchestrate"
    / "scripts"
)
BOMBER_SCRIPT = SCRIPTS_DIR / "run_bomber_checks.py"
STATE_SCRIPT = SCRIPTS_DIR / "state_manager.py"


class TestBomberAndAutoHealing(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.workspace = Path(self.tmp_dir.name)
        self.run_id = "20260930-bomber-test"
        self.run_dir = self.workspace / ".lemmings" / "runs" / self.run_id
        self.run_dir.mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def _write_verified_backlog(self, unit_test_cmd: str = "python3 -c 'exit(0)'") -> None:
        backlog = {
            "run_id": self.run_id,
            "step": "03-backlog",
            "spec_path": "docs/specs/sample.md",
            "plan_path": f".lemmings/runs/{self.run_id}/02-implementation-plan.md",
            "status": "ALL_VERIFIED",
            "config": {
                "max_task_retries": 3,
                "max_qa_retries": 2,
                "qa_commands": {
                    "install": None,
                    "lint": "python3 -c 'print(\"lint ok\")'",
                    "typecheck": None,
                    "unit_test": unit_test_cmd,
                    "integration_test": None,
                    "security_scan": None,
                    "build": None,
                },
                "deploy": {"enabled": False, "environment": "none"},
            },
            "waves": [
                {
                    "wave_number": 1,
                    "title": "Wave 1",
                    "isolation_mode": "inherit",
                    "status": "VERIFIED",
                    "tasks": [
                        {
                            "id": "TASK-01",
                            "title": "Auth Service",
                            "description": "Implement auth service",
                            "depends_on": [],
                            "target_files": ["src/auth.py"],
                            "test_files": [],
                            "acceptance_criteria": ["Secure auth"],
                            "verification_cmd": "python3 -c 'exit(0)'",
                            "status": "VERIFIED",
                            "attempts": 1,
                        }
                    ],
                }
            ],
        }
        (self.run_dir / "03-backlog.json").write_text(json.dumps(backlog, indent=2), encoding="utf-8")

    def test_bomber_detects_hardcoded_secret_and_triggers_hotfix_wave(self) -> None:
        self._write_verified_backlog()
        src = self.workspace / "src"
        src.mkdir(parents=True, exist_ok=True)
        (src / "auth.py").write_text(
            'API_KEY = "sk_live_9876543210abcdef123456"\n',
            encoding="utf-8",
        )

        res = subprocess.run(
            [
                sys.executable,
                str(BOMBER_SCRIPT),
                "--workspace",
                str(self.workspace),
                "--run-dir",
                str(self.run_dir),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        report = json.loads(res.stdout)
        self.assertFalse(report["overall_passed"])
        self.assertEqual(report["blocking_security_findings_count"], 1)
        self.assertEqual(report["security_findings"][0]["rule_id"], "CWE-798_HARDCODED_SECRET")

        # Record QA failure -> must request CREATE_HOTFIX_WAVE
        rec = subprocess.run(
            [
                sys.executable,
                str(STATE_SCRIPT),
                "record-qa",
                "--run-dir",
                str(self.run_dir),
                "--verdict",
                "FAILED",
                "--summary",
                "Hardcoded secret in src/auth.py",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(rec.returncode, 0, rec.stderr)
        rec_out = json.loads(rec.stdout)
        self.assertEqual(rec_out["action"], "CREATE_HOTFIX_WAVE")

        # Add Hotfix Wave
        hf_task = [
            {
                "id": "TASK-HF1",
                "title": "Remove hardcoded API_KEY from src/auth.py",
                "description": "Read API_KEY from os.environ instead of hardcoding",
                "target_files": ["src/auth.py"],
                "acceptance_criteria": ["No hardcoded secret in src/auth.py"],
                "verification_cmd": "python3 -c 'exit(0)'",
            }
        ]
        hf_res = subprocess.run(
            [
                sys.executable,
                str(STATE_SCRIPT),
                "add-hotfix-wave",
                "--run-dir",
                str(self.run_dir),
                "--tasks-json",
                json.dumps(hf_task),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(hf_res.returncode, 0, hf_res.stderr)
        hf_out = json.loads(hf_res.stdout)
        self.assertEqual(hf_out["wave_number"], 2)
        self.assertEqual(hf_out["task_ids"], ["TASK-HF1"])

    def test_regexp_exec_does_not_false_positive_while_eval_and_shell_exec_do(self) -> None:
        self._write_verified_backlog()
        src = self.workspace / "src"
        src.mkdir(parents=True, exist_ok=True)
        # 1. Safe RegExp.exec() must pass with zero blocking findings
        (src / "auth.py").write_text(
            "const m = /^[a-z]+$/.exec(token);\nconst row = stmt.exec();\n",
            encoding="utf-8",
        )
        res = subprocess.run(
            [sys.executable, str(BOMBER_SCRIPT), "--workspace", str(self.workspace), "--run-dir", str(self.run_dir)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        report = json.loads(res.stdout)
        self.assertTrue(report["overall_passed"], f"Unexpected false positive: {report['security_findings']}")
        self.assertEqual(report["blocking_security_findings_count"], 0)

        # 2. Standalone eval() and child_process.exec() MUST still be flagged as HIGH blocking
        (src / "auth.py").write_text(
            "const out = eval(userInput);\nchild_process.exec(cmd);\n",
            encoding="utf-8",
        )
        res2 = subprocess.run(
            [sys.executable, str(BOMBER_SCRIPT), "--workspace", str(self.workspace), "--run-dir", str(self.run_dir)],
            capture_output=True,
            text=True,
            check=False,
        )
        report2 = json.loads(res2.stdout)
        self.assertFalse(report2["overall_passed"])
        rule_ids = {f["rule_id"] for f in report2["security_findings"]}
        self.assertIn("CWE-94_UNSAFE_EVAL_EXEC", rule_ids)
        self.assertIn("CWE-78_UNSAFE_SHELL_EXEC", rule_ids)

    def test_parallel_qa_stages_execution_and_deterministic_order(self) -> None:
        # Deterministic concurrency overlap test (immune to CI wall-clock jitter and Windows shared-file races)
        intervals_dir = self.workspace / "qa_intervals"
        intervals_dir.mkdir(parents=True, exist_ok=True)
        helper_script = self.workspace / "record_qa_interval.py"
        helper_script.write_text(
            "import json, sys, time\n"
            "s = time.monotonic()\n"
            "time.sleep(0.25)\n"
            "e = time.monotonic()\n"
            "with open(sys.argv[1], 'w', encoding='utf-8') as f:\n"
            "    json.dump([sys.argv[2], s, e], f)\n",
            encoding="utf-8",
        )

        def make_cmd(stage: str) -> str:
            return f'"{sys.executable}" record_qa_interval.py qa_intervals/{stage}.json {stage}'

        backlog = {
            "run_id": self.run_id,
            "step": "03-backlog",
            "spec_path": "docs/specs/sample.md",
            "plan_path": f".lemmings/runs/{self.run_id}/02-implementation-plan.md",
            "status": "ALL_VERIFIED",
            "config": {
                "max_task_retries": 3,
                "max_qa_retries": 2,
                "qa_commands": {
                    "install": None,
                    "lint": make_cmd("lint"),
                    "typecheck": make_cmd("typecheck"),
                    "unit_test": make_cmd("unit_test"),
                    "integration_test": None,
                    "security_scan": None,
                    "build": f'"{sys.executable}" -c "print(123)"',
                },
                "deploy": {"enabled": False, "environment": "none"},
            },
            "waves": [
                {
                    "wave_number": 1,
                    "title": "Wave 1",
                    "isolation_mode": "inherit",
                    "status": "VERIFIED",
                    "tasks": [
                        {
                            "id": "TASK-01",
                            "title": "Clean",
                            "description": "Clean",
                            "depends_on": [],
                            "target_files": ["src/clean.py"],
                            "test_files": [],
                            "acceptance_criteria": ["ok"],
                            "verification_cmd": f'"{sys.executable}" -c "exit(0)"',
                            "status": "VERIFIED",
                            "attempts": 1,
                        }
                    ],
                }
            ],
        }
        (self.run_dir / "03-backlog.json").write_text(json.dumps(backlog, indent=2), encoding="utf-8")
        src = self.workspace / "src"
        src.mkdir(parents=True, exist_ok=True)
        (src / "clean.py").write_text("X = 1\n", encoding="utf-8")

        res = subprocess.run(
            [sys.executable, str(BOMBER_SCRIPT), "--workspace", str(self.workspace), "--run-dir", str(self.run_dir)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        report = json.loads(res.stdout)
        self.assertTrue(report["overall_passed"])
        self.assertTrue(report["parallel_execution"])
        self.assertEqual([r["stage"] for r in report["command_results"]], ["lint", "typecheck", "unit_test", "build"])

        intervals = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(intervals_dir.glob("*.json"))]
        self.assertEqual(len(intervals), 3)
        starts = [row[1] for row in intervals]
        ends = [row[2] for row in intervals]
        self.assertLess(max(starts), min(ends), f"QA stages did not run concurrently: {intervals}")

    def test_ecosystem_scanner_prevents_shell_injection_via_argv(self) -> None:
        # Regression test for SEC-01: filenames containing shell metacharacters MUST NOT trigger OS command execution
        import importlib.util
        from unittest import mock

        spec = importlib.util.spec_from_file_location("run_bomber_checks", BOMBER_SCRIPT)
        mod = importlib.util.module_from_spec(spec)
        assert spec and spec.loader
        spec.loader.exec_module(mod)

        pwned_marker = self.workspace / "pwned.txt"
        evil_name = "src/evil;touch pwned.txt;.py"
        (self.workspace / "src").mkdir(parents=True, exist_ok=True)
        (self.workspace / evil_name).write_text("X = 1\n", encoding="utf-8")

        with mock.patch("shutil.which", side_effect=lambda name: "/usr/bin/bandit" if name == "bandit" else None):
            scanners = mod.detect_ecosystem_scanners(self.workspace, {evil_name})

        self.assertEqual(len(scanners), 1)
        bandit_entry = scanners[0]
        self.assertEqual(bandit_entry["tool"], "bandit")
        # Must use explicit argv list with '--' separator (never unescaped shell string)
        self.assertEqual(bandit_entry["argv"], ["bandit", "-ll", "-q", "--", evil_name])
        # Executing run_argv_step with python3 -c 'import sys' verifies shell=False never triggers touch
        res = mod.run_argv_step("test_safe", "Safe argv", [sys.executable, "-c", "import sys", evil_name], self.workspace)
        self.assertTrue(res["passed"])
        self.assertFalse(pwned_marker.exists(), "Shell injection occurred!")


if __name__ == "__main__":
    unittest.main()
