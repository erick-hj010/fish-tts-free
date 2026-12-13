import contextlib
import importlib.util
import io
import json
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock


SOURCE = Path(__file__).resolve().parents[1] / "scripts" / "tts.py"
SPEC = importlib.util.spec_from_file_location("fish_tts_free_tts", SOURCE)
tts = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tts)


class Response:
    def __init__(self, payload=b"audio", content_type="audio/mpeg", status=200):
        self.payload = payload
        self.headers = {"Content-Type": content_type}
        self.status = status
        self.read_sizes = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self, size=-1):
        self.read_sizes.append(size)
        payload, self.payload = self.payload, b""
        return payload


def http_error(code, body=b"service detail"):
    return urllib.error.HTTPError(tts.ENDPOINT, code, "error", {}, io.BytesIO(body))


class LoadKeyTests(unittest.TestCase):
    def test_primary_env_strips_whitespace_and_bearer(self):
        with mock.patch.dict(os.environ, {"FISH_API_KEY": " Bearer secret ", "FISH_AUDIO_API_KEY": "other"}):
            self.assertEqual(tts.load_key(), "secret")

    def test_empty_primary_falls_back_to_alias(self):
        with mock.patch.dict(os.environ, {"FISH_API_KEY": " ", "FISH_AUDIO_API_KEY": "Bearer alias"}):
            self.assertEqual(tts.load_key(), "alias")

    def test_key_file_fallback_and_missing_file(self):
        with mock.patch.dict(os.environ, {"FISH_API_KEY": "", "FISH_AUDIO_API_KEY": ""}):
            with tempfile.TemporaryDirectory() as home:
                target = Path(home) / ".config/fish-tts-free/key"
                target.parent.mkdir(parents=True)
                target.write_text(" Bearer file-secret \n", encoding="utf-8")
                target.chmod(0o600)
                with mock.patch.object(tts.Path, "home", return_value=Path(home)):
                    self.assertEqual(tts.load_key(), "file-secret")
                    target.unlink()
                    self.assertEqual(tts.load_key(), "")

    def test_existing_but_unreadable_file_propagates_oserror(self):
        with mock.patch.dict(os.environ, {"FISH_API_KEY": "", "FISH_AUDIO_API_KEY": ""}):
            with mock.patch.object(tts.Path, "home", return_value=Path("/fake")):
                with mock.patch.object(tts.Path, "exists", return_value=True), \
                     mock.patch.object(tts.Path, "stat", return_value=mock.Mock(st_mode=0o100600)):
                    with mock.patch.object(tts.Path, "read_text", side_effect=PermissionError("denied")):
                        with self.assertRaises(PermissionError):
                            tts.load_key()


