import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import author


class _FakeResponse:
    headers = {"Content-Type": "application/json"}

    def __init__(self, payload):
        self._raw = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _stream(*chunks):
    events = [f"data: {json.dumps(chunk)}\n\n" for chunk in chunks]
    response = io.BytesIO(("".join(events) + "data: [DONE]\n\n").encode())
    response.headers = {"Content-Type": "text/event-stream; charset=utf-8"}
    return response


class AuthorTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_read_key_prefers_env_and_validates_key_file_permissions(self):
        with patch.dict(os.environ, {"MINIMAX_API_KEY": "env-secret"}, clear=False):
            self.assertEqual(author.read_key(), "env-secret")

        key_file = self.root / ".config" / "visual-frontend" / "minimax-api-key"
        key_file.parent.mkdir(parents=True)
        with patch.dict(os.environ, {"MINIMAX_API_KEY": ""}, clear=False), patch.object(Path, "home", return_value=self.root):
            with self.assertRaisesRegex(ValueError, "Set MINIMAX_API_KEY"):
                author.read_key()

            key_file.write_text("file-secret\n", encoding="utf-8")
            key_file.chmod(0o644)
            with self.assertRaisesRegex(ValueError, "chmod 600"):
                author.read_key()

            key_file.chmod(0o600)
            self.assertEqual(author.read_key(), "file-secret")

            key_file.write_text("   \n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "empty"):
                author.read_key()

    def test_image_part_validates_type_and_size(self):
        png = self.root / "shot.png"
        png.write_bytes(b"\x89PNG\r\n\x1a\n1234")
        part = author.image_part(png)
        self.assertEqual(part["type"], "image_url")
        self.assertTrue(part["image_url"]["url"].startswith("data:image/png;base64,"))

        bad_ext = self.root / "shot.bmp"
        bad_ext.write_bytes(b"BM")
        with self.assertRaisesRegex(ValueError, "PNG, JPEG, GIF, or WebP"):
            author.image_part(bad_ext)

        huge = self.root / "huge.webp"
        huge.write_bytes(b"0" * (10_000_001))
        with self.assertRaisesRegex(ValueError, "up to 10 MB"):
            author.image_part(huge)

    def test_request_candidate_happy_path_and_error_guards(self):
        png = self.root / "ref.png"
        png.write_bytes(b"\x89PNG\r\n\x1a\n")
        captured = {}

        def fake_open(req, timeout=0):
            captured["url"] = req.full_url
            captured["auth"] = req.get_header("Authorization")
            captured["body"] = json.loads(req.data.decode("utf-8"))
            return _FakeResponse({
                "id": "req-1",
                "model": author.MODEL,
                "usage": {"total_tokens": 42},
                "choices": [{"finish_reason": "stop", "message": {"content": "--- a\n+++ b"}}],
            })

        with patch.object(author, "urlopen", side_effect=fake_open):
            res = author.request_candidate("prompt text", [png], "secret-key")
        self.assertEqual(captured["url"], author.ENDPOINT)
        self.assertEqual(captured["auth"], "Bearer secret-key")
        self.assertEqual(captured["body"]["max_completion_tokens"], 131_072)
        self.assertEqual(captured["body"]["reasoning_effort"], "high")
        self.assertEqual(len(captured["body"]["messages"][0]["content"]), 2)
        self.assertEqual(res["output"], "--- a\n+++ b")

        # Model identity mismatch
        with patch.object(author, "urlopen", return_value=_FakeResponse({
            "model": "MiniMax-Other",
            "choices": [{"finish_reason": "stop", "message": {"content": "ok"}}],
        })):
            with self.assertRaisesRegex(ValueError, "Expected MiniMax-M4"):
                author.request_candidate("p", [], "k")

        # API base_resp error
        with patch.object(author, "urlopen", return_value=_FakeResponse({
            "base_resp": {"status_code": 1004, "status_msg": "bad key"},
        })):
            with self.assertRaisesRegex(ValueError, "MiniMax API error 1004"):
                author.request_candidate("p", [], "k")

        # Truncated finish_reason
        with patch.object(author, "urlopen", return_value=_FakeResponse({
            "model": author.MODEL,
            "choices": [{"finish_reason": "length", "message": {"content": "partial"}}],
        })):
            with self.assertRaisesRegex(ValueError, "did not complete"):
                author.request_candidate("p", [], "k")

        # HTTP error extracts message
        http_err = HTTPError(
            author.ENDPOINT, 429, "Too Many Requests", {},
            io.BytesIO(json.dumps({"error": {"message": "rate limited"}}).encode("utf-8")),
        )
        with patch.object(author, "urlopen", side_effect=http_err):
            with self.assertRaisesRegex(ValueError, "HTTP 429 \\(rate limited\\)"):
                author.request_candidate("p", [], "k")

    def test_stream_keeps_final_content_and_usage_beyond_old_limit(self):
        def chunk(delta, finish=None):
            return {"model": author.MODEL, "id": "req-2", "choices": [
                {"delta": delta, "finish_reason": finish}
            ]}

        usage = {"completion_tokens": 20_000}
        output = "+<li>Item</li>\n" * 3000
        response = _stream(
            chunk({"reasoning_content": "internal"}),
            chunk({"content": output}),
            chunk({"content": "+</ul>"}, "stop"),
            {"model": author.MODEL, "choices": [], "usage": usage},
        )
        with patch.object(author, "urlopen", return_value=response) as send:
            result = author.request_candidate("brief", [], "key")
        body = json.loads(send.call_args.args[0].data)
        self.assertTrue(body["stream"])
        self.assertTrue(body["stream_options"]["include_usage"])
        self.assertEqual(result, {"model": author.MODEL, "request_id": "req-2",
                                  "usage": usage, "output": output + "+</ul>"})

    def test_cli_length_reports_budget_and_retry_without_emitting_partial_output(self):
        brief = self.root / "brief.md"
        brief.write_text("Build a list", encoding="utf-8")
        for limit in (16_384, 262_144):
            with self.subTest(limit=limit):
                response = _stream(
                    {"model": author.MODEL, "choices": [
                        {"delta": {"content": "partial"}, "finish_reason": "length"}]},
                    {"model": author.MODEL, "choices": [], "usage": {"completion_tokens": limit}},
                )
                with (
                    patch.object(sys, "argv", ["author.py", str(brief), "--max-completion-tokens", str(limit)]),
                    patch.object(sys, "stderr", io.StringIO()) as err,
                    patch.object(sys, "stdout", io.StringIO()) as out,
                    patch.object(author, "read_key", return_value="key"),
                    patch.object(author, "urlopen", return_value=response) as send,
                ):
                    self.assertEqual(author.main(), 1)
                send.assert_called_once()
                self.assertEqual(json.loads(send.call_args.args[0].data)["max_completion_tokens"], limit)
                self.assertEqual(out.getvalue(), "")
                self.assertNotIn("partial", err.getvalue())
                self.assertIn("length", err.getvalue())
                self.assertIn(f"max_completion_tokens={limit}", err.getvalue())
                self.assertIn(f", completion_tokens={limit}", err.getvalue())
                if limit == 262_144:
                    self.assertIn("Split", err.getvalue())
                else:
                    self.assertIn("--max-completion-tokens 262144", err.getvalue())

    def test_rejects_out_of_range_budgets_before_sending(self):
        with patch.object(author, "urlopen") as send:
            for limit in (0, -1, 262_145):
                with self.subTest(limit=limit), self.assertRaisesRegex(ValueError, "262144"):
                    author.request_candidate("brief", [], "key", max_completion_tokens=limit)
            send.assert_not_called()

    def test_stream_without_stop_cannot_return_a_partial_candidate(self):
        response = _stream({"model": author.MODEL, "choices": [{"delta": {"content": "partial"}}]})
        with patch.object(author, "urlopen", return_value=response):
            with self.assertRaisesRegex(ValueError, "did not complete"):
                author.request_candidate("brief", [], "key")

    def test_stream_rejects_provider_error_after_content(self):
        response = _stream(
            {"model": author.MODEL, "choices": [{"delta": {"content": "partial"}}]},
            {"error": {"message": "rate limited"}},
        )
        with patch.object(author, "urlopen", return_value=response):
            with self.assertRaisesRegex(ValueError, "rate limited"):
                author.request_candidate("brief", [], "key")

    def test_main_sends_no_muds_shared_design_bar(self):
        brief = self.root / "brief.md"
        brief.write_text("Make the queue status readable", encoding="utf-8")
        design_bar = Path(author.__file__).resolve().parents[1] / "no-mud" / "references" / "design-bar.md"
        with (
            patch.object(sys, "argv", ["author.py", str(brief)]),
            patch.object(sys, "stdout", io.StringIO()),
            patch.object(author, "read_key", return_value="fixture-key"),
            patch.object(author, "request_candidate", return_value={"output": "candidate"}) as request,
        ):
            self.assertEqual(author.main(), 0)
        prompt = request.call_args.args[0]
        self.assertIn(design_bar.read_text(encoding="utf-8"), prompt)
        self.assertIn(brief.read_text(encoding="utf-8"), prompt)

    def test_main_redacts_key_and_rejects_empty_brief(self):
        brief = self.root / "brief.md"
        brief.write_text("   \n", encoding="utf-8")
        err = io.StringIO()
        with patch.object(sys, "argv", ["author.py", str(brief)]), patch.object(sys, "stderr", err):
            self.assertEqual(author.main(), 1)
        self.assertIn("empty", err.getvalue())

        brief.write_text("Fix button spacing", encoding="utf-8")
        err = io.StringIO()
        secret = "sk-super-secret-token"
        with (
            patch.object(sys, "argv", ["author.py", str(brief)]),
            patch.dict(os.environ, {"MINIMAX_API_KEY": secret}, clear=False),
            patch.object(author, "request_candidate", side_effect=ValueError(f"boom {secret}")),
            patch.object(sys, "stderr", err),
        ):
            self.assertEqual(author.main(), 1)
        self.assertNotIn(secret, err.getvalue())
        self.assertIn("[redacted]", err.getvalue())


if __name__ == "__main__":
    unittest.main()
