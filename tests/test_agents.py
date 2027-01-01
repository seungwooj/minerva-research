"""Check project role definitions and the handoff paths used by Codex."""

from pathlib import Path
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[1]


class AgentRegistryTest(unittest.TestCase):
    def test_role_bindings(self):
        roles = {
            "data_engineer": ("data", "collect-bars", "audit-bars"),
            "quant_researcher": ("researcher", "define-hypothesis", "specify-strategy"),
            "backtest_engineer": ("backtester", "simulate-trades", "reconcile-ledger"),
            "statistical_validator": ("validator", "review-protocol", "validate-study"),
        }
        for name, (role, *skills) in roles.items():
            with self.subTest(name=name):
                path = ROOT / ".codex" / "agents" / f"{name}.toml"
                agent = tomllib.loads(path.read_text())
                self.assertEqual(agent["name"], name)
                self.assertTrue(agent["description"].strip())
                paths = [f"docs/roles/{role}.md"]
                paths.extend(f".agents/skills/{s}/SKILL.md" for s in skills)
                for ref in paths:
                    self.assertIn(ref, agent["developer_instructions"])
                    self.assertTrue((ROOT / ref).is_file(), ref)

    def test_skills_match_catalog(self):
        catalog = (ROOT / "docs/skills.md").read_text()
        names = set()
        for path in (ROOT / ".agents/skills").glob("*/SKILL.md"):
            header, body = path.read_text().split("---\n", 2)[1:]
            name = path.parent.name
            self.assertIn(f"name: {name}", header.splitlines())
            self.assertIn(f" {name} |", catalog)
            self.assertTrue(body.strip())
            names.add(name)
        self.assertEqual(len(names), 10)
        self.assertTrue({"research-planning", "review-handoff"} <= names)
