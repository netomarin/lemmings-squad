import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
STATE_MANAGER = REPO_ROOT / "plugin" / "skills" / "lemmings-orchestrate" / "scripts" / "state_manager.py"
CLI_BIN = REPO_ROOT / "bin" / "lemmings"


def run_sm(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(STATE_MANAGER), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def run_lemmings_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(CLI_BIN), *args],
        capture_output=True,
        text=True,
        check=False,
    )


class TestTelemetrySpecLineageAndDashboard(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.tmp.name)
        (self.workspace / "src").mkdir(parents=True, exist_ok=True)
        (self.workspace / "tests").mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _create_verified_backlog(self, run_dir: Path, run_id: str, spec_rel: str, target_file: str) -> None:
        backlog = {
            "run_id": run_id,
            "step": "03-backlog",
            "spec_path": spec_rel,
            "plan_path": f".lemmings/runs/{run_id}/02-implementation-plan.md",
            "status": "READY",
            "config": {
                "max_task_retries": 3,
                "max_qa_retries": 2,
                "qa_commands": {
                    "install": None,
                    "lint": None,
                    "typecheck": None,
                    "unit_test": "python3 -m unittest",
                    "integration_test": None,
                    "security_scan": None,
                    "build": None,
                },
                "deploy": {"enabled": False, "environment": "none", "command": None, "smoke_test_cmd": None},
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
                            "title": f"Implement {target_file}",
                            "description": "Core implementation",
                            "depends_on": [],
                            "target_files": [target_file],
                            "test_files": [],
                            "acceptance_criteria": ["Works as expected"],
                            "verification_cmd": "python3 -c 'print(1)'",
                            "status": "VERIFIED",
                            "attempts": 1,
                        }
                    ],
                }
            ],
        }
        (run_dir / "03-backlog.json").write_text(json.dumps(backlog, indent=2), encoding="utf-8")

    def test_spec_lineage_suggestion_rejections_post_delivery_bugs_human_churn_and_dashboard(self) -> None:
        # 1. Spec 1 (Root Run): Initial delivery with Grill-Me suggestion rejection + 1 plan revision
        run1_id = "20261116-pix-checkout"
        spec1_rel = "docs/specs/pix-checkout.md"
        (self.workspace / "src" / "pix.py").write_text("def pay(): return 'v1'\n", encoding="utf-8")

        res_init1 = run_sm(
            "init-run",
            "--workspace",
            str(self.workspace),
            "--run-id",
            run1_id,
            "--title",
            "Pix Checkout Story",
            "--spec",
            spec1_rel,
            "--work-type",
            "feature",
        )
        self.assertEqual(res_init1.returncode, 0, res_init1.stderr)
        run1_dir = self.workspace / ".lemmings" / "runs" / run1_id

        # Record 3 Grill-Me suggestions offered, 1 rejected by developer
        res_grill = run_sm(
            "record-interaction",
            "--run-dir",
            str(run1_dir),
            "--type",
            "grill_question",
            "--questions-asked",
            "3",
            "--suggestions-offered",
            "3",
            "--suggestions-rejected",
            "1",
            "--reason",
            "Dev rejected polling recommendation and requested webhook callback",
        )
        self.assertEqual(res_grill.returncode, 0, res_grill.stderr)

        # Record 1 Plan revision requested at 02-implementation-plan gate
        res_plan_rev = run_sm(
            "record-interaction",
            "--run-dir",
            str(run1_dir),
            "--type",
            "plan_revision",
            "--suggestions-offered",
            "1",
            "--suggestions-rejected",
            "1",
            "--reason",
            "Split QR code generator into separate adapter",
        )
        self.assertEqual(res_plan_rev.returncode, 0, res_plan_rev.stderr)

        self._create_verified_backlog(run1_dir, run1_id, spec1_rel, "src/pix.py")
        res_fin1 = run_sm(
            "finalize-run",
            "--run-dir",
            str(run1_dir),
            "--summary",
            "Implemented Pix Checkout v1 with webhook callback.",
            "--overwrite-summary",
        )
        self.assertEqual(res_fin1.returncode, 0, res_fin1.stderr)

        # 2. Follow-up Run on the SAME spec (auto-detected via same spec_source -> spec_refinement)
        run2_id = "20261116-pix-expiration-refinement"
        res_init2 = run_sm(
            "init-run",
            "--workspace",
            str(self.workspace),
            "--run-id",
            run2_id,
            "--title",
            "Add QR Code expiration countdown",
            "--spec",
            spec1_rel,
            "--mode",
            "fast_track",
        )
        self.assertEqual(res_init2.returncode, 0, res_init2.stderr)
        out2 = json.loads(res_init2.stdout)
        self.assertEqual(out2["parent_run_id"], run1_id)
        self.assertEqual(out2["spec_lineage_id"], run1_id)
        self.assertEqual(out2["iteration_type"], "spec_refinement")

        run2_dir = self.workspace / ".lemmings" / "runs" / run2_id
        (self.workspace / "src" / "pix.py").write_text("def pay(): return 'v2-with-expiration'\n", encoding="utf-8")
        self._create_verified_backlog(run2_dir, run2_id, spec1_rel, "src/pix.py")
        run_sm("finalize-run", "--run-dir", str(run2_dir), "--summary", "Added expiration countdown.")

        # 3. Direct Post-Delivery Bugfix touching src/pix.py (auto-links to run1_id lineage!)
        (self.workspace / "src" / "pix.py").write_text("def pay(): return 'v2-rounding-bugfixed'\n", encoding="utf-8")
        res_direct = run_sm(
            "record-direct",
            "--workspace",
            str(self.workspace),
            "--title",
            "Fix cents rounding bug in Pix payload",
            "--summary",
            "Fixed Decimal quantization in src/pix.py",
            "--files",
            "src/pix.py",
            "--work-type",
            "bugfix",
        )
        self.assertEqual(res_direct.returncode, 0, res_direct.stderr)
        direct_out = json.loads(res_direct.stdout)["direct_run"]
        self.assertEqual(direct_out["spec_lineage_id"], run1_id)
        self.assertEqual(direct_out["iteration_type"], "post_delivery_bugfix")

        # 4. Simulate developer manually editing src/pix.py in Git AFTER all runs completed (Human Code Churn!)
        (self.workspace / "src" / "pix.py").write_text(
            "def pay(): return 'v2-manual-dev-hot-tweak'\n", encoding="utf-8"
        )

        # 5. Second Spec (Clean First-Time-Right delivery with 0 rejections, 0 follow-ups, 0 manual edits)
        run3_id = "20261116-healthcheck-endpoint"
        (self.workspace / "src" / "health.py").write_text("def health(): return 'ok'\n", encoding="utf-8")
        run_sm(
            "init-run",
            "--workspace",
            str(self.workspace),
            "--run-id",
            run3_id,
            "--title",
            "Healthcheck Endpoint",
            "--mode",
            "fast_track",
            "--prompt",
            "Add /health endpoint",
        )
        run3_dir = self.workspace / ".lemmings" / "runs" / run3_id
        self._create_verified_backlog(
            run3_dir,
            run3_id,
            f".lemmings/runs/{run3_id}/00-request-spec.md",
            "src/health.py",
        )
        run_sm("finalize-run", "--run-dir", str(run3_dir), "--summary", "Delivered /health endpoint.")

        # 6. Compute Metrics and verify Spec Lineage & KPIs
        res_metrics = run_sm("compute-metrics", "--workspace", str(self.workspace))
        self.assertEqual(res_metrics.returncode, 0, res_metrics.stderr)
        metrics = json.loads(res_metrics.stdout)

        kpis = metrics["kpis"]
        self.assertEqual(kpis["total_specs_or_stories"], 2)
        self.assertEqual(kpis["total_runs"], 4)  # 1 full + 2 fast_track + 1 direct
        self.assertEqual(kpis["first_time_right_specs"], 1)  # Only Spec 2 is FTR
        self.assertEqual(kpis["suggestions_offered"], 4)  # 3 grill + 1 plan
        self.assertEqual(kpis["suggestions_rejected"], 2)  # 1 grill + 1 plan
        self.assertEqual(kpis["total_plan_revisions"], 1)
        self.assertEqual(kpis["total_refinement_iterations"], 1)
        self.assertEqual(kpis["total_post_delivery_bugfixes"], 1)

        lineages = {l["spec_lineage_id"]: l for l in metrics["spec_lineages"]}
        pix_lineage = lineages[run1_id]
        self.assertFalse(pix_lineage["first_time_right"])
        self.assertEqual(pix_lineage["total_iterations"], 3)
        self.assertEqual(pix_lineage["refinement_iterations"], 1)
        self.assertEqual(pix_lineage["post_delivery_bugfixes"], 1)
        self.assertEqual(pix_lineage["human_modified_files"], ["src/pix.py"])

        health_lineage = lineages[run3_id]
        self.assertTrue(health_lineage["first_time_right"])
        self.assertEqual(health_lineage["total_iterations"], 1)
        self.assertEqual(health_lineage["human_modified_files"], [])

        # 7. Test `lemmings dashboard --export-html` and `--json`
        html_out = self.workspace / "dashboard.html"
        res_dash = run_lemmings_cli(
            "dashboard",
            "--workspace",
            str(self.workspace),
            "--export-html",
            str(html_out),
            "--json",
        )
        self.assertEqual(res_dash.returncode, 0, res_dash.stderr)
        self.assertTrue(html_out.exists())
        html_text = html_out.read_text(encoding="utf-8")
        self.assertIn("Pix Checkout Story", html_text)
        self.assertIn("First-Time-Right", html_text)


if __name__ == "__main__":
    unittest.main()
