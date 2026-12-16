"""Check the visible menu after an upgrade from the four-command release."""
from pathlib import Path
import os
import re
import subprocess
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
OLD = {"audit-file", "audit-file-connections", "audit-file-local", "audit-file-resolve-unverified"}
CURRENT = {"audit-file", "audit-file-connections", "audit-file-resolve-unverified"}


class AuditCommands(unittest.TestCase):
    def test_upgrade_drops_retired_commands(self):
        with tempfile.TemporaryDirectory() as tmp:
            roots = [Path(tmp) / name for name in
                     (".agents/skills", ".claude/skills", ".codex/skills", ".gemini/config/skills")]
            for root in roots:
                root.mkdir(parents=True)
                for name in OLD:
                    (root / name).symlink_to(REPO / name)
            subprocess.run(["sh", str(REPO / "install.sh")], env=dict(os.environ, HOME=tmp),
                           check=True, capture_output=True)
            for root in roots:
                with self.subTest(root=root):
                    self.assertEqual({p.name for p in root.glob("audit-file*")}, CURRENT)
                    for name in CURRENT:
                        entry = root / name / "SKILL.md"
                        self.assertEqual(entry.resolve(strict=True), REPO / name / "SKILL.md")
                        self.assertIn(f"name: {name}", entry.read_text().splitlines())
                        for link in re.findall(r"\]\(([^)]+/SKILL\.md)\)", entry.read_text()):
                            self.assertTrue((entry.parent / link).is_file(), link)
