import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import numpy as np
import soundfile as sf

from clip_processing import read_stop, stop_record, stop_required, write_stop
from clip_quality import energy_boundary, non_speech_check, speech_span
from phoneme_ctc import PhonemeModel


PROCESSING = json.loads((ROOT / 'voices/uploaded-teacher-20261207/profile.json').read_text())['processing']




class ChineseNonSpeechTest(unittest.TestCase):
    rate = 24000
    words = [{'word': '名词', 'start': .3, 'end': .8}]

    def part(self, seconds, dbfs, seed):
        noise = np.random.default_rng(seed).standard_normal(round(seconds * self.rate))
        return (noise / np.sqrt(np.mean(noise ** 2)) * 10 ** (dbfs / 20)).astype(np.float32)

    def check(self, *parts, words=None):
        samples = np.concatenate([np.zeros(round(.2 * self.rate), np.float32), *parts, np.zeros(round(.2 * self.rate), np.float32)])
        return non_speech_check(None, None, samples, self.rate, words=self.words if words is None else words)

    def test_quiet_tail_joined_to_the_last_word_is_speech(self):
        self.assertTrue(self.check(self.part(.7, -18, 1), self.part(.15, -40, 2), self.part(.08, -18, 3))['passes'])

    def test_hiss_after_a_silent_gap_fails(self):
        result = self.check(self.part(.7, -18, 1), np.zeros(round(.3 * self.rate), np.float32), self.part(.3, -44, 2))
        self.assertFalse(result['passes'])
        self.assertEqual(len(result['segments_above_floor']), 1)

    def test_chinese_trim_must_be_cut_in_silence(self):
        raw = np.concatenate([np.zeros(round(.2 * self.rate), np.float32), self.part(.7, -18, 1),
                              np.zeros(round(.2 * self.rate), np.float32)])

        def transcribe(samples, rate):
            return [{'word': '名词', 'start': .15, 'end': .6}]

        self.assertTrue(energy_boundary(None, raw, self.rate, [.05, 1.05], None, PROCESSING, transcribe)['passes'])
        cut = energy_boundary(None, raw, self.rate, [.05, .7], None, PROCESSING, transcribe)
        self.assertFalse(cut['end_ok'])

    def test_whisper_times_must_place_the_words_inside_the_clip(self):
        speech = self.part(.7, -18, 1)
        for words in [[{'word': '名', 'start': 0.0, 'end': 0.0}],
                      [{'word': '名', 'start': .3, 'end': .5}, {'word': '词', 'start': .6, 'end': 1.5}],
                      [{'word': '名', 'start': .3, 'end': float('nan')}],
                      [{'word': '名', 'start': .6, 'end': .8}, {'word': '词', 'start': .3, 'end': .5}],
                      [{'word': '名', 'start': 0.0, 'end': .15}]]:
            with self.subTest(words=words), self.assertRaises(SystemExit):
                self.check(speech, words=words)

    def test_whisper_words_are_required(self):
        with self.assertRaises(SystemExit):
            self.check(self.part(.7, -18, 1), words=[])






class StopRecordTest(unittest.TestCase):
    class Result:
        def __init__(self, count):
            self.token_count = count

    def test_eos_and_max_tokens(self):
        self.assertEqual(stop_record([self.Result(40)], 192)['stop_reason'], 'eos')
        self.assertEqual(stop_record([self.Result(191)], 192)['stop_reason'], 'eos')
        self.assertEqual(stop_record([self.Result(192)], 192), {'stop_reason': 'max_tokens', 'token_count': 192, 'max_tokens': 192})
        with self.assertRaises(RuntimeError):
            stop_record([self.Result(10), self.Result(10)], 192)

    def test_missing_or_malformed_record_stops(self):
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / 'a.wav'
            with self.assertRaises(SystemExit):
                read_stop(wav)
            for bad in [{'stop_reason': 'done', 'token_count': 3, 'max_tokens': 192},
                        {'stop_reason': 'eos', 'token_count': 3},
                        {'stop_reason': 'eos', 'token_count': 0, 'max_tokens': 192},
                        {'stop_reason': 'eos', 'token_count': 193, 'max_tokens': 192},
                        {'stop_reason': 'eos', 'token_count': 192, 'max_tokens': 192},
                        {'stop_reason': 'max_tokens', 'token_count': 100, 'max_tokens': 192},
                        {'stop_reason': 'eos', 'token_count': 3.0, 'max_tokens': 192},
                        {'stop_reason': 'eos', 'token_count': 3, 'max_tokens': 192, 'extra': 1}]:
                write_stop(wav, bad)
                with self.assertRaises(SystemExit, msg=bad):
                    read_stop(wav)
            write_stop(wav, {'stop_reason': 'eos', 'token_count': 191, 'max_tokens': 192})
            self.assertEqual(read_stop(wav)['token_count'], 191)

    def test_stop_records_are_required_outside_book_2(self):
        self.assertTrue(stop_required({'book': 1, 'review_rules': 2}))
        self.assertTrue(stop_required({'book': 0, 'review_rules': 2}))
        self.assertFalse(stop_required({'book': 2, 'review_rules': 2}))
        self.assertFalse(stop_required({'book': 1}))

    def test_take_that_hit_max_tokens_fails_judging(self):
        from candidate_judge import Judge
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / 'a.wav'
            wav.write_bytes(b'')
            write_stop(wav, {'stop_reason': 'max_tokens', 'token_count': 192, 'max_tokens': 192})
            judge = Judge.__new__(Judge)
            judge.recipe = lambda book, lesson, path: ({'book': 1, 'lesson': 1, 'review_rules': 2}, None)
            result = judge({'id': 'a', 'file': str(wav), 'book': 1, 'lesson': 1, 'recipe': 'r'}, Path(tmp))
        self.assertFalse(result['passes'])
        self.assertEqual(result['take_stop']['stop_reason'], 'max_tokens')


if __name__ == '__main__':
    unittest.main()
