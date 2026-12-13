import importlib.util
import pathlib
import unittest


SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "scripts/tts.py"
SPEC = importlib.util.spec_from_file_location("fish_tts", SCRIPT)
tts = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tts)


class SplitTests(unittest.TestCase):
    def test_empty_and_whitespace(self):
        self.assertEqual(tts.split_segments(""), [])
        self.assertEqual(tts.split_segments(" \n\t "), [])

    def test_normal_long_text_respects_limit(self):
        segments = tts.split_segments("甲。" * 500, limit=200)
        self.assertTrue(segments)
        self.assertTrue(all(len(part) <= 200 for part in segments))
        self.assertEqual("".join(segments), "甲。" * 500)

    def test_single_sentence_longer_than_limit_is_rejected(self):
        with self.assertRaises(ValueError):
            tts.split_segments("字" * 201, limit=200)

    def test_emoji_and_special_characters_survive(self):
        text = "你好🙂🚀，\"引号\"\\路径\n下一行！"
        self.assertEqual("".join(tts.split_segments(text)), text.replace(" ", ""))

    def test_unclosed_tag_oversized_tail_is_rejected(self):
        with self.assertRaises(ValueError):
            tts.split_segments("<whisper>" + "字。" * 120, limit=30)


if __name__ == "__main__":
    unittest.main()