class SynthesisTests(unittest.TestCase):
    def test_request_headers_body_format_voice_and_chunked_read(self):
        response = Response(b"a" * 65536 + b"b")
        with mock.patch.object(tts.urllib.request, "urlopen", return_value=response) as open_url:
            status, payload = tts.synth_once("sek", "hello", "voice-1", "wav", 9)
        request = open_url.call_args.args[0]
        self.assertEqual(status, 200)
        self.assertEqual(payload, b"a" * 65536 + b"b")
        self.assertEqual(request.full_url, tts.ENDPOINT)
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.headers["Authorization"], "Bearer sek")
        self.assertEqual(request.headers["Model"], "s3-pro-free")
        self.assertEqual(request.headers["Content-type"], "application/json")
        self.assertEqual(json.loads(request.data), {"text": "hello", "format": "wav", "reference_id": "voice-1"})
        self.assertEqual(open_url.call_args.kwargs["timeout"], 9)
        self.assertEqual(response.read_sizes, [-1])  # 整读严格路径，截断抛错

    def test_optional_voice_omitted_and_content_types_checked(self):
        with mock.patch.object(tts.urllib.request, "urlopen", return_value=Response()) as open_url:
            tts.synth_once("k", "x")
        req = open_url.call_args.args[0]
        self.assertNotIn("reference_id", json.loads(req.data))
        for content_type in ("application/json", "text/plain", "text/html"):
            with self.subTest(content_type=content_type):
                with mock.patch.object(tts.urllib.request, "urlopen", return_value=Response(b"<secret>" * 60, content_type)):
                    with self.assertRaises(ValueError) as raised:
                        tts.synth_once("k", "x")
                self.assertLessEqual(len(str(raised.exception).split(": ", 1)[-1]), 400)

    def test_missing_content_type_is_rejected(self):
        with mock.patch.object(tts.urllib.request, "urlopen", return_value=Response(b"not audio", "")):
            with self.assertRaises(ValueError):
                tts.synth_once("k", "x")

    def test_empty_audio_is_rejected(self):
        with mock.patch.object(tts.urllib.request, "urlopen", return_value=Response(b"")):
            with self.assertRaises(ValueError):
                tts.synth_once("k", "x")

    def test_retry_transient_http_and_network_errors_then_succeed(self):
        for failure in (http_error(429), http_error(503), TimeoutError("offline")):
            with self.subTest(failure=type(failure).__name__):
                with mock.patch.object(tts, "synth_once", side_effect=[failure, (200, b"ok")]) as once:
                    with mock.patch.object(tts.time, "sleep") as sleep:
                        self.assertEqual(tts.synth("k", "x"), (200, b"ok"))
                self.assertEqual(once.call_count, 2)
                sleep.assert_called_once_with(2)

    def test_retry_all_three_delays_then_propagates_last_exception(self):
        final = TimeoutError("offline")
        with mock.patch.object(tts, "synth_once", side_effect=[TimeoutError(), TimeoutError(), final]):
            with mock.patch.object(tts.time, "sleep") as sleep:
                with self.assertRaises(TimeoutError) as raised:
                    tts.synth("k", "x")
        self.assertIs(raised.exception, final)
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [2, 4])

    def test_non_retryable_http_is_immediate_and_last_transient_is_not_slept(self):
        with mock.patch.object(tts, "synth_once", side_effect=http_error(401)) as once:
            with mock.patch.object(tts.time, "sleep") as sleep:
                with self.assertRaises(urllib.error.HTTPError):
                    tts.synth("k", "x")
        once.assert_called_once()
        sleep.assert_not_called()
        with mock.patch.object(tts, "synth_once", side_effect=http_error(502)):
            with mock.patch.object(tts.time, "sleep") as sleep:
                with self.assertRaises(urllib.error.HTTPError):
                    tts.synth("k", "x")
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [2, 4])


class SplitTests(unittest.TestCase):
    def test_sentence_newline_and_length_splitting(self):
        self.assertEqual(tts.split_segments("甲。乙！丙\n丁", 200), ["甲。乙！丙\n丁"])
        self.assertEqual(tts.split_segments("甲。乙！丙\n丁", 3), ["甲。", "乙！", "丙\n丁"])
        self.assertEqual(tts.split_segments("甲。乙。", 2), ["甲。", "乙。"])

    def test_whitespace_empty_and_single_long_sentence(self):
        self.assertEqual(tts.split_segments(" \n  "), [])
        with self.assertRaises(ValueError):
            tts.split_segments("  一句没有标点  ", 2)

    def test_unclosed_markup_merges_with_following_segments(self):
        with self.assertRaises(ValueError):
            tts.split_segments("<whisper>甲。乙。</whisper>丙。", 3)

    def test_mismatched_square_brackets_remain_combined(self):
        with self.assertRaises(ValueError):
            tts.split_segments("[happy甲。乙。", 3)


