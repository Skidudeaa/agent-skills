"""Exercise capture, repeated compaction and resume through the actual CLI."""

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
FIRST = """## Now
PacketParser rejects empty input. test_empty returns E_RANGE.
## Next
In packet.py, check length before reading the header. Expect E_EMPTY.
## Keep
- [input-contract] Preserve the public read_packet(data) call.
- [dead-end-padding] Padding empty input produced a spurious zero packet.
## Finish
Both empty and valid packets pass.
"""
SECOND = """## Now
The empty case passes. The valid packet still fails its checksum.
## Next
Inspect checksum in packet.py against test_valid.
## Finish
Both cases pass.
"""


class CheckpointTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()

    def run_script(self, name, *args, record=None, cwd=None):
        return subprocess.run(
            [sys.executable, str(SCRIPTS / name), *map(str, args)],
            input=record, cwd=cwd or self.root, capture_output=True, text=True,
        )

    def save(self, record, *args):
        result = self.run_script("save.py", "packet", *args, record=record)
        self.assertEqual(result.returncode, 0, result.stderr)
        return Path(result.stdout.strip())

    def test_rolling_cut_pins_exact_old_facts_and_expires_superseded_work(self):
        first = self.save(FIRST)
        second = self.save(SECOND, "--prior", first)
        self.assertIn("- [dead-end-padding] Padding empty input produced", second.read_text())
        self.assertNotIn("Expect E_EMPTY.", second.read_text())
        changed = SECOND.replace("## Finish", "## Keep\n- [input-contract] Accept a stream.\n## Finish")
        refused = self.run_script("save.py", "packet", "--prior", second, record=changed)
        self.assertNotEqual(refused.returncode, 0)
        third = self.save(changed, "--prior", second, "--resolve", "input-contract", "--resolve", "dead-end-padding")
        self.assertIn("Accept a stream.", third.read_text())
        self.assertNotIn("dead-end-padding", third.read_text())
        self.assertIn("read_packet(data)", first.read_text())

    def test_validation_accounts_for_watched_workspace_state_and_tampering(self):
        watched = self.root / "packet.py"
        watched.write_text("EMPTY = 1\n")
        first = self.save(FIRST, "--watch", "packet.py")
        self.assertEqual(self.run_script("validate_state.py", "--check-resume", first).returncode, 0)
        watched.write_text("EMPTY = 2\n")
        drift = self.run_script("validate_state.py", "--check-resume", first)
        self.assertEqual(drift.returncode, 1)
        self.assertIn("packet.py", drift.stdout)
        first.with_name("changes.json").write_text("{}")
        self.assertEqual(self.run_script("validate_state.py", "--check-resume", first).returncode, 2)

    def test_repeat_requires_current_binding_and_lookup_follows_the_new_cut(self):
        first = self.save(FIRST, "--session-id", "codex:a")
        missing = self.run_script("save.py", "packet", "--prior", first, record=SECOND)
        self.assertEqual(missing.returncode, 1)
        self.assertIn("--session-id", missing.stderr)
        second = self.save(SECOND, "--prior", first, "--session-id", "codex:a")
        other = self.save(SECOND, "--prior", second, "--session-id", "claude:a")
        self.save(SECOND, "--prior", second, "--unbound")
        for session, expected in (("codex:a", second), ("claude:a", other)):
            check = self.run_script("validate_state.py", "--session-id", session)
            self.assertEqual(check.returncode, 0, check.stderr)
            self.assertEqual(check.stdout.splitlines()[0], str(expected))
            self.assertIn("no file contents checked", check.stdout)
        unknown = self.run_script("validate_state.py", "--session-id", "codex:b")
        self.assertEqual(unknown.returncode, 2)
        self.assertNotIn("state.md", unknown.stdout)
        invalid = self.run_script("save.py", "packet", "--session-id", "a", record=FIRST)
        self.assertNotEqual(invalid.returncode, 0)

    def test_tracked_bytes_detect_git_hidden_edits_and_legacy_records_still_validate(self):
        def git(*args):
            subprocess.run(["git", *args], cwd=self.root, check=True)
        git("init", "-q")
        target = self.root / "file"
        target.write_text("original")
        git("add", "file")
        git("update-index", "--assume-unchanged", "file")
        state = self.save(FIRST, "--watch", "file")
        target.write_text("replacement")
        drift = self.run_script("validate_state.py", "--check-resume", state)
        self.assertEqual(drift.returncode, 1, drift.stderr)
        self.assertIn("file: local changed", drift.stdout)
        target.write_text("original")
        meta = json.loads(state.with_name("meta.json").read_text())
        evidence = json.loads(state.with_name("changes.json").read_text())
        del evidence["paths"]["file"]["local"]
        raw = json.dumps(evidence).encode()
        state.with_name("changes.json").write_bytes(raw)
        meta.update(format=1, changes_sha256=hashlib.sha256(raw).hexdigest())
        state.with_name("meta.json").write_text(json.dumps(meta))
        legacy = self.run_script("validate_state.py", "--check-resume", state)
        self.assertEqual(legacy.returncode, 0, legacy.stderr)
        self.assertIn("Git only", legacy.stdout)

    def test_bad_metadata_is_a_validation_error(self):
        first = self.save(FIRST)
        first.with_name("meta.json").write_text("null")
        check = self.run_script("validate_state.py", "--check-resume", first)
        self.assertEqual(check.returncode, 2)
        self.assertIn("unrecognized checkpoint metadata", check.stderr)

    def test_parallel_captures_keep_separate_records_and_leave_git_clean(self):
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        with ThreadPoolExecutor(2) as worker:
            captures = list(worker.map(lambda sid: self.save(FIRST, "--session-id", sid), ["codex:a", "claude:b"]))
        self.assertNotEqual(*captures)
        for path, sid in zip(captures, ["codex:a", "claude:b"]):
            self.assertEqual(json.loads(path.with_name("meta.json").read_text())["session_id"], sid)
        status = subprocess.check_output(["git", "status", "--porcelain"], cwd=self.root)
        self.assertEqual(status, b"")

    def test_missing_next_or_duplicate_anchor_cannot_publish(self):
        for bad in (FIRST.replace("## Next", "## Keep"), FIRST.replace("dead-end-padding", "input-contract")):
            self.assertNotEqual(self.run_script("save.py", "packet", record=bad).returncode, 0)
        self.assertFalse((self.root / ".compact-session").exists())

    def test_subdirectory_relative_watch_is_refused_not_recorded_missing(self):
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        (self.root / "src").mkdir()
        (self.root / "src" / "packet.py").write_text("EMPTY = 1\n")
        wrong = self.run_script("save.py", "packet", "--watch", "packet.py", record=FIRST, cwd=self.root / "src")
        self.assertEqual(wrong.returncode, 1)
        self.assertIn("--watch src/packet.py", wrong.stderr)
        right = self.run_script("save.py", "packet", "--watch", "src/packet.py", record=FIRST, cwd=self.root / "src")
        self.assertEqual(right.returncode, 0, right.stderr)
        future = self.run_script("save.py", "packet", "--watch", "src/new.py", record=FIRST, cwd=self.root / "src")
        self.assertEqual(future.returncode, 0, future.stderr)
        self.assertIn("does not exist yet", future.stderr)


if __name__ == "__main__":
    unittest.main()
