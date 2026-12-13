import importlib.util
from pathlib import Path
from unittest.mock import patch
import urllib.error
import unittest

SRC = Path(__file__).resolve().parents[1] / "scripts/tts.py"
spec = importlib.util.spec_from_file_location("tts", SRC)
tts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tts)


class FishEdgeTests(unittest.TestCase):
 def test_split_segments_preserves_markup_and_rejects_oversize(self):
    parts = tts.split_segments("[happy]Hello. <em>long phrase. continued</em> Bye!", limit=60)
    self.assertEqual("".join(parts).replace(" ", ""), "[happy]Hello.<em>longphrase.continued</em>Bye!")
    self.assertTrue(any("<em>" in p and "</em>" in p for p in parts))
    with self.assertRaises(ValueError):
        tts.split_segments("[happy]Hello. <em>long phrase. continued</em> Bye!", limit=10)


 def test_synth_retries_transient_errors_then_returns_audio(self):
    with patch.object(tts, "synth_once", side_effect=[TimeoutError("late"), (200, b"audio")]), patch.object(tts.time, "sleep") as pause:
        self.assertEqual(tts.synth("k", "text"), (200, b"audio"))
    pause.assert_called_once_with(2)


 def test_synth_does_not_retry_nontransient_http_error(self):
    err = urllib.error.HTTPError("u", 400, "bad", {}, None)
    with patch.object(tts, "synth_once", side_effect=err) as call, patch.object(tts.time, "sleep") as pause:
        with self.assertRaises(urllib.error.HTTPError):
            tts.synth("k", "text")
    call.assert_called_once()
    pause.assert_not_called()
