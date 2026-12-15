"""56 条审核 fish 相关项回归：重定向剥离授权头、批量竞态报错、
probe 互斥、fail_http 限读、重试关连接、分段标签判定、voice 提取。"""
import contextlib
import importlib.util
import io
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

SOURCE = Path(__file__).resolve().parents[1] / "scripts" / "tts.py"
SPEC = importlib.util.spec_from_file_location("fish_tts_round6", SOURCE)
tts = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tts)


def redirect(old_url, new_url):
    handler = tts._StripAuthRedirectHandler()
    req = urllib.request.Request(
        old_url, data=b"{}", method="POST",
        headers={"Authorization": "Bearer fake-key",
                 "Content-Type": "application/json"})
    return handler.redirect_request(
        req, io.BytesIO(b""), 302, "Found", {"Location": new_url}, new_url)


class RedirectTests(unittest.TestCase):
    def test_cross_host_redirect_strips_authorization(self):
        new = redirect("https://api.fish.audio/v1/tts",
                       "https://other.example/collect")
        self.assertIsNone(new.get_header("Authorization"))

    def test_same_host_redirect_keeps_authorization(self):
        new = redirect("https://api.fish.audio/v1/tts",
                       "https://api.fish.audio/v2/tts")
        self.assertEqual(new.get_header("Authorization"), "Bearer fake-key")

    def test_https_downgrade_strips_authorization(self):
        new = redirect("https://api.fish.audio/v1/tts",
                       "http://api.fish.audio/v1/tts")
        self.assertIsNone(new.get_header("Authorization"))

    def test_synth_once_uses_stripping_opener(self):
        err = urllib.error.HTTPError(tts.ENDPOINT, 500, "err", {},
                                     io.BytesIO(b""))
        with mock.patch.object(tts._OPENER, "open", side_effect=err) as open_:
            with self.assertRaises(urllib.error.HTTPError):
                tts.synth_once("fake-key", "你好。")
        open_.assert_called_once()
        sent = open_.call_args.args[0]
        self.assertEqual(sent.get_header("Authorization"), "Bearer fake-key")


class ProbeMutexTests(unittest.TestCase):
    def test_probe_rejects_text_file_and_batch_sources(self):
        for argv in (["--probe", "文本"], ["--probe", "--file", "a.txt"],
                     ["--probe", "--batch", "a.txt"]):
            with self.subTest(argv=argv), \
                    mock.patch("sys.argv", ["tts.py", *argv]), \
                    mock.patch.object(tts, "synth") as synth, \
                    contextlib.redirect_stderr(io.StringIO()) as stderr:
                self.assertEqual(tts.main(), 2)
            synth.assert_not_called()
            self.assertIn("不能与", stderr.getvalue())


class BatchRaceTests(unittest.TestCase):
    def test_batch_file_appearing_mid_run_errors_without_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "script.txt"
            script.write_text("你好。世界。", encoding="utf-8")
            outdir = Path(tmp) / "parts"

            def synth_racing(*_args):
                outdir.mkdir(exist_ok=True)
                (outdir / "001.mp3").write_bytes(b"other-batch")
                return 200, b"audio"

            with mock.patch("sys.argv", ["tts.py", "--batch", str(script),
                                         "--outdir", str(outdir)]), \
                    mock.patch.object(tts, "load_key", return_value="k"), \
                    mock.patch.object(tts, "synth",
                                      side_effect=synth_racing), \
                    mock.patch.object(tts.time, "sleep"), \
                    contextlib.redirect_stderr(io.StringIO()) as stderr, \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(tts.main(), 2)
            self.assertIn("拒绝混批", stderr.getvalue())
            self.assertEqual((outdir / "001.mp3").read_bytes(), b"other-batch")
            self.assertFalse((outdir / "manifest.txt").exists())


class FailHttpTests(unittest.TestCase):
    def test_fail_http_reads_only_bounded_error_body(self):
        sizes = []

        class Body(io.BytesIO):
            def read(self, size=-1):
                sizes.append(size)
                return super().read(size)

        err = urllib.error.HTTPError(tts.ENDPOINT, 500, "err", {},
                                     Body(b"x" * 100000))
        with contextlib.redirect_stderr(io.StringIO()) as stderr:
            self.assertEqual(tts.fail_http(err), 1)
        self.assertEqual(sizes, [2001])
        self.assertLessEqual(len(stderr.getvalue().splitlines()[0]), 520)

    def test_fail_http_survives_unreadable_body(self):
        class Body(io.BytesIO):
            def read(self, size=-1):
                raise OSError("connection reset")

        err = urllib.error.HTTPError(tts.ENDPOINT, 502, "err", {}, Body(b""))
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(tts.fail_http(err), 1)


class RetryCloseTests(unittest.TestCase):
    def test_retry_closes_intermediate_http_error(self):
        err = urllib.error.HTTPError(tts.ENDPOINT, 503, "busy", {},
                                     io.BytesIO(b"busy"))
        err.close = mock.Mock()
        with mock.patch.object(tts, "synth_once",
                               side_effect=[err, (200, b"audio")]), \
                mock.patch.object(tts.time, "sleep"):
            self.assertEqual(tts.synth("k", "x"), (200, b"audio"))
        err.close.assert_called_once_with()


class SplitMarkupTests(unittest.TestCase):
    def test_split_segments_does_not_treat_comparison_as_markup(self):
        self.assertEqual(tts.split_segments("a < b。c。", limit=6),
                         ["a < b。", "c。"])

    def test_split_segments_rejects_mismatched_tag_names(self):
        with self.assertRaisesRegex(ValueError, "不匹配|未闭合"):
            tts.split_segments("<em>甲。</strong>乙。")

    def test_split_segments_accepts_self_closing_tag(self):
        self.assertEqual(tts.split_segments("甲。<br/>乙。", limit=10),
                         ["甲。<br/>乙。"])


class VoiceExtractTests(unittest.TestCase):
    def test_extract_voice_id_strips_query_and_fragment(self):
        self.assertEqual(
            tts.extract_voice_id("https://fish.audio/m/abc?x=1"), "abc")
        self.assertEqual(
            tts.extract_voice_id("https://fish.audio/m/abc#frag"), "abc")
        self.assertEqual(
            tts.extract_voice_id("https://fish.audio/m/abc/"), "abc")
        self.assertEqual(tts.extract_voice_id("plain-id"), "plain-id")

    def test_extract_voice_id_rejects_empty_id(self):
        with self.assertRaises(ValueError):
            tts.extract_voice_id("https://fish.audio/m/")


if __name__ == "__main__":
    unittest.main()
