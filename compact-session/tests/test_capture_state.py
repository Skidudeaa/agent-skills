import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from capture_state import capture


class CaptureTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "user.name", "Test")
        self.git("config", "core.hooksPath", os.devnull)

    def git(self, *args):
        return subprocess.check_output(["git", "-C", self.root, *args]).decode().strip()

    def write(self, path, content):
        (self.root / path).write_text(content)

    def state(self, *paths):
        return capture(self.root, paths)

    def commit(self):
        self.git("add", "-A")
        self.git("-c", "commit.gpgsign=false", "commit", "-qm", "test")

    def test_exact_sides_ast_and_same_range_drift(self):
        path = "example.py"
        base = ('def first(token="secret-in-signature"):\n    return "secret-in-body"\n\n'
                'class C:\n    def old(self):\n        return 1\n')
        self.write(path, base)
        self.commit()
        staged = base.replace("secret-in-body", "another-secret")
        self.write(path, staged)
        self.git("add", path)
        self.write(path, staged.replace("def old", "def new"))
        first = self.state(path)
        self.assertEqual(first["branch"], "main")
        self.assertEqual(first["head"], self.git("rev-parse", "HEAD"))
        layers = first["paths"][path]
        a, = layers["staged"]["hunks"]
        b, = layers["unstaged"]["hunks"]
        self.assertEqual((a["old"], a["new"], a["old_symbols"], a["new_symbols"]),
                         ([2, 1], [2, 1], ["first"], ["first"]))
        self.assertEqual(a["git_context"], "first")
        self.assertEqual((b["old"], b["new"], b["old_symbols"], b["new_symbols"]),
                         ([5, 1], [5, 1], ["C.old"], ["C.new"]))
        self.assertNotIn("secret", json.dumps(first))
        self.assertEqual(first, self.state(path))
        self.write(path, staged.replace("def old", "def new") + "# ignored?\n")
        second = self.state(path)["paths"][path]
        self.assertEqual(layers["staged"], second["staged"])
        self.assertNotEqual(layers["unstaged"], second["unstaged"])
        self.write(path, staged.replace("def old(self):", "def new(self, x=2):"))
        third = self.state(path)["paths"][path]["unstaged"]
        self.assertEqual(layers["unstaged"]["hunks"], third["hunks"])
        self.assertNotEqual(layers["unstaged"]["sha256"], third["sha256"])

    def test_deletion_addition_zero_anchors_and_untracked_replacement(self):
        self.write("old.py", "@decorator\ndef deleted():\n    pass\n")
        self.commit()
        self.git("rm", "-q", "old.py")
        self.write("old.py", "new untracked object\n")
        self.write("add.py", "def added():\n    return 5\n")
        self.git("add", "add.py")
        state = self.state("old.py", "add.py")["paths"]
        old = state["old.py"]
        self.assertEqual(old["status"], "untracked")
        self.assertEqual(old["staged"]["change"], "deleted")
        h, = old["staged"]["hunks"]
        self.assertEqual((h["old"], h["new"], h["old_symbols"]), ([1, 3], [0, 0], ["deleted"]))
        self.assertNotIn("new_symbols", h)
        new, = state["add.py"]["staged"]["hunks"]
        self.assertEqual((new["old"], new["new"], new["new_symbols"]), ([0, 0], [1, 2], ["added"]))

    def test_literal_paths_and_scope(self):
        selected = "-[file]*.txt"
        self.write(selected, "private value")
        self.write("-file.txt", "not selected")
        self.write("other", "not selected")
        state = self.state(selected)["paths"]
        self.assertEqual(list(state), [selected])
        self.assertEqual(state[selected]["status"], "untracked")
        self.assertEqual(state[selected]["local"]["sha256"], hashlib.sha256(b"private value").hexdigest())
        self.assertNotIn("private value", json.dumps(state))
        self.commit()
        self.write(selected, "dirty")
        self.write("-file.txt", "another change")
        self.assertEqual(list(self.state(selected)["paths"]), [selected])
        (self.root / "linked").symlink_to(self.root, target_is_directory=True)
        for path in [str(self.root / "other"), "../other", "linked/other", ".git/index", "."]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.state(path)

    def test_binary_rename_and_mode_only(self):
        (self.root / "data").write_bytes(b"\x00first")
        self.write("before", "unchanged\n")
        self.write("script", "#!\n")
        self.commit()
        self.git("config", "core.filemode", "true")
        (self.root / "data").write_bytes(b"\x00second")
        (self.root / "script").chmod(0o755)
        self.git("mv", "before", "after")
        state = self.state("data", "before", "after", "script")["paths"]
        blob = state["data"]["unstaged"]
        self.assertTrue(blob["binary"])
        self.assertEqual(blob["hunks"], [])
        (self.root / "data").write_bytes(b"\x00third")
        self.assertNotEqual(blob, self.state("data")["paths"]["data"]["unstaged"])
        self.assertEqual(state["before"]["staged"], {"change": "renamed-to", "to": "after"})
        self.assertEqual(state["after"]["staged"]["from"], "before")
        self.assertEqual(state["after"]["staged"]["hunks"], [])
        self.assertEqual(state["script"]["unstaged"]["hunks"], [])
        self.assertFalse(state["script"]["unstaged"]["binary"])
        single = self.state("after")
        self.assertEqual(single["paths"]["after"]["staged"]["change"], "added")
        self.assertNotIn("before", json.dumps(single))

    def test_empty_selection_unborn_detached_and_non_git(self):
        self.assertEqual(self.state(), {"branch": "main", "head": None, "paths": {}})
        self.write("f", "contents")
        self.commit()
        self.git("checkout", "-q", "--detach")
        self.assertIsNone(self.state()["branch"])
        self.assertEqual(self.state("missing")["paths"]["missing"]["status"], "missing")
        with tempfile.TemporaryDirectory() as name:
            (Path(name) / "a").write_text("local")
            state = capture(name, ["a"])
            self.assertIsNone(state["head"])
            self.assertEqual(state["paths"]["a"]["status"], "local")

    def test_ignored_selected_file_and_symlink(self):
        self.write(".gitignore", "*.private\n")
        self.write("a.private", "first secret")
        (self.root / "link").symlink_to("a.private")
        before = self.state("a.private", "link")
        self.assertEqual(before["paths"]["a.private"]["status"], "ignored")
        self.assertEqual(before["paths"]["link"]["local"]["kind"], "symlink")
        self.write("a.private", "second secret")
        after = self.state("a.private", "link")
        self.assertNotEqual(before["paths"]["a.private"], after["paths"]["a.private"])
        self.assertEqual(before["paths"]["link"], after["paths"]["link"])
        self.assertNotIn("secret", json.dumps(after))

    def test_merge_conflict_keeps_stage_and_worktree_evidence(self):
        self.write("f", "base\n")
        self.commit()
        self.git("checkout", "-qb", "side")
        self.write("f", "theirs\n")
        self.commit()
        self.git("checkout", "-q", "main")
        self.write("f", "ours\n")
        self.commit()
        result = subprocess.run(["git", "-C", self.root, "merge", "--no-commit", "side"],
                                capture_output=True)
        self.assertEqual(result.returncode, 1)
        before = self.state("f")["paths"]["f"]
        self.assertEqual(before["status"], "unmerged")
        self.assertEqual(set(before["index_stages"]), {"1", "2", "3"})
        self.assertIsNone(before["staged"])
        self.write("f", "resolution\n")
        self.assertNotEqual(before["local"], self.state("f")["paths"]["f"]["local"])
        self.git("add", "f")
        after = self.state("f")["paths"]["f"]
        self.assertEqual(after["status"], "tracked")
        self.assertEqual(after["staged"]["change"], "modified")