class HttpFailureTests(unittest.TestCase):
    def test_status_hints_and_sanitized_bounded_body(self):
        for code, expected in ((401, "key 无效"), (402, "header"), (403, "无权限"), (400, "参数问题"),
                               (413, "文本太长"), (422, "参数校验"), (429, "限流"), (500, "5xx")):
            with self.subTest(code=code):
                err = http_error(code, b"x" * 1000)
                stderr = io.StringIO()
                with contextlib.redirect_stderr(stderr):
                    self.assertEqual(tts.fail_http(err), 1)
                self.assertIn(expected, stderr.getvalue())
                self.assertLess(len(stderr.getvalue()), 800)

    def test_body_decode_replacement(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            tts.fail_http(http_error(418, b"\xff"))
        self.assertIn("�", stderr.getvalue())


class MainTests(unittest.TestCase):
    def setUp(self):
        # main() 默认写 ./out.mp3，隔离到临时目录，别污染仓库
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        old = os.getcwd()
        os.chdir(tmp)
        self.addCleanup(os.chdir, old)

    def invoke(self, argv, key="secret"):
        stdout, stderr = io.StringIO(), io.StringIO()
        with mock.patch.object(tts.sys, "argv", ["tts.py", *argv]), \
             mock.patch.object(tts, "load_key", return_value=key), \
             contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            result = tts.main()
        return result, stdout.getvalue(), stderr.getvalue()

    def test_conflicting_sources_and_missing_key(self):
        self.assertEqual(self.invoke(["hello", "--file", "a"])[0], 2)
        result, _, stderr = self.invoke(["hello"], key="")
        self.assertEqual(result, 2)
        self.assertIn("没找到 key", stderr)

    def test_probe_does_not_write_and_passes_options(self):
        with mock.patch.object(tts, "synth", return_value=(200, b"abc")) as synth, tempfile.TemporaryDirectory() as tmp:
            before = set(Path(tmp).iterdir())
            with mock.patch("pathlib.Path.cwd", return_value=Path(tmp)):
                result, stdout, _ = self.invoke(["--probe", "--voice", "https://fish.audio/m/voice", "--format", "opus"])
            self.assertEqual(result, 0)
            self.assertIn("探活通过", stdout)
            synth.assert_called_once_with("secret", "你好。", "voice", "opus", 120)
            self.assertEqual(set(Path(tmp).iterdir()), before)

    def test_file_and_text_outputs_and_empty_or_missing_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            textfile = Path(tmp) / "in.txt"
            textfile.write_text("  file text  ", encoding="utf-8")
            output = Path(tmp) / "nested/out.mp3"
            with mock.patch.object(tts, "synth", return_value=(200, b"audio")):
                self.assertEqual(self.invoke(["--file", str(textfile), "-o", str(output)])[0], 0)
                self.assertEqual(output.read_bytes(), b"audio")
                self.assertEqual(self.invoke(["  inline  ", "-o", str(output)])[0], 0)
                self.assertEqual(output.read_bytes(), b"audio")
            self.assertEqual(self.invoke(["--file", str(Path(tmp) / "absent")])[0], 2)
            self.assertEqual(self.invoke(["   "])[0], 2)
            self.assertEqual(self.invoke([])[0], 2)

    def test_batch_serial_outputs_manifest_and_wait_between_segments(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "script.txt"
            source.write_text("甲" * 150 + "。" + "乙" * 150 + "。", encoding="utf-8")
            outdir = Path(tmp) / "parts"
            with mock.patch.object(tts, "synth", side_effect=[(200, b"one"), (200, b"two")]) as synth, \
                 mock.patch.object(tts.time, "sleep") as sleep:
                result, _, _ = self.invoke(["--batch", str(source), "--outdir", str(outdir)])
            self.assertEqual(result, 0)
            self.assertEqual(synth.call_count, 2)
            sleep.assert_called_once_with(1)
            self.assertEqual((outdir / "001.mp3").read_bytes(), b"one")
            self.assertEqual((outdir / "002.mp3").read_bytes(), b"two")
            self.assertEqual((outdir / "manifest.txt").read_text(), "file '001.mp3'\nfile '002.mp3'\n")

    def test_batch_missing_empty_and_single_segment(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "script.txt"
            outdir = Path(tmp) / "parts"
            self.assertEqual(self.invoke(["--batch", str(source), "--outdir", str(outdir)])[0], 2)
            source.write_text("  \n", encoding="utf-8")
            self.assertEqual(self.invoke(["--batch", str(source), "--outdir", str(outdir)])[0], 2)
            source.write_text("一句。", encoding="utf-8")
            with mock.patch.object(tts, "synth", return_value=(200, b"x")), mock.patch.object(tts.time, "sleep") as sleep:
                self.assertEqual(self.invoke(["--batch", str(source), "--outdir", str(outdir)])[0], 0)
            sleep.assert_not_called()

    def test_voice_url_normalization_and_non_url_preserved(self):
        with mock.patch.object(tts, "synth", return_value=(200, b"x")) as synth:
            self.invoke(["text", "--voice", "https://fish.audio/m/id/"])
            self.assertEqual(synth.call_args.args[2], "id")
            self.invoke(["text", "--voice", "custom-id"])
            self.assertEqual(synth.call_args.args[2], "custom-id")

    def test_exception_paths_do_not_print_key(self):
        with mock.patch.object(tts, "synth", side_effect=RuntimeError("internal failure")):
            result, _, stderr = self.invoke(["text"])
        self.assertEqual(result, 1)
        self.assertIn("internal failure", stderr)
        self.assertNotIn("secret", stderr)
        with mock.patch.object(tts, "synth", side_effect=http_error(401, b"denied")):
            result, _, stderr = self.invoke(["text"])
        self.assertEqual(result, 1)
        self.assertIn("HTTP 401", stderr)
        self.assertNotIn("secret", stderr)


if __name__ == "__main__":
    unittest.main()
