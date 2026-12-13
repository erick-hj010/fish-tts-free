import importlib.util
import io
import json
import pathlib
import unittest
from unittest.mock import patch
from urllib.error import HTTPError


SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "scripts/tts.py"
SPEC = importlib.util.spec_from_file_location("fish_tts_api", SCRIPT)
tts = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tts)


class Response:
    status = 200
    headers = {"Content-Type": "audio/mpeg"}

    def __init__(self, data):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, size=-1):
        if size is None or size < 0:
            data, self.data = self.data, b""
            return data
        data, self.data = self.data[:size], self.data[size:]
        return data


class ApiTests(unittest.TestCase):
    def test_unicode_payload_and_binary_audio(self):
        with patch.object(tts.urllib.request, "urlopen", return_value=Response(b"\xff\x00audio")) as open_url:
            status, audio = tts.synth_once("secret", "🙂 <whisper>嗨</whisper>")
        self.assertEqual((status, audio), (200, b"\xff\x00audio"))
        request = open_url.call_args.args[0]
        self.assertEqual(request.get_header("Model"), "s3-pro-free")
        self.assertEqual(json.loads(request.data)["text"], "🙂 <whisper>嗨</whisper>")

    def test_json_success_body_rejected_as_non_audio(self):
        response = Response(b'{"error":"bad"}')
        response.headers = {"Content-Type": "application/json"}
        with patch.object(tts.urllib.request, "urlopen", return_value=response):
            with self.assertRaisesRegex(ValueError, "不是音频"):
                tts.synth_once("secret", "hello")

    def test_http_error_detail_is_bounded_and_decoded(self):
        error = HTTPError("mock", 422, "invalid", {}, io.BytesIO("参数🙂".encode()))
        with patch("sys.stderr", new_callable=io.StringIO) as stderr:
            self.assertEqual(tts.fail_http(error), 1)
        self.assertIn("HTTP 422", stderr.getvalue())
        self.assertIn("参数🙂", stderr.getvalue())

    def test_nonretryable_http_error_is_not_retried(self):
        error = HTTPError("mock", 401, "denied", {}, io.BytesIO(b"no"))
        with patch.object(tts, "synth_once", side_effect=error) as call, patch.object(tts.time, "sleep"):
            with self.assertRaises(HTTPError):
                tts.synth("secret", "hello")
        call.assert_called_once()


if __name__ == "__main__":
    unittest.main()
