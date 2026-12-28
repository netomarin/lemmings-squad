import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestMarketplacePluginContract(unittest.TestCase):
    def test_root_plugin_manifest_and_assets_compliance(self) -> None:
        manifest_path = REPO_ROOT / "plugin.json"
        self.assertTrue(manifest_path.is_file(), "plugin.json must exist at repository root")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

        self.assertEqual(manifest.get("$schema"), "https://antigravity.google/schemas/v1/plugin.json")
        self.assertEqual(manifest.get("name"), "lemmings-squad")
        self.assertTrue(manifest.get("displayName"))
        self.assertTrue(manifest.get("version"))
        self.assertTrue(manifest.get("description"))
        self.assertTrue(manifest.get("homepage", "").startswith("https://"))
        self.assertTrue(manifest.get("repository", "").startswith("https://"))
        self.assertIsInstance(manifest.get("author"), dict)
        self.assertTrue(manifest["author"].get("name"))

        prompts = manifest.get("suggestedPrompts", [])
        self.assertEqual(len(prompts), 3, "Marketplace cards work best with exactly 3 suggestedPrompts")
        self.assertTrue(all(isinstance(p, str) and p.strip() for p in prompts))

        logo_rel = manifest.get("logo", "")
        self.assertFalse(logo_rel.startswith("/") or logo_rel.startswith("http"))
        logo_path = REPO_ROOT / logo_rel
        self.assertTrue(logo_path.is_file(), f"Logo asset missing: {logo_path}")

    def test_rules_agents_md_format_and_size_budget(self) -> None:
        rules_file = REPO_ROOT / "rules" / "AGENTS.md"
        self.assertTrue(rules_file.is_file(), "Plugin rules should live in rules/AGENTS.md")
        raw = rules_file.read_text(encoding="utf-8")
        self.assertFalse(raw.lstrip().startswith("---"), "rules/AGENTS.md should be plain Markdown with no frontmatter")
        self.assertLess(len(raw.encode("utf-8")), 24_000, "rules/AGENTS.md must stay under Antigravity's 24KB cap")

    def test_agents_and_skills_least_privilege_and_zero_hardcoded_paths(self) -> None:
        expected_agents = {
            "lemming-commander.md",
            "lemming-scout.md",
            "lemming-builder.md",
            "lemming-inspector.md",
            "lemming-bomber.md",
            "lemming-floater.md",
            "lemming-basher.md",
        }
        actual_agents = {p.name for p in (REPO_ROOT / "agents").glob("*.md")}
        self.assertEqual(actual_agents, expected_agents)

        expected_skills = {
            "lemmings-init",
            "lemmings-intake",
            "lemmings-orchestrate",
            "lemmings-dashboard",
        }
        actual_skills = {p.parent.name for p in (REPO_ROOT / "skills").glob("*/SKILL.md")}
        self.assertEqual(actual_skills, expected_skills)

        # Least-privilege verification
        inspector_text = (REPO_ROOT / "agents" / "lemming-inspector.md").read_text(encoding="utf-8")
        self.assertNotIn("write_to_file", inspector_text, "lemming-inspector must not have write_to_file")

        for restricted_agent in ("lemming-floater.md", "lemming-basher.md"):
            text = (REPO_ROOT / "agents" / restricted_agent).read_text(encoding="utf-8")
            self.assertNotIn(
                "commandExecutionPolicy: auto",
                text,
                f"{restricted_agent} must not auto-execute external cloud/infra commands",
            )

        # Zero hardcoded plugin install paths or developer home paths across the entire plugin bundle
        forbidden_tokens = [
            "~/.gemini/config/plugins/lemmings-squad",
            ".gemini/config/plugins/lemmings-squad",
            "/Users/",
        ]
        for folder in ("agents", "skills", "rules"):
            for path in (REPO_ROOT / folder).rglob("*"):
                if not path.is_file() or path.suffix not in (".md", ".py", ".json", ".yaml", ".yml"):
                    continue
                if "__pycache__" in path.parts:
                    continue
                content = path.read_text(encoding="utf-8", errors="ignore")
                # Allow docstrings/rules that explicitly say "Never hardcode ~/.gemini/config/plugins/lemmings-squad"
                for line_no, line in enumerate(content.splitlines(), start=1):
                    if "Never hardcode" in line or "never hardcode" in line:
                        continue
                    for tok in forbidden_tokens:
                        self.assertNotIn(
                            tok,
                            line,
                            f"Forbidden hardcoded path '{tok}' in {path.relative_to(REPO_ROOT)}:{line_no}",
                        )

    def test_arbitrary_marketplace_install_directory_works_without_install_sh(self) -> None:
        """
        Simulate an Antigravity Marketplace install into an arbitrary catalog-ID directory
        WITHOUT running install.sh, and verify init, state machine, verify_wave, bomber,
        and dashboard all work end-to-end.
        """
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            installed_plugin = tmp_path / "plugins" / "-1870732469773246571"
            installed_plugin.mkdir(parents=True, exist_ok=True)

            # Copy ONLY the core Marketplace plugin bundle (no install.sh, no extras/)
            for fname in ("plugin.json", "README.md", "LICENSE"):
                shutil.copy2(REPO_ROOT / fname, installed_plugin / fname)
            for dname in ("assets", "agents", "rules", "skills"):
                shutil.copytree(
                    REPO_ROOT / dname,
                    installed_plugin / dname,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
                )

            # Target user project
            ws = tmp_path / "user-project"
            (ws / "src").mkdir(parents=True, exist_ok=True)
            (ws / "src" / "app.py").write_text("def greet():\n    return 'hi'\n", encoding="utf-8")

            init_script = installed_plugin / "skills" / "lemmings-init" / "scripts" / "init_config.py"
            orch_scripts = installed_plugin / "skills" / "lemmings-orchestrate" / "scripts"
            state_script = orch_scripts / "state_manager.py"
            verify_script = orch_scripts / "verify_wave.py"
            bomber_script = orch_scripts / "run_bomber_checks.py"
            dash_script = orch_scripts / "dashboard_server.py"

            # 1. init_config.py --with-templates works from arbitrary plugin dir
            r_init = subprocess.run(
                [sys.executable, str(init_script), "--workspace", str(ws), "--with-templates"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(r_init.returncode, 0, r_init.stderr)
            cfg = json.loads((ws / ".lemmings" / "config.json").read_text(encoding="utf-8"))
            self.assertEqual(cfg["qa"]["cerberus_gate"], "auto")
            self.assertTrue((ws / ".lemmings" / "templates" / "08-final-summary.template.md").is_file())

            # 2. Full state_manager + verify_wave + run_bomber_checks + dashboard_server cycle
            run_id = "20261228-portable-test"
            run_dir = ws / ".lemmings" / "runs" / run_id
            r_run = subprocess.run(
                [sys.executable, str(state_script), "init-run", "--workspace", str(ws), "--run-id", run_id, "--mode", "fast_track", "--prompt", "Portable test"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(r_run.returncode, 0, r_run.stderr)

            backlog = {
                "run_id": run_id,
                "step": "03-backlog",
                "spec_path": f".lemmings/runs/{run_id}/00-request-spec.md",
                "plan_path": f".lemmings/runs/{run_id}/02-implementation-plan.md",
                "status": "READY",
                "config": {
                    "max_task_retries": 3,
                    "max_qa_retries": 2,
                    "qa_commands": {"unit_test": f'"{sys.executable}" -c "exit(0)"'},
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
                                "title": "Check greet",
                                "description": "Verify app.py",
                                "depends_on": [],
                                "target_files": ["src/app.py"],
                                "test_files": [],
                                "acceptance_criteria": ["greet returns hi"],
                                "verification_cmd": f'"{sys.executable}" -c "exit(0)"',
                                "status": "DEV_DONE",
                                "attempts": 0,
                            }
                        ],
                    }
                ],
            }
            (run_dir / "03-backlog.json").write_text(json.dumps(backlog, indent=2), encoding="utf-8")

            r_val = subprocess.run(
                [sys.executable, str(state_script), "validate-backlog", "--run-dir", str(run_dir)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(r_val.returncode, 0, r_val.stderr)

            r_ver = subprocess.run(
                [sys.executable, str(verify_script), "--workspace", str(ws), "--run-dir", str(run_dir), "--wave", "1"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(r_ver.returncode, 0, r_ver.stderr)
            self.assertTrue(json.loads(r_ver.stdout)["all_deterministic_checks_passed"])

            r_bom = subprocess.run(
                [sys.executable, str(bomber_script), "--workspace", str(ws), "--run-dir", str(run_dir)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(r_bom.returncode, 0, r_bom.stderr)
            self.assertTrue(json.loads(r_bom.stdout)["overall_passed"])

            r_dash = subprocess.run(
                [sys.executable, str(dash_script), "--workspace", str(ws), "--json"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(r_dash.returncode, 0, r_dash.stderr)
            dash_out = json.loads(r_dash.stdout)
            self.assertTrue(dash_out.get("ok"))
            self.assertEqual(dash_out["kpis"]["total_runs"], 1)


if __name__ == "__main__":
    unittest.main()
