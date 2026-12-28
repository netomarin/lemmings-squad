import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

VERIFY_SCRIPT = (
    Path(__file__).resolve().parent.parent
    / "skills"
    / "lemmings-orchestrate"
    / "scripts"
    / "verify_wave.py"
)


class TestVerifyWave(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.workspace = Path(self.tmp_dir.name)
        self.run_id = "20260930-inspector-test"
        self.run_dir = self.workspace / ".lemmings" / "runs" / self.run_id
        self.run_dir.mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def _write_backlog(self) -> None:
        backlog = {
            "run_id": self.run_id,
            "step": "03-backlog",
            "spec_path": "docs/specs/sample.md",
            "plan_path": f".lemmings/runs/{self.run_id}/02-implementation-plan.md",
            "status": "IN_PROGRESS",
            "config": {
                "max_task_retries": 3,
                "max_qa_retries": 2,
                "qa_commands": {},
                "deploy": {"enabled": False, "environment": "none"},
            },
            "waves": [
                {
                    "wave_number": 1,
                    "title": "Wave 1",
                    "isolation_mode": "inherit",
                    "status": "DEV_DONE",
                    "tasks": [
                        {
                            "id": "TASK-01",
                            "title": "Clean Module",
                            "description": "Implement clean module",
                            "depends_on": [],
                            "target_files": ["src/clean.py"],
                            "test_files": [],
                            "acceptance_criteria": ["Returns 10"],
                            "verification_cmd": f'"{sys.executable}" -c "import sys; sys.path.insert(0, \'src\'); import clean; assert clean.val() == 10"',
                            "status": "DEV_DONE",
                            "attempts": 0,
                            "builder_report_file": f".lemmings/runs/{self.run_id}/04-wave-1-builder-TASK-01.md",
                        },
                        {
                            "id": "TASK-02",
                            "title": "Stubbed Module",
                            "description": "Module with TODO",
                            "depends_on": [],
                            "target_files": ["src/stubbed.py"],
                            "test_files": [],
                            "acceptance_criteria": ["No TODOs"],
                            "verification_cmd": f'"{sys.executable}" -c "exit(0)"',
                            "status": "DEV_DONE",
                            "attempts": 0,
                            "builder_report_file": f".lemmings/runs/{self.run_id}/04-wave-1-builder-TASK-02.md",
                        },
                    ],
                }
            ],
        }
        (self.run_dir / "03-backlog.json").write_text(json.dumps(backlog, indent=2), encoding="utf-8")

    def test_verify_wave_detects_todo_antipattern_and_runs_tests(self) -> None:
        self._write_backlog()
        src_dir = self.workspace / "src"
        src_dir.mkdir(parents=True, exist_ok=True)
        (src_dir / "clean.py").write_text("def val():\n    return 10\n", encoding="utf-8")
        (src_dir / "stubbed.py").write_text("def incomplete():\n    # TODO: finish this later\n    return None\n", encoding="utf-8")

        res = subprocess.run(
            [
                sys.executable,
                str(VERIFY_SCRIPT),
                "--workspace",
                str(self.workspace),
                "--run-dir",
                str(self.run_dir),
                "--wave",
                "1",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        report = json.loads(res.stdout)
        self.assertFalse(report["all_deterministic_checks_passed"])

        t1 = report["tasks"][0]
        self.assertTrue(t1["deterministic_checks_passed"])
        self.assertTrue(t1["verification_execution"]["passed"])

        t2 = report["tasks"][1]
        self.assertFalse(t2["deterministic_checks_passed"])
        self.assertIn("src/stubbed.py", t2["antipattern_findings"])
        self.assertEqual(t2["antipattern_findings"]["src/stubbed.py"][0]["rule"], "TODO_MARKER")

    def test_ui_placeholder_attribute_does_not_false_positive_while_comment_placeholder_does(self) -> None:
        backlog = {
            "run_id": self.run_id,
            "step": "03-backlog",
            "spec_path": "docs/specs/ui.md",
            "plan_path": f".lemmings/runs/{self.run_id}/02-implementation-plan.md",
            "status": "IN_PROGRESS",
            "config": {
                "max_task_retries": 3,
                "max_qa_retries": 2,
                "qa_commands": {},
                "deploy": {"enabled": False, "environment": "none"},
            },
            "waves": [
                {
                    "wave_number": 1,
                    "title": "Wave 1",
                    "isolation_mode": "inherit",
                    "status": "DEV_DONE",
                    "tasks": [
                        {
                            "id": "TASK-01",
                            "title": "UI Form",
                            "description": "Render form with placeholder attribute",
                            "depends_on": [],
                            "target_files": ["src/Form.tsx"],
                            "test_files": [],
                            "acceptance_criteria": ["Renders input"],
                            "verification_cmd": "python3 -c 'exit(0)'",
                            "status": "DEV_DONE",
                            "attempts": 0,
                        },
                        {
                            "id": "TASK-02",
                            "title": "Stub Comment",
                            "description": "Has comment placeholder",
                            "depends_on": [],
                            "target_files": ["src/service.ts"],
                            "test_files": [],
                            "acceptance_criteria": ["No placeholders"],
                            "verification_cmd": "python3 -c 'exit(0)'",
                            "status": "DEV_DONE",
                            "attempts": 0,
                        },
                    ],
                }
            ],
        }
        (self.run_dir / "03-backlog.json").write_text(json.dumps(backlog, indent=2), encoding="utf-8")
        src_dir = self.workspace / "src"
        src_dir.mkdir(parents=True, exist_ok=True)
        (src_dir / "Form.tsx").write_text(
            'export const Form = () => <input placeholder="Digite seu nome" aria-label="placeholderText" />;\n',
            encoding="utf-8",
        )
        (src_dir / "service.ts").write_text(
            "// temporary placeholder until real backend is ready\nexport const run = () => 1;\n",
            encoding="utf-8",
        )

        res = subprocess.run(
            [
                sys.executable,
                str(VERIFY_SCRIPT),
                "--workspace",
                str(self.workspace),
                "--run-dir",
                str(self.run_dir),
                "--wave",
                "1",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        report = json.loads(res.stdout)
        t1, t2 = report["tasks"][0], report["tasks"][1]
        self.assertTrue(t1["deterministic_checks_passed"], f"Unexpected findings on UI placeholder: {t1}")
        self.assertEqual(t1["antipattern_findings"], {})
        self.assertFalse(t2["deterministic_checks_passed"])
        self.assertEqual(t2["antipattern_findings"]["src/service.ts"][0]["rule"], "PLACEHOLDER_STUB")

    def test_git_diff_ignores_legacy_todos_and_enforces_strict_file_ownership(self) -> None:
        # Initialize git repo with a legacy file containing a pre-existing TODO
        subprocess.run(["git", "init", "-b", "main"], cwd=self.workspace, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "dev@example.com"], cwd=self.workspace, check=True)
        subprocess.run(["git", "config", "user.name", "Dev"], cwd=self.workspace, check=True)
        src_dir = self.workspace / "src"
        src_dir.mkdir(parents=True, exist_ok=True)
        legacy_file = src_dir / "legacy.py"
        legacy_file.write_text("# TODO: ancient tech debt from 2021\ndef old():\n    return 1\n", encoding="utf-8")
        other_file = src_dir / "untouched.py"
        other_file.write_text("VALUE = 1\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=self.workspace, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "initial"], cwd=self.workspace, check=True, capture_output=True)

        # Builder modifies legacy.py cleanly AND violates ownership by editing untouched.py
        legacy_file.write_text(
            "# TODO: ancient tech debt from 2021\ndef old():\n    return 1\n\ndef new_fn():\n    return 2\n",
            encoding="utf-8",
        )
        other_file.write_text("VALUE = 999\n", encoding="utf-8")

        backlog = {
            "run_id": self.run_id,
            "step": "03-backlog",
            "spec_path": "docs/specs/legacy.md",
            "plan_path": f".lemmings/runs/{self.run_id}/02-implementation-plan.md",
            "status": "IN_PROGRESS",
            "config": {
                "max_task_retries": 3,
                "max_qa_retries": 2,
                "qa_commands": {},
                "deploy": {"enabled": False, "environment": "none"},
            },
            "waves": [
                {
                    "wave_number": 1,
                    "title": "Wave 1",
                    "isolation_mode": "inherit",
                    "status": "DEV_DONE",
                    "tasks": [
                        {
                            "id": "TASK-01",
                            "title": "Add new_fn",
                            "description": "Add new_fn to legacy.py",
                            "depends_on": [],
                            "target_files": ["src/legacy.py"],
                            "test_files": [],
                            "acceptance_criteria": ["new_fn returns 2"],
                            "verification_cmd": "python3 -c 'exit(0)'",
                            "status": "DEV_DONE",
                            "attempts": 0,
                        }
                    ],
                }
            ],
        }
        (self.run_dir / "03-backlog.json").write_text(json.dumps(backlog, indent=2), encoding="utf-8")

        res = subprocess.run(
            [
                sys.executable,
                str(VERIFY_SCRIPT),
                "--workspace",
                str(self.workspace),
                "--run-dir",
                str(self.run_dir),
                "--task-ids",
                "TASK-01",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        report = json.loads(res.stdout)
        self.assertTrue(report["git_checked"])
        # Legacy untouched TODO is ignored in git_diff mode!
        self.assertEqual(report["tasks"][0]["scan_modes"]["src/legacy.py"], "git_diff")
        self.assertEqual(report["tasks"][0]["antipattern_findings"], {})
        # Out-of-scope file edit is caught deterministically!
        self.assertIn("src/untouched.py", report["ownership_violations"])
        self.assertFalse(report["all_deterministic_checks_passed"])

        # Revert out-of-scope file -> everything passes!
        subprocess.run(["git", "checkout", "--", "src/untouched.py"], cwd=self.workspace, check=True)
        res2 = subprocess.run(
            [
                sys.executable,
                str(VERIFY_SCRIPT),
                "--workspace",
                str(self.workspace),
                "--run-dir",
                str(self.run_dir),
                "--task-ids",
                "TASK-01",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        report2 = json.loads(res2.stdout)
        self.assertEqual(report2["ownership_violations"], [])
        self.assertTrue(report2["all_deterministic_checks_passed"])

    def test_parallel_verification_execution_deterministic_overlap(self) -> None:
        # Deterministic proof of parallel execution without tight wall-clock thresholds or Windows shared-file races:
        # Each command writes its (start, end) interval to its OWN file; concurrency holds iff max(starts) < min(ends).
        intervals_dir = self.workspace / "intervals"
        intervals_dir.mkdir(parents=True, exist_ok=True)
        helper_script = self.workspace / "record_interval.py"
        helper_script.write_text(
            "import json, sys, time\n"
            "s = time.monotonic()\n"
            "time.sleep(0.25)\n"
            "e = time.monotonic()\n"
            "with open(sys.argv[1], 'w', encoding='utf-8') as f:\n"
            "    json.dump([sys.argv[2], s, e], f)\n",
            encoding="utf-8",
        )
        backlog = {
            "run_id": self.run_id,
            "step": "03-backlog",
            "spec_path": "docs/specs/par.md",
            "plan_path": f".lemmings/runs/{self.run_id}/02-implementation-plan.md",
            "status": "IN_PROGRESS",
            "config": {
                "max_task_retries": 3,
                "max_qa_retries": 2,
                "qa_commands": {},
                "deploy": {"enabled": False, "environment": "none"},
            },
            "waves": [
                {
                    "wave_number": 1,
                    "title": "Wave 1",
                    "isolation_mode": "inherit",
                    "status": "DEV_DONE",
                    "tasks": [
                        {
                            "id": f"TASK-0{i}",
                            "title": f"Task {i}",
                            "description": "Parallel interval overlap test",
                            "depends_on": [],
                            "target_files": [f"src/m{i}.py"],
                            "test_files": [],
                            "acceptance_criteria": ["Passes"],
                            "verification_cmd": f'"{sys.executable}" record_interval.py intervals/TASK-0{i}.json TASK-0{i}',
                            "status": "DEV_DONE",
                            "attempts": 0,
                        }
                        for i in (1, 2, 3)
                    ],
                }
            ],
        }
        (self.run_dir / "03-backlog.json").write_text(json.dumps(backlog, indent=2), encoding="utf-8")
        src_dir = self.workspace / "src"
        src_dir.mkdir(parents=True, exist_ok=True)
        for i in (1, 2, 3):
            (src_dir / f"m{i}.py").write_text(f"X = {i}\n", encoding="utf-8")

        res = subprocess.run(
            [
                sys.executable,
                str(VERIFY_SCRIPT),
                "--workspace",
                str(self.workspace),
                "--run-dir",
                str(self.run_dir),
                "--wave",
                "1",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        report = json.loads(res.stdout)
        self.assertTrue(report["all_deterministic_checks_passed"])

        intervals = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(intervals_dir.glob("*.json"))]
        self.assertEqual(len(intervals), 3)
        starts = [row[1] for row in intervals]
        ends = [row[2] for row in intervals]
        self.assertLess(max(starts), min(ends), f"Tasks did not overlap concurrently: {intervals}")

    def test_legacy_v02_repository_head_commit_fallback_and_corrupt_status_warning(self) -> None:
        subprocess.run(["git", "init", "-b", "main"], cwd=self.workspace, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "dev@example.com"], cwd=self.workspace, check=True)
        subprocess.run(["git", "config", "user.name", "Dev"], cwd=self.workspace, check=True)
        src_dir = self.workspace / "src"
        src_dir.mkdir(parents=True, exist_ok=True)
        (src_dir / "mod.py").write_text("X = 1\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=self.workspace, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "v02 base"], cwd=self.workspace, check=True, capture_output=True)
        head_sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=self.workspace, check=True, capture_output=True, text=True
        ).stdout.strip()

        # Legacy v0.2 status format (head_commit nested under git_metadata.repository)
        (self.run_dir / "00-run-status.json").write_text(
            json.dumps({"run_id": self.run_id, "git_metadata": {"repository": {"head_commit": head_sha}}}),
            encoding="utf-8",
        )
        backlog = {
            "run_id": self.run_id,
            "step": "03-backlog",
            "spec_path": "docs/specs/v02.md",
            "plan_path": f".lemmings/runs/{self.run_id}/02-implementation-plan.md",
            "status": "IN_PROGRESS",
            "config": {
                "max_task_retries": 3,
                "max_qa_retries": 2,
                "qa_commands": {},
                "deploy": {"enabled": False, "environment": "none"},
            },
            "waves": [
                {
                    "wave_number": 1,
                    "title": "Wave 1",
                    "isolation_mode": "inherit",
                    "status": "DEV_DONE",
                    "tasks": [
                        {
                            "id": "TASK-01",
                            "title": "Mod",
                            "description": "Mod",
                            "depends_on": [],
                            "target_files": ["src/mod.py"],
                            "test_files": [],
                            "acceptance_criteria": ["ok"],
                            "verification_cmd": "python3 -c 'exit(0)'",
                            "status": "DEV_DONE",
                            "attempts": 0,
                        }
                    ],
                }
            ],
        }
        (self.run_dir / "03-backlog.json").write_text(json.dumps(backlog, indent=2), encoding="utf-8")
        res = subprocess.run(
            [sys.executable, str(VERIFY_SCRIPT), "--workspace", str(self.workspace), "--run-dir", str(self.run_dir), "--wave", "1"],
            capture_output=True,
            text=True,
            check=False,
        )
        report = json.loads(res.stdout)
        self.assertEqual(report["baseline_commit"], head_sha)
        self.assertEqual(report["baseline_warnings"], [])

        # Corrupt 00-run-status.json surfaces explicit warning instead of failing silently
        (self.run_dir / "00-run-status.json").write_text("{corrupt json", encoding="utf-8")
        res2 = subprocess.run(
            [sys.executable, str(VERIFY_SCRIPT), "--workspace", str(self.workspace), "--run-dir", str(self.run_dir), "--wave", "1"],
            capture_output=True,
            text=True,
            check=False,
        )
        report2 = json.loads(res2.stdout)
        self.assertTrue(len(report2["baseline_warnings"]) >= 1)

    def test_utf8_accented_filenames_and_path_traversal_defense_in_depth(self) -> None:
        # REL-02 regression: accented UTF-8 filenames in git must not trigger false ownership violations
        subprocess.run(["git", "init", "-b", "main"], cwd=self.workspace, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "dev@example.com"], cwd=self.workspace, check=True)
        subprocess.run(["git", "config", "user.name", "Dev"], cwd=self.workspace, check=True)
        src_dir = self.workspace / "src"
        src_dir.mkdir(parents=True, exist_ok=True)
        accent_file = src_dir / "relatório.py"
        accent_file.write_text("# TODO: legacy\ndef gerar():\n    return 1\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=self.workspace, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init utf8"], cwd=self.workspace, check=True, capture_output=True)

        accent_file.write_text("# TODO: legacy\ndef gerar():\n    return 2\n", encoding="utf-8")
        backlog = {
            "run_id": self.run_id,
            "step": "03-backlog",
            "spec_path": "docs/specs/utf8.md",
            "plan_path": f".lemmings/runs/{self.run_id}/02-implementation-plan.md",
            "status": "IN_PROGRESS",
            "config": {
                "max_task_retries": 3,
                "max_qa_retries": 2,
                "qa_commands": {},
                "deploy": {"enabled": False, "environment": "none"},
            },
            "waves": [
                {
                    "wave_number": 1,
                    "title": "Wave 1",
                    "isolation_mode": "inherit",
                    "status": "DEV_DONE",
                    "tasks": [
                        {
                            "id": "TASK-01",
                            "title": "Relatório",
                            "description": "Update relatório",
                            "depends_on": [],
                            "target_files": ["src/relatório.py"],
                            "test_files": [],
                            "acceptance_criteria": ["ok"],
                            "verification_cmd": f'"{sys.executable}" -c "exit(0)"',
                            "status": "DEV_DONE",
                            "attempts": 0,
                        }
                    ],
                }
            ],
        }
        (self.run_dir / "03-backlog.json").write_text(json.dumps(backlog, indent=2, ensure_ascii=False), encoding="utf-8")
        res = subprocess.run(
            [sys.executable, str(VERIFY_SCRIPT), "--workspace", str(self.workspace), "--run-dir", str(self.run_dir), "--wave", "1"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        report = json.loads(res.stdout)
        self.assertEqual(report["ownership_violations"], [])
        self.assertEqual(report["tasks"][0]["scan_modes"]["src/relatório.py"], "git_diff")
        self.assertTrue(report["all_deterministic_checks_passed"])

        # SEC-04 regression: direct invocation with path traversal in target_files must fail loudly
        backlog["waves"][0]["tasks"][0]["target_files"] = ["../../etc/passwd"]
        (self.run_dir / "03-backlog.json").write_text(json.dumps(backlog, indent=2), encoding="utf-8")
        bad = subprocess.run(
            [sys.executable, str(VERIFY_SCRIPT), "--workspace", str(self.workspace), "--run-dir", str(self.run_dir), "--wave", "1"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn("Security violation", bad.stderr)


if __name__ == "__main__":
    unittest.main()
