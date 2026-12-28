import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "skills" / "lemmings-orchestrate" / "scripts"
BRIDGE_SCRIPT = SCRIPTS_DIR / "_cerberus_bridge.py"
BOMBER_SCRIPT = SCRIPTS_DIR / "run_bomber_checks.py"
STATE_SCRIPT = SCRIPTS_DIR / "state_manager.py"
SCHEMA_PATH = REPO_ROOT / "skills" / "lemmings-orchestrate" / "resources" / "schemas" / "backlog.schema.json"


def _load_bridge():
    spec = importlib.util.spec_from_file_location("_cerberus_bridge", BRIDGE_SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def _create_fake_cerberus_skill(base_dir: Path) -> Path:
    skill_dir = base_dir / "cerberus"
    refs = skill_dir / "references"
    refs.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text("# Cerberus Skill\n", encoding="utf-8")
    for name in (
        "security-web-api.md",
        "security-mobile.md",
        "security-cloud-iac.md",
        "security-llm-ai.md",
        "performance-reliability.md",
        "maintainability-pragmatic-design.md",
    ):
        (refs / name).write_text(f"# Checklist {name}\n- Check rule for {name}\n", encoding="utf-8")
    return skill_dir


class TestCerberusBridgeIntegration(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp_dir.name)
        self.workspace = self.root / "repo"
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.cerberus_dir = _create_fake_cerberus_skill(self.root / "fake_plugins")
        self.bridge = _load_bridge()

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_progressive_disclosure_selects_only_matching_references_and_governance_docs(self) -> None:
        # 1. Python + LLM repo with ARCHITECTURE.md and ADR
        (self.workspace / "ARCHITECTURE.md").write_text("# Architecture\n", encoding="utf-8")
        adr_dir = self.workspace / "docs" / "adr"
        adr_dir.mkdir(parents=True, exist_ok=True)
        (adr_dir / "001-auth.md").write_text("# ADR 001\n", encoding="utf-8")

        ctx = self.bridge.build_cerberus_context(
            workspace=self.workspace,
            touched_files={"src/agent_prompt.py", "src/api.py"},
            mode_override="auto",
            skill_dir_override=self.cerberus_dir,
            include_prompt_block=True,
        )
        self.assertTrue(ctx["active"])
        self.assertTrue(ctx["installed"])
        self.assertIn("ARCHITECTURE.md", ctx["governance_docs"])
        self.assertIn("docs/adr/001-auth.md", ctx["governance_docs"])
        self.assertIn("security-web-api.md", ctx["loaded_references"])
        self.assertIn("security-llm-ai.md", ctx["loaded_references"])
        self.assertIn("performance-reliability.md", ctx["loaded_references"])
        self.assertIn("maintainability-pragmatic-design.md", ctx["loaded_references"])
        self.assertNotIn("security-mobile.md", ctx["loaded_references"])
        self.assertNotIn("security-cloud-iac.md", ctx["loaded_references"])
        self.assertIn("CERBERUS THREE-HEADED GATE PROTOCOL", ctx["prompt_block"])
        self.assertIn("ARCHITECTURE.md", ctx["prompt_block"])

        # 2. Flutter + Terraform repo loads mobile & cloud_iac references
        mobile_ws = self.root / "mobile_repo"
        mobile_ws.mkdir(parents=True, exist_ok=True)
        (mobile_ws / "pubspec.yaml").write_text("name: demo\n", encoding="utf-8")
        ctx_mob = self.bridge.build_cerberus_context(
            workspace=mobile_ws,
            touched_files={"lib/main.dart", "infra/main.tf"},
            mode_override="auto",
            skill_dir_override=self.cerberus_dir,
            include_prompt_block=False,
        )
        self.assertTrue(ctx_mob["active"])
        self.assertIn("security-mobile.md", ctx_mob["loaded_references"])
        self.assertIn("security-cloud-iac.md", ctx_mob["loaded_references"])
        self.assertEqual(ctx_mob["prompt_block"], "")

    def test_disabled_and_graceful_fallback_when_cerberus_missing(self) -> None:
        # 1. Explicit disabled stays inactive even if installed
        ctx_dis = self.bridge.build_cerberus_context(
            workspace=self.workspace,
            touched_files={"src/app.py"},
            mode_override="disabled",
            skill_dir_override=self.cerberus_dir,
        )
        self.assertFalse(ctx_dis["active"])
        self.assertIsNone(ctx_dis["warning"])

        # 2. Missing Cerberus under 'auto' -> silent graceful fallback
        empty_home = self.root / "empty_home"
        empty_home.mkdir(parents=True, exist_ok=True)
        with mock.patch.dict(os.environ, {"HOME": str(empty_home)}, clear=False):
            os.environ.pop("CERBERUS_SKILL_DIR", None)
            with mock.patch.object(Path, "home", return_value=empty_home):
                ctx_auto = self.bridge.build_cerberus_context(
                    workspace=self.workspace,
                    touched_files={"src/app.py"},
                    mode_override="auto",
                )
                self.assertFalse(ctx_auto["active"])
                self.assertFalse(ctx_auto["installed"])
                self.assertIsNone(ctx_auto["warning"])

                # 3. Missing Cerberus under 'enabled' -> graceful fallback with explicit warning
                ctx_en = self.bridge.build_cerberus_context(
                    workspace=self.workspace,
                    touched_files={"src/app.py"},
                    mode_override="enabled",
                )
                self.assertFalse(ctx_en["active"])
                self.assertIsNotNone(ctx_en["warning"])
                self.assertIn("falling back", ctx_en["warning"])

    def test_bomber_cli_record_qa_and_final_summary_cerberus_e2e_and_schema(self) -> None:
        run_id = "20261228-cerberus-e2e"
        run_dir = self.workspace / ".lemmings" / "runs" / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        (self.workspace / "src").mkdir(parents=True, exist_ok=True)
        (self.workspace / "src" / "service.py").write_text("def ok():\n    return True\n", encoding="utf-8")

        subprocess.run(
            [sys.executable, str(STATE_SCRIPT), "init-run", "--workspace", str(self.workspace), "--run-id", run_id, "--spec", "docs/spec.md"],
            check=True,
            capture_output=True,
            text=True,
        )

        backlog = {
            "run_id": run_id,
            "step": "03-backlog",
            "spec_path": "docs/spec.md",
            "plan_path": f".lemmings/runs/{run_id}/02-implementation-plan.md",
            "status": "ALL_VERIFIED",
            "config": {
                "max_task_retries": 3,
                "max_qa_retries": 2,
                "cerberus_gate": "auto",
                "qa_commands": {"unit_test": "python3 -c 'exit(0)'"},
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
                            "title": "Service",
                            "description": "Implement service",
                            "depends_on": [],
                            "target_files": ["src/service.py"],
                            "test_files": [],
                            "acceptance_criteria": ["Returns True"],
                            "verification_cmd": "python3 -c 'exit(0)'",
                            "status": "VERIFIED",
                            "attempts": 1,
                        }
                    ],
                }
            ],
        }
        (run_dir / "03-backlog.json").write_text(json.dumps(backlog, indent=2), encoding="utf-8")

        env = dict(os.environ)
        env["CERBERUS_SKILL_DIR"] = str(self.cerberus_dir)
        bomber_proc = subprocess.run(
            [
                sys.executable,
                str(BOMBER_SCRIPT),
                "--workspace",
                str(self.workspace),
                "--run-dir",
                str(run_dir),
                "--include-cerberus-context",
            ],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        self.assertEqual(bomber_proc.returncode, 0, bomber_proc.stderr)
        bomber_out = json.loads(bomber_proc.stdout)
        self.assertTrue(bomber_out["overall_passed"])
        self.assertTrue(bomber_out["cerberus_gate"]["active"])
        self.assertIn("CERBERUS THREE-HEADED GATE PROTOCOL", bomber_out["cerberus_gate"]["prompt_block"])

        # Record QA with Cerberus APPROVED_WITH_WARNINGS + non-blocking warnings
        warnings = ["[PERF-01] Consider caching config reads in src/service.py:1"]
        rec_proc = subprocess.run(
            [
                sys.executable,
                str(STATE_SCRIPT),
                "record-qa",
                "--run-dir",
                str(run_dir),
                "--verdict",
                "PASSED",
                "--cerberus-verdict",
                "APPROVED_WITH_WARNINGS",
                "--warnings-json",
                json.dumps(warnings),
                "--summary",
                "QA passed; Cerberus approved with 1 non-blocking warning.",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(rec_proc.returncode, 0, rec_proc.stderr)
        rec_out = json.loads(rec_proc.stdout)
        self.assertEqual(rec_out["cerberus_verdict"], "APPROVED_WITH_WARNINGS")
        self.assertEqual(rec_out["cerberus_warnings_count"], 1)

        # Finalize run -> 08-final-summary.md includes Cerberus verdict & warnings
        fin_proc = subprocess.run(
            [sys.executable, str(STATE_SCRIPT), "finalize-run", "--run-dir", str(run_dir), "--overwrite-summary"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(fin_proc.returncode, 0, fin_proc.stderr)
        summary_md = (run_dir / "08-final-summary.md").read_text(encoding="utf-8")
        self.assertIn("APPROVED_WITH_WARNINGS", summary_md)
        self.assertIn("[PERF-01] Consider caching config reads", summary_md)

        # Verify strict backlog.schema.json compliance (ARCH-01)
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        saved_bg = json.loads((run_dir / "03-backlog.json").read_text(encoding="utf-8"))
        self.assertTrue(set(saved_bg["config"].keys()).issubset(set(schema["properties"]["config"]["properties"].keys())))
        qa_allowed = set(schema["properties"]["qa_history"]["items"]["properties"].keys())
        for qa_entry in saved_bg["qa_history"]:
            self.assertTrue(set(qa_entry.keys()).issubset(qa_allowed))


if __name__ == "__main__":
    unittest.main()
