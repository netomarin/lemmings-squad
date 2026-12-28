import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT_PATH = (
    Path(__file__).resolve().parent.parent
    / "skills"
    / "lemmings-orchestrate"
    / "scripts"
    / "state_manager.py"
)


def run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *args],
        capture_output=True,
        text=True,
        check=False,
    )


class TestStateManager(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.workspace = Path(self.tmp_dir.name)
        self.run_id = "20260929-sample-feature"
        self.run_dir = self.workspace / ".lemmings" / "runs" / self.run_id

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def _create_sample_backlog(self, collision_in_wave_1: bool = False) -> dict:
        t2_file = "src/module_a.py" if collision_in_wave_1 else "src/module_b.py"
        backlog = {
            "run_id": self.run_id,
            "step": "03-backlog",
            "spec_path": "docs/specs/sample.md",
            "plan_path": f".lemmings/runs/{self.run_id}/02-implementation-plan.md",
            "status": "READY",
            "config": {
                "max_task_retries": 3,
                "max_qa_retries": 2,
                "qa_commands": {
                    "install": None,
                    "lint": "ruff check .",
                    "typecheck": "mypy .",
                    "unit_test": "python3 -m unittest",
                    "integration_test": None,
                    "security_scan": "pip-audit",
                    "build": None,
                },
                "deploy": {
                    "enabled": False,
                    "environment": "none",
                    "command": None,
                    "smoke_test_cmd": None,
                },
            },
            "waves": [
                {
                    "wave_number": 1,
                    "title": "Wave 1 — Core Modules",
                    "isolation_mode": "inherit",
                    "status": "PENDING",
                    "tasks": [
                        {
                            "id": "TASK-01",
                            "title": "Implement Module A",
                            "description": "Create module_a.py",
                            "depends_on": [],
                            "target_files": ["src/module_a.py"],
                            "test_files": ["tests/test_module_a.py"],
                            "acceptance_criteria": ["Function foo() returns 42"],
                            "verification_cmd": "python3 -m unittest tests/test_module_a.py",
                            "status": "PENDING",
                            "attempts": 0,
                        },
                        {
                            "id": "TASK-02",
                            "title": "Implement Module B",
                            "description": "Create module_b.py",
                            "depends_on": [],
                            "target_files": [t2_file],
                            "test_files": ["tests/test_module_b.py"],
                            "acceptance_criteria": ["Function bar() returns 'ok'"],
                            "verification_cmd": "python3 -m unittest tests/test_module_b.py",
                            "status": "PENDING",
                            "attempts": 0,
                        },
                    ],
                },
                {
                    "wave_number": 2,
                    "title": "Wave 2 — Integration",
                    "isolation_mode": "inherit",
                    "status": "PENDING",
                    "tasks": [
                        {
                            "id": "TASK-03",
                            "title": "Wire Modules A and B",
                            "description": "Connect A and B in app.py",
                            "depends_on": ["TASK-01", "TASK-02"],
                            "target_files": ["src/app.py"],
                            "test_files": ["tests/test_app.py"],
                            "acceptance_criteria": ["App runs both modules"],
                            "verification_cmd": "python3 -m unittest tests/test_app.py",
                            "status": "PENDING",
                            "attempts": 0,
                        }
                    ],
                },
            ],
        }
        self.run_dir.mkdir(parents=True, exist_ok=True)
        (self.run_dir / "03-backlog.json").write_text(json.dumps(backlog, indent=2), encoding="utf-8")
        return backlog

    def test_init_run_and_path_traversal_rejection(self) -> None:
        res = run_cli(
            "init-run",
            "--workspace",
            str(self.workspace),
            "--run-id",
            self.run_id,
            "--spec",
            "docs/specs/sample.md",
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        status_file = self.run_dir / "00-run-status.json"
        self.assertTrue(status_file.exists())

        # Path traversal in spec must fail
        bad = run_cli(
            "init-run",
            "--workspace",
            str(self.workspace),
            "--run-id",
            self.run_id,
            "--spec",
            "../outside/secret.md",
        )
        self.assertNotEqual(bad.returncode, 0)

    def test_init_run_without_spec_synthesizes_request_spec_and_supports_fast_track(self) -> None:
        fast_run_id = "20261116-fast-bugfix"
        res = run_cli(
            "init-run",
            "--workspace",
            str(self.workspace),
            "--run-id",
            fast_run_id,
            "--mode",
            "fast_track",
            "--prompt",
            "Fix session timeout edge case when refresh token is expired.",
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        out = json.loads(res.stdout)
        self.assertEqual(out["execution_mode"], "fast_track")
        self.assertEqual(out["current_step"], "02_FAST_TRACK_PLANNING")
        self.assertEqual(
            out["spec_source"],
            f".lemmings/runs/{fast_run_id}/00-request-spec.md",
        )

        fast_run_dir = self.workspace / ".lemmings" / "runs" / fast_run_id
        synth_spec = fast_run_dir / "00-request-spec.md"
        self.assertTrue(synth_spec.exists())
        self.assertIn("Fix session timeout edge case", synth_spec.read_text(encoding="utf-8"))

        status_data = json.loads((fast_run_dir / "00-run-status.json").read_text(encoding="utf-8"))
        self.assertEqual(status_data["execution_mode"], "fast_track")
        self.assertEqual(
            status_data["artifacts"]["synthesized_spec"],
            f".lemmings/runs/{fast_run_id}/00-request-spec.md",
        )

    def test_validate_backlog_disjoint_vs_collision_and_markdown_sync(self) -> None:
        # 1. Disjoint files in Wave 1 -> isolation_mode == 'inherit'
        self._create_sample_backlog(collision_in_wave_1=False)
        res = run_cli("validate-backlog", "--run-dir", str(self.run_dir))
        self.assertEqual(res.returncode, 0, res.stderr)
        out = json.loads(res.stdout)
        self.assertEqual(out["waves_summary"][0]["isolation_mode"], "inherit")
        self.assertFalse(out["waves_summary"][0]["file_collision_detected"])
        self.assertTrue((self.run_dir / "03-backlog.md").exists())
        self.assertTrue((self.run_dir / "00-run-status.json").exists())

        # 2. Overlapping target_files in Wave 1 -> default auto_partition splits into sequential collision-free waves!
        self._create_sample_backlog(collision_in_wave_1=True)
        res2 = run_cli("validate-backlog", "--run-dir", str(self.run_dir))
        self.assertEqual(res2.returncode, 0, res2.stderr)
        out2 = json.loads(res2.stdout)
        self.assertEqual(out2["collision_policy"], "auto_partition")
        self.assertEqual(out2["total_waves"], 3)
        self.assertEqual(len(out2["auto_repartitioned_collisions"]), 1)
        self.assertTrue(all(w["isolation_mode"] == "inherit" for w in out2["waves_summary"]))
        self.assertTrue(all(not w["file_collision_detected"] for w in out2["waves_summary"]))

        # 3. Strict rejection mode (--strict-no-collisions) fails validation on same-wave collisions
        self._create_sample_backlog(collision_in_wave_1=True)
        res3 = run_cli("validate-backlog", "--run-dir", str(self.run_dir), "--strict-no-collisions")
        self.assertNotEqual(res3.returncode, 0)

        # 4. Legacy opt-in (--allow-share-collisions) still supports 'share'
        self._create_sample_backlog(collision_in_wave_1=True)
        res4 = run_cli("validate-backlog", "--run-dir", str(self.run_dir), "--allow-share-collisions")
        self.assertEqual(res4.returncode, 0, res4.stderr)
        out4 = json.loads(res4.stdout)
        self.assertEqual(out4["waves_summary"][0]["isolation_mode"], "share")
        self.assertTrue(out4["waves_summary"][0]["file_collision_detected"])

    def test_next_wave_and_retry_circuit_breaker_lifecycle(self) -> None:
        self._create_sample_backlog(collision_in_wave_1=False)
        run_cli("validate-backlog", "--run-dir", str(self.run_dir))

        # Wave 1 should be ready with 2 parallel tasks
        nw = json.loads(run_cli("next-wave", "--run-dir", str(self.run_dir)).stdout)
        self.assertEqual(nw["status"], "WAVE_READY")
        self.assertEqual(nw["wave_number"], 1)
        self.assertEqual(len(nw["executable_tasks"]), 2)

        # Mark TASK-01 VERIFIED and TASK-02 FAILED_VALIDATION (Attempt 1)
        run_cli("update-task", "--run-dir", str(self.run_dir), "--task-id", "TASK-01", "--status", "VERIFIED")
        run_cli(
            "update-task",
            "--run-dir",
            str(self.run_dir),
            "--task-id",
            "TASK-02",
            "--status",
            "FAILED_VALIDATION",
            "--feedback",
            "Found TODO in module_b.py",
        )

        gate1 = json.loads(run_cli("check-wave-gate", "--run-dir", str(self.run_dir), "--wave", "1").stdout)
        self.assertEqual(gate1["gate"], "RETRY_REQUIRED")
        self.assertEqual(gate1["retry_tasks"], ["TASK-02"])

        # Fail TASK-02 two more times (total 3 attempts -> hits circuit breaker!)
        run_cli("update-task", "--run-dir", str(self.run_dir), "--task-id", "TASK-02", "--status", "FAILED_VALIDATION")
        run_cli("update-task", "--run-dir", str(self.run_dir), "--task-id", "TASK-02", "--status", "FAILED_VALIDATION")

        gate_cb = json.loads(run_cli("check-wave-gate", "--run-dir", str(self.run_dir), "--wave", "1").stdout)
        self.assertEqual(gate_cb["gate"], "CIRCUIT_BREAKER")
        self.assertEqual(gate_cb["halted_tasks"], ["TASK-02"])

    def test_dag_ready_queue_eliminates_wave_barrier_and_applies_model_tiering(self) -> None:
        # Wave 1: TASK-01, TASK-02. Wave 2: TASK-03 (depends ONLY on TASK-01), TASK-04 (depends ONLY on TASK-02)
        backlog = {
            "run_id": self.run_id,
            "step": "03-backlog",
            "spec_path": "docs/specs/dag.md",
            "plan_path": f".lemmings/runs/{self.run_id}/02-implementation-plan.md",
            "status": "READY",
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
                    "status": "PENDING",
                    "tasks": [
                        {
                            "id": "TASK-01",
                            "title": "Auth Core",
                            "description": "Core",
                            "depends_on": [],
                            "target_files": ["src/a.py"],
                            "test_files": ["tests/test_a.py"],
                            "acceptance_criteria": ["ok"],
                            "verification_cmd": "python3 -c 'exit(0)'",
                            "status": "PENDING",
                            "attempts": 0,
                        },
                        {
                            "id": "TASK-02",
                            "title": "Billing Core",
                            "description": "Billing",
                            "depends_on": [],
                            "target_files": ["src/b.py"],
                            "test_files": ["tests/test_b.py"],
                            "acceptance_criteria": ["ok"],
                            "verification_cmd": "python3 -c 'exit(0)'",
                            "status": "PENDING",
                            "attempts": 0,
                        },
                    ],
                },
                {
                    "wave_number": 2,
                    "title": "Wave 2",
                    "isolation_mode": "inherit",
                    "status": "PENDING",
                    "tasks": [
                        {
                            "id": "TASK-03",
                            "title": "Auth API",
                            "description": "Depends only on TASK-01",
                            "depends_on": ["TASK-01"],
                            "target_files": ["src/a_api.py"],
                            "test_files": ["tests/test_a_api.py"],
                            "acceptance_criteria": ["ok"],
                            "verification_cmd": "python3 -c 'exit(0)'",
                            "status": "PENDING",
                            "attempts": 0,
                        },
                        {
                            "id": "TASK-04",
                            "title": "Billing API",
                            "description": "Depends only on TASK-02",
                            "depends_on": ["TASK-02"],
                            "target_files": ["src/b_api.py"],
                            "test_files": ["tests/test_b_api.py"],
                            "acceptance_criteria": ["ok"],
                            "verification_cmd": "python3 -c 'exit(0)'",
                            "status": "PENDING",
                            "attempts": 0,
                            "complexity": "high",
                        },
                    ],
                },
            ],
        }
        self.run_dir.mkdir(parents=True, exist_ok=True)
        (self.run_dir / "03-backlog.json").write_text(json.dumps(backlog, indent=2), encoding="utf-8")
        run_cli("validate-backlog", "--run-dir", str(self.run_dir))

        # Initial batch: TASK-01 & TASK-02 on 'flash'
        r1 = json.loads(run_cli("next-ready-tasks", "--run-dir", str(self.run_dir)).stdout)
        self.assertEqual(r1["status"], "TASKS_READY")
        self.assertEqual([t["id"] for t in r1["executable_tasks"]], ["TASK-01", "TASK-02"])
        self.assertTrue(all(t["recommended_model"] == "flash" for t in r1["executable_tasks"]))

        # TASK-01 passes VERIFIED, while TASK-02 fails validation (attempt 1)
        run_cli("update-task", "--run-dir", str(self.run_dir), "--task-id", "TASK-01", "--status", "VERIFIED")
        run_cli(
            "update-task",
            "--run-dir",
            str(self.run_dir),
            "--task-id",
            "TASK-02",
            "--status",
            "FAILED_VALIDATION",
            "--feedback",
            "Missing edge case",
        )

        # DAG Ready-Queue immediately unlocks TASK-03 (Wave 2) WITHOUT waiting for TASK-02!
        # And TASK-02 automatically escalates to 'pro' on retry while TASK-03 starts on 'flash'!
        r2 = json.loads(run_cli("next-ready-tasks", "--run-dir", str(self.run_dir)).stdout)
        self.assertEqual(r2["status"], "TASKS_READY")
        by_id = {t["id"]: t for t in r2["executable_tasks"]}
        self.assertEqual(set(by_id.keys()), {"TASK-02", "TASK-03"})
        self.assertEqual(by_id["TASK-02"]["recommended_model"], "pro")
        self.assertEqual(by_id["TASK-03"]["recommended_model"], "flash")

        # Verify TASK-02 & TASK-03 -> TASK-04 (complexity='high') gets 'pro' even on attempt 0
        run_cli("update-task", "--run-dir", str(self.run_dir), "--task-id", "TASK-02", "--status", "VERIFIED")
        run_cli("update-task", "--run-dir", str(self.run_dir), "--task-id", "TASK-03", "--status", "VERIFIED")
        r3 = json.loads(run_cli("next-ready-tasks", "--run-dir", str(self.run_dir)).stdout)
        self.assertEqual([t["id"] for t in r3["executable_tasks"]], ["TASK-04"])
        self.assertEqual(r3["executable_tasks"][0]["recommended_model"], "pro")

    def test_compact_json_fused_final_gate_and_floater_short_circuit(self) -> None:
        run_cli(
            "init-run",
            "--workspace",
            str(self.workspace),
            "--run-id",
            self.run_id,
            "--mode",
            "fast_track",
            "--prompt",
            "Add healthcheck endpoint",
        )
        self._create_sample_backlog(collision_in_wave_1=False)
        # Keep only Wave 1 for single-wave fused final gate test
        bg = json.loads((self.run_dir / "03-backlog.json").read_text(encoding="utf-8"))
        bg["waves"] = [bg["waves"][0]]
        (self.run_dir / "03-backlog.json").write_text(json.dumps(bg, indent=2), encoding="utf-8")
        run_cli("validate-backlog", "--run-dir", str(self.run_dir))

        # Mark both tasks DEV_DONE using compact JSON summaries (no verbose 04-*.md files)
        for tid in ("TASK-01", "TASK-02"):
            res = run_cli(
                "update-task",
                "--run-dir",
                str(self.run_dir),
                "--task-id",
                tid,
                "--status",
                "DEV_DONE",
                "--summary-json",
                json.dumps({"summary": f"Implemented {tid} cleanly", "verification_exit_code": 0}),
            )
            self.assertEqual(res.returncode, 0, res.stderr)

        # next-ready-tasks signals INSPECTION_READY with can_use_fused_final_gate=True
        sched = json.loads(run_cli("next-ready-tasks", "--run-dir", str(self.run_dir)).stdout)
        self.assertEqual(sched["status"], "INSPECTION_READY")
        self.assertTrue(sched["can_use_fused_final_gate"])

        # Fused Final Gate atomically verifies tasks + marks QA_PASSED in one call
        qa_res = json.loads(
            run_cli(
                "record-qa",
                "--run-dir",
                str(self.run_dir),
                "--verdict",
                "PASSED",
                "--verify-tasks",
                "TASK-01,TASK-02",
                "--summary",
                "Fused Inspector+Bomber gate passed.",
            ).stdout
        )
        self.assertEqual(qa_res["action"], "PROCEED_TO_DEPLOY_OR_FINISH")
        self.assertEqual(qa_res["fused_verified_tasks"], ["TASK-01", "TASK-02"])

        # Deterministic Floater Short-Circuit when deploy_target == 'none'
        dep_eval = json.loads(
            run_cli(
                "evaluate-deploy",
                "--workspace",
                str(self.workspace),
                "--run-dir",
                str(self.run_dir),
            ).stdout
        )
        self.assertFalse(dep_eval["should_invoke_floater"])
        self.assertTrue(dep_eval["short_circuited"])
        self.assertEqual(dep_eval["verdict"], "SKIPPED")
        self.assertEqual(dep_eval["action"], "FINALIZE_RUN")
        self.assertTrue((self.run_dir / "07-floater-deploy-none.md").exists())

        # Finalize renders compact JSON summaries cleanly in 08-final-summary.md
        fin = json.loads(
            run_cli("finalize-run", "--run-dir", str(self.run_dir), "--overwrite-summary").stdout
        )
        self.assertEqual(fin["status"], "COMPLETED")
        summary_md = (self.run_dir / "08-final-summary.md").read_text(encoding="utf-8")
        self.assertIn("Implemented TASK-01 cleanly", summary_md)

        # ARCH-01 regression: every key written by state_manager to 03-backlog.json must be allowed by backlog.schema.json
        schema_path = (
            Path(__file__).resolve().parent.parent
            / "skills"
            / "lemmings-orchestrate"
            / "resources"
            / "schemas"
            / "backlog.schema.json"
        )
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        final_bg = json.loads((self.run_dir / "03-backlog.json").read_text(encoding="utf-8"))
        allowed_root_keys = set(schema["properties"].keys())
        self.assertTrue(
            set(final_bg.keys()).issubset(allowed_root_keys),
            f"Unexpected root keys violating additionalProperties=false: {set(final_bg.keys()) - allowed_root_keys}",
        )
        allowed_qa_keys = set(schema["properties"]["qa_history"]["items"]["properties"].keys())
        for qa_entry in final_bg.get("qa_history", []):
            self.assertTrue(set(qa_entry.keys()).issubset(allowed_qa_keys))
        allowed_dep_keys = set(schema["properties"]["deploy_history"]["items"]["properties"].keys())
        for dep_entry in final_bg.get("deploy_history", []):
            self.assertTrue(set(dep_entry.keys()).issubset(allowed_dep_keys))

    def test_fused_final_gate_failure_releases_dev_done_lock_without_deadlock(self) -> None:
        # REL-01 regression: Fused Final Gate FAILED with --fail-tasks transitions DEV_DONE -> FAILED_VALIDATION
        # and immediately unlocks retry on 'pro' without deadlocking locked_files!
        self._create_sample_backlog(collision_in_wave_1=False)
        bg = json.loads((self.run_dir / "03-backlog.json").read_text(encoding="utf-8"))
        bg["waves"] = [bg["waves"][0]]
        (self.run_dir / "03-backlog.json").write_text(json.dumps(bg, indent=2), encoding="utf-8")
        run_cli("validate-backlog", "--run-dir", str(self.run_dir))

        for tid in ("TASK-01", "TASK-02"):
            run_cli("update-task", "--run-dir", str(self.run_dir), "--task-id", tid, "--status", "DEV_DONE")

        fail_qa = json.loads(
            run_cli(
                "record-qa",
                "--run-dir",
                str(self.run_dir),
                "--verdict",
                "FAILED",
                "--fail-tasks",
                "TASK-02",
                "--summary",
                "TASK-02 has SQL injection in src/module_b.py",
            ).stdout
        )
        self.assertEqual(fail_qa["action"], "RETRY_FAILED_TASKS")
        self.assertEqual(fail_qa["fused_failed_tasks"], ["TASK-02"])

        # next-ready-tasks immediately unlocks TASK-02 on 'pro' (NOT deadlocked!)
        sched = json.loads(run_cli("next-ready-tasks", "--run-dir", str(self.run_dir)).stdout)
        self.assertEqual(sched["status"], "TASKS_READY")
        self.assertEqual([t["id"] for t in sched["executable_tasks"]], ["TASK-02"])
        self.assertEqual(sched["executable_tasks"][0]["recommended_model"], "pro")

    def test_auto_partition_adds_explicit_depends_on_preserving_precedence_on_retry(self) -> None:
        # DES-02 regression: auto-partitioned colliding TASK-02 gets TASK-01 in depends_on,
        # so TASK-02 stays blocked even while TASK-01 is FAILED_VALIDATION!
        self._create_sample_backlog(collision_in_wave_1=True)
        res = run_cli("validate-backlog", "--run-dir", str(self.run_dir))
        self.assertEqual(res.returncode, 0, res.stderr)

        bg = json.loads((self.run_dir / "03-backlog.json").read_text(encoding="utf-8"))
        t2 = bg["waves"][1]["tasks"][0]
        self.assertEqual(t2["id"], "TASK-02")
        self.assertIn("TASK-01", t2["depends_on"])

        # Fail TASK-01 -> next-ready-tasks must ONLY dispatch TASK-01 retry, never TASK-02!
        run_cli(
            "update-task",
            "--run-dir",
            str(self.run_dir),
            "--task-id",
            "TASK-01",
            "--status",
            "FAILED_VALIDATION",
            "--feedback",
            "Fix bug",
        )
        sched = json.loads(run_cli("next-ready-tasks", "--run-dir", str(self.run_dir)).stdout)
        self.assertEqual([t["id"] for t in sched["executable_tasks"]], ["TASK-01"])


if __name__ == "__main__":
    unittest.main()
