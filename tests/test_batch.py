import importlib.util
import io
import pathlib
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "scripts/tts.py"
SPEC = importlib.util.spec_from_file_location("fish_tts_batch", SCRIPT)
tts = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tts)


class BatchTests(unittest.TestCase):
    def test_empty_batch_file_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            source = pathlib.Path(directory) / "source.txt"
            source.write_text(" \n", encoding="utf-8")
            with patch.object(tts, "load_key", return_value="mock-key"), patch(
                "sys.argv", ["tts.py", "--batch", str(source)]
            ), patch("sys.stderr", new_callable=io.StringIO):
                self.assertEqual(tts.main(), 2)

    def test_batch_refuses_existing_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            source = root / "source.txt"
            outdir = root / "out"
            outdir.mkdir()
            source.write_text("甲" * 150 + "。" + "乙" * 150 + "。", encoding="utf-8")
            manifest = outdir / "manifest.txt"
            manifest.write_text("file 'old.mp3'\n", encoding="utf-8")
            with patch.object(tts, "load_key", return_value="mock-key"), patch.object(
                tts, "synth", side_effect=[(200, b"first"), RuntimeError("mock network failure")]
            ), patch.object(tts.time, "sleep"), patch(
                "sys.argv", ["tts.py", "--batch", str(source), "--outdir", str(outdir)]
            ), patch("sys.stderr", new_callable=io.StringIO):
                self.assertEqual(tts.main(), 2)
            self.assertEqual(manifest.read_text(encoding="utf-8"), "file 'old.mp3'\n")
            self.assertFalse((outdir / "001.mp3").exists())

    def test_single_output_write_is_atomic(self):
        with tempfile.TemporaryDirectory() as directory:
            out = pathlib.Path(directory) / "out.mp3"
            out.write_bytes(b"old-audio")
            with patch.object(tts, "load_key", return_value="mock-key"), patch.object(
                tts, "synth", return_value=(200, b"new-audio")
            ), patch.object(tts.os, "replace", side_effect=OSError("disk full")), patch(
                "sys.argv", ["tts.py", "你好", "-o", str(out)]
            ), patch("sys.stderr", new_callable=io.StringIO):
                self.assertEqual(tts.main(), 1)
            self.assertEqual(out.read_bytes(), b"old-audio")
            self.assertEqual([p.name for p in pathlib.Path(directory).iterdir()], ["out.mp3"])

    def test_invalid_utf8_input_returns_input_error(self):
        with tempfile.TemporaryDirectory() as directory:
            source = pathlib.Path(directory) / "bad.txt"
            source.write_bytes(b"\xff")
            with patch.object(tts, "load_key", return_value="mock-key"), patch(
                "sys.argv", ["tts.py", "--batch", str(source)]
            ), patch("sys.stderr", new_callable=io.StringIO) as stderr:
                self.assertEqual(tts.main(), 2)
            self.assertIn("utf-8", stderr.getvalue().lower())


if __name__ == "__main__":
    unittest.main()
