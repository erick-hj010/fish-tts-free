"""2026-12-14 审查修复的回归用例：截断音频、key 权限、Retry-After、输入互斥。"""
import contextlib
import http.client
import io
import importlib.util
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

SOURCE = Path(__file__).resolve().parents[1] / "scripts" / "tts.py"
SPEC = importlib.util.spec_from_file_location("fish_tts_regressions", SOURCE)
tts = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tts)


class TruncatedAudioTests(unittest.TestCase):
    def test_incomplete_read_is_not_success_and_retries(self):
        calls = []

        def flaky(*_args, **_kwargs):
            calls.append(1)
            if len(calls) < 3:
                raise http.client.IncompleteRead(b"abc", 10)
            return 200, b"full-audio"

        with mock.patch.object(tts, "synth_once", side_effect=flaky), \
                mock.patch.object(tts.time, "sleep"):
            self.assertEqual(tts.synth("k", "x"), (200, b"full-audio"))
        self.assertEqual(len(calls), 3)

    def test_value_error_is_not_retried(self):
        with mock.patch.object(tts, "synth_once",
                               side_effect=ValueError("响应不是音频")) as once, \
                mock.patch.object(tts.time, "sleep") as sleep:
            with self.assertRaises(ValueError):
                tts.synth("k", "x")
        once.assert_called_once()
        sleep.assert_not_called()

    def test_retry_after_stops_retry(self):
        err = urllib.error.HTTPError(
            tts.ENDPOINT, 429, "slow down", {"Retry-After": "60"}, None)
        with mock.patch.object(tts, "synth_once", side_effect=err) as once, \
                mock.patch.object(tts.time, "sleep") as sleep:
            with self.assertRaises(urllib.error.HTTPError):
                tts.synth("k", "x")
        once.assert_called_once()
        sleep.assert_not_called()


class Round3HintAndMutexTests(unittest.TestCase):
    def _fail_http(self, headers):
        err = urllib.error.HTTPError(
            tts.ENDPOINT, 429, "slow down", headers, io.BytesIO(b"slow"))
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            self.assertEqual(tts.fail_http(err), 1)
        return stderr.getvalue()

    def test_retry_after_hint_says_not_retried(self):
        out = self._fail_http({"Retry-After": "60"})
        self.assertIn("未重试", out)
        self.assertNotIn("已退避重试", out)

    def test_plain_429_hint_says_retried(self):
        self.assertIn("已退避重试", self._fail_http({}))

    def test_empty_string_text_counts_as_input(self):
        stderr = io.StringIO()
        with mock.patch("sys.argv", ["tts.py", "", "--file", "script.txt"]), \
                contextlib.redirect_stderr(stderr):
            self.assertEqual(tts.main(), 2)
        self.assertIn("只能给一个", stderr.getvalue())


@unittest.skipUnless(os.name == "posix", "POSIX 权限语义")
class KeyPermissionTests(unittest.TestCase):
    def test_broad_key_file_permissions_rejected(self):
        with mock.patch.dict(os.environ, {"FISH_API_KEY": "", "FISH_AUDIO_API_KEY": ""}):
            with tempfile.TemporaryDirectory() as home:
                target = Path(home) / ".config/fish-tts-free/key"
                target.parent.mkdir(parents=True)
                target.write_text("secret\n", encoding="utf-8")
                target.chmod(0o644)
                with mock.patch.object(tts.Path, "home", return_value=Path(home)):
                    with self.assertRaisesRegex(PermissionError, "chmod 600"):
                        tts.load_key()
                    target.chmod(0o600)
                    self.assertEqual(tts.load_key(), "secret")


if __name__ == "__main__":
    unittest.main()
