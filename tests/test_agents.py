"""Validate portable role definitions and Codex discovery paths."""

from pathlib import Path
import re
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[1]
ROLES = {
    "orchestrator": ("orchestration", "research-planning", "review-handoff"),
    "data-engineer": ("data-management", "collect-bars", "audit-bars"),
    "quant-researcher": ("strategy-research", "define-hypothesis", "specify-strategy"),
    "backtest-engineer": ("backtesting", "simulate-trades", "reconcile-ledger"),
    "statistical-validator": ("statistical-validation", "review-protocol", "validate-study"),
}
SKILLS = {name for _, *skills in ROLES.values() for name in skills}


class AgentRegistryTest(unittest.TestCase):
    def test_shared_roles(self):
        entry = (ROOT / "AGENTS.md").read_text()
        for role, (rule, *skills) in ROLES.items():
            with self.subTest(role=role):
                path = ROOT / "agents" / f"{role}.md"
                self.assertIn(f"(agents/{role}.md)", entry)
                links = set(re.findall(r"\]\(([^)]+)\)", path.read_text()))
                expected = {"../instructions/common.md", f"../instructions/{rule}.md"}
                expected.update(f"../skills/{s}/SKILL.md" for s in skills)
                self.assertTrue(expected <= links, expected - links)
                for ref in expected:
                    self.assertTrue((path.parent / ref).is_file(), ref)

    def test_codex_roles(self):
        adapters = ROOT / ".codex/agents"
        expected = {role.replace("-", "_") for role in ROLES if role != "orchestrator"}
        self.assertEqual({p.stem for p in adapters.glob("*.toml")}, expected)
        for name in expected:
            with self.subTest(name=name):
                agent = tomllib.loads((adapters / f"{name}.toml").read_text())
                self.assertEqual(agent["name"], name)
                self.assertTrue(agent["description"].strip())
                ref = f"agents/{name.replace('_', '-')}.md"
                self.assertIn(ref, agent["developer_instructions"])

    def test_skill_sources_and_discovery(self):
        catalog = (ROOT / "docs/skills.md").read_text()
        sources = ROOT / "skills"
        adapters = ROOT / ".agents/skills"
        self.assertEqual({p.parent.name for p in sources.glob("*/SKILL.md")}, SKILLS)
        self.assertEqual({p.name for p in adapters.iterdir() if not p.name.startswith(".")}, SKILLS)
        for name in SKILLS:
            with self.subTest(skill=name):
                link = adapters / name
                self.assertTrue(link.is_symlink())
                self.assertFalse(link.readlink().is_absolute())
                self.assertEqual(link.resolve(strict=True), sources / name)
                header, body = (link / "SKILL.md").read_text().split("---\n", 2)[1:]
                self.assertIn(f"name: {name}", header.splitlines())
                self.assertIn(f" {name} |", catalog)
                self.assertTrue(body.strip())
