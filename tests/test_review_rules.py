import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import numpy as np
import soundfile as sf

from asr_rules import (WhisperScorer, chinese_number, english_number, homophone_check, normalize_spelling, pinyin_matches, spelling_matches,
                       split_compound, spoken_form, word_spans)
from lesson_inputs import load_lesson, review_rules
from phoneme_ctc import PhonemeModel, align, judge, word_targets
from vowel_acoustics import VowelJudge, measure_glide, measure_vowel, reference_means, vowel_rule_check

LESSONS = ROOT / 'voices/uploaded-teacher-20261207/lessons'
RECIPES = ROOT / 'voices/uploaded-teacher-20261207/recipes'
WORDS = json.loads((ROOT / 'words/nce_words.json').read_text())


def recipe(lesson):
    return json.loads((RECIPES / f'book1-{lesson}.json').read_text())


def archived_take(lesson, name, word):
    samples, rate = sf.read(LESSONS / f'book1-{lesson}/raw/{name}', dtype='float32')
    start, end = json.loads((LESSONS / f'book1-{lesson}/trims.json').read_text())[word]
    return samples[round(start * rate):round(end * rate)], rate


def phoneme_model():
    return PhonemeModel(os.environ['PHONEME_MODEL'])


class PinyinTest(unittest.TestCase):
    def test_heteronym_reading_matches(self):
        self.assertTrue(pinyin_matches('名词，伞。', '名詞 散')[0])

    def test_different_final_fails(self):
        self.assertFalse(pinyin_matches('代词，我，宾格。', '带词 我 冰格')[0])

    def test_be_and_digits(self):
        self.assertTrue(pinyin_matches('动词，be动词。', '动词 必动词')[0])
        self.assertEqual(chinese_number('15'), '十五')
        self.assertTrue(pinyin_matches('数词，五。', '数词 5')[0])

    def test_latin_text_is_rejected(self):
        matches, _, reason = pinyin_matches('名词，伞。', '名词 umbrella')
        self.assertFalse(matches)
        self.assertIn('umbrella', reason)










class ReviewRulesSwitchTest(unittest.TestCase):
    def test_missing_field_and_explicit_versions(self):
        base = {'book': 2, 'lesson': 70}
        self.assertEqual(review_rules(base), 1)
        self.assertEqual(review_rules({**base, 'review_rules': 1}), 1)
        self.assertEqual(review_rules({**base, 'review_rules': 2}), 2)

    def test_invalid_values_raise(self):
        for value in [None, 2.0, True, '2', 3, 0]:
            with self.subTest(value=value), self.assertRaises(SystemExit):
                review_rules({'book': 1, 'lesson': 1, 'review_rules': value})


class TargetValidationTest(unittest.TestCase):
    def test_rejects_malformed_sequences(self):
        for bad in [[], [''], ['   '], ['h <pad>'], ['<unk>'], [1], 'h iː']:
            with self.subTest(bad=bad), self.assertRaises(SystemExit):
                word_targets({'phoneme_targets': {'w': {'expected': bad, 'confusable': ['h ɛɹ']}}}, 'w', True)
            with self.subTest(bad=bad, side='confusable'), self.assertRaises(SystemExit):
                word_targets({'phoneme_targets': {'w': {'expected': ['h ɪɹ'], 'confusable': bad}}}, 'w', True)

    def test_equivalents_expand_confusables_and_overlap_is_checked(self):
        expected, confusable = word_targets(recipe(3), 'here', True)
        self.assertIn('x i5', confusable)
        self.assertIn('h i5', confusable)
        self.assertIn('x ɪ ɚ', expected)
        self.assertNotIn('x i5 ɚ', confusable)
        clash = {'phoneme_targets': {'w': {'expected': ['k ɑː'], 'confusable': ['k ɑ5'], 'mandarin_equivalents': {'ɑː': 'ɑ5'}}}}
        with self.assertRaises(SystemExit):
            word_targets(clash, 'w', True)


class HereDroppedRhoticTest(unittest.TestCase):
    def test_take_without_r_colouring_fails(self):
        model = phoneme_model()
        expected, confusable = word_targets(recipe(3), 'here', True)
        logp = np.full((40, len(model.vocab)), -20.0)
        logp[:, model.blank] = -.01
        for frames, phone in [(range(8, 11), 'x'), (range(14, 22), 'i5')]:
            for t in frames:
                logp[t, :] = -20.0
                logp[t, model.vocab[phone]] = -.01
        self.assertFalse(judge(model, logp, expected, confusable)['passes'])


class WhisperProbabilityTest(unittest.TestCase):
    def scorer(self, probs, tokens=(1, 2)):
        class Result:
            text_token_probs = probs

        class Model:
            def align(self, *args, **kwargs):
                return [Result()]

        class Whisper:
            model = Model()

        class Tokenizer:
            sot_sequence = [0]

            def encode(self, text):
                return list(tokens)

        scorer = WhisperScorer.__new__(WhisperScorer)
        scorer.whisper, scorer.tokenizer = Whisper(), Tokenizer()
        return scorer

    def test_valid_probabilities_sum_logs(self):
        self.assertAlmostEqual(self.scorer([.5, .25]).score((None, 10), 'x'), np.log(.5) + np.log(.25))

    def test_zero_nan_or_short_output_raises(self):
        for probs in [[.5, 0.0], [.5, float('nan')], [.5], [.5, float('inf')]]:
            with self.subTest(probs=probs), self.assertRaises(RuntimeError):
                self.scorer(probs).score((None, 10), 'x')


class HeteronymTest(unittest.TestCase):
    def test_recognized_characters_use_every_reading(self):
        self.assertTrue(pinyin_matches('淫行', '银行')[0])
        self.assertTrue(pinyin_matches('成长', '城长')[0])
        self.assertTrue(pinyin_matches('名词，伞。', '名词 散')[0])
        self.assertTrue(pinyin_matches('重复', '虫复')[0])
        self.assertTrue(pinyin_matches('虫子', '重子')[0])

    def test_empty_sides(self):
        with self.assertRaises(SystemExit):
            pinyin_matches('。', '名词')
        self.assertFalse(pinyin_matches('名词', '')[0])


class SpellingTest(unittest.TestCase):
    def test_only_case_space_and_final_punctuation_change(self):
        self.assertEqual(normalize_spelling(' Excuse. '), 'excuse')
        self.assertEqual(normalize_spelling('Very   much!'), 'very much')
        self.assertEqual(normalize_spelling("You're..."), "you're")
        self.assertEqual(normalize_spelling('Ki-voo.'), 'ki-voo')
        self.assertEqual(normalize_spelling('5'), '5')
        self.assertNotEqual(normalize_spelling('car 5'), normalize_spelling('car'))

    def test_a_hyphen_or_space_of_the_word_may_be_heard_either_way_or_dropped(self):
        for heard in ['Hard working', 'Hardworking.', 'hard-working', 'Hard  working!']:
            self.assertTrue(spelling_matches(heard, 'hard-working'), heard)
        self.assertTrue(spelling_matches('Thank-you.', 'thank you'))
        self.assertFalse(spelling_matches('Hard work', 'hard-working'))
        self.assertFalse(spelling_matches('hardworkin', 'hard-working'))

    def test_word_spans_join_whisper_words_and_drop_only_sentence_punctuation(self):
        words = [{'word': w} for w in [' Say,', ' hardworking,', ' and', ' hard', ' working.', ' hard', ' work', ' ing']]
        self.assertEqual(word_spans(words, 'hard-working'), [(1, 1), (3, 4)])
        self.assertEqual(word_spans([{'word': ' foot'}, {'word': ' ball'}], 'football'), [])
        self.assertEqual(word_spans([{'word': ' the'}, {'word': ' U.S.'}], 'the U.S.'), [(0, 1)])
        self.assertEqual(word_spans([{'word': ' the'}, {'word': ' us'}], 'the U.S.'), [])
        self.assertEqual(word_spans([{'word': ' oclock'}], "o'clock"), [])
        self.assertEqual(word_spans([{'word': ' five'}, {'word': " o'clock."}], "o'clock"), [(1, 1)])

    def test_a_separator_the_word_lacks_is_left_to_r2(self):
        for heard in ['Foot ball', 'foot-ball']:
            self.assertFalse(spelling_matches(heard, 'football'), heard)
            self.assertTrue(split_compound(heard, 'football'), heard)
        self.assertTrue(split_compound('Hard wor king', 'hard-working'))
        self.assertFalse(split_compound('Football', 'football'))
        self.assertFalse(split_compound('Foot bal', 'football'))


class HomophoneFieldTest(unittest.TestCase):
    class Scorer:
        def score(self, encoded, text):
            return -2.0

        def best_spelling(self, encoded, word):
            return word, -1.5

    def check(self, ctc):
        return homophone_check({'homophones': ["you're"]}, 'your', "You're...", self.Scorer(), None, ctc, WORDS)

    def test_records_which_rule_passed(self):
        self.assertEqual(self.check({'judgment': {'passes': True}, 'passes': True})['phoneme_pass_by'], 'ctc')
        vowel = self.check({'judgment': {'passes': False}, 'passes': True,
                            'vowel_rule': {'rule': 'R3_vowel_rhotic_offglide', 'passes': True}})
        self.assertEqual(vowel['phoneme_pass_by'], 'vowel_rule:rhotic_offglide')
        self.assertTrue(vowel['passes'])
        failed = self.check({'judgment': {'passes': False}, 'passes': False})
        self.assertIsNone(failed['phoneme_pass_by'])
        self.assertFalse(failed['passes'])

    def test_gate_a_never_passes_through_a_homophone(self):
        gate = self.check({'judgment': {'passes': False}, 'passes': True, 'vowel_rule': {'rule': 'gate_a:u_vowels'}})
        self.assertEqual(gate['phoneme_pass_by'], 'gate_a:u_vowels')
        self.assertFalse(gate['passes'])


class ExactHomophoneTest(unittest.TestCase):
    TOO = {'homophones': ['two', '2'], 'exact': True,
           'ipa': {'too': {'ipa': 'tu:', 'source': 'words/nce_words.json book 1 lesson 5'},
                   'two': {'ipa': 'tuː', 'source': 'Oxford Learner’s Dictionaries /tuː/'}}}

    class NoWhisper:
        def score(self, encoded, text):
            raise AssertionError('exact homophones must not consult Whisper')

        best_spelling = score

    def test_too_passes_without_whisper(self):
        for heard in ['Two.', '2', 'two']:
            with self.subTest(heard=heard):
                result = homophone_check(self.TOO, 'too', heard, self.NoWhisper(), None,
                                         {'judgment': {'passes': True}, 'passes': True}, WORDS)
                self.assertTrue(result['passes'])
                self.assertEqual(result['homophone_kind'], 'exact')
                self.assertEqual(result['phoneme_pass_by'], 'ctc')

    def test_exact_needs_ctc_itself(self):
        result = homophone_check(self.TOO, 'too', 'two', self.NoWhisper(), None,
                                 {'judgment': {'passes': False}, 'passes': True, 'vowel_rule': {'rule': 'R3_vowel_x'}}, WORDS)
        self.assertFalse(result['passes'])
        self.assertIsNone(result['phoneme_pass_by'])

    def test_your_cannot_be_exact(self):
        rule = {'homophones': ["you're"], 'exact': True,
                'ipa': {'your': {'ipa': 'jɔ:', 'source': 'words/nce_words.json'}, "you're": {'ipa': 'jʊə', 'source': 'dictionary'}}}
        with self.assertRaises(SystemExit):
            homophone_check(rule, 'your', "You're", self.NoWhisper(), None, {'judgment': {'passes': True}, 'passes': True}, WORDS)

    def test_reading_must_come_from_the_word_list(self):
        rule = json.loads(json.dumps(self.TOO))
        rule['ipa']['too']['ipa'] = 'tʊ'
        rule['ipa']['two']['ipa'] = 'tʊ'
        with self.assertRaises(SystemExit):
            homophone_check(rule, 'too', 'two', self.NoWhisper(), None, {'judgment': {'passes': True}, 'passes': True}, WORDS)

    def test_missing_ipa_raises(self):
        rule = {'homophones': ['two'], 'exact': True, 'ipa': {'too': {'ipa': 'tu:', 'source': 'x'}}}
        with self.assertRaises(SystemExit):
            homophone_check(rule, 'too', 'two', self.NoWhisper(), None, {'judgment': {'passes': True}, 'passes': True}, WORDS)

    def test_digits_become_words(self):
        self.assertEqual(spoken_form('2.'), 'two')
        self.assertEqual(spoken_form('Car 15!'), 'car fifteen')
        self.assertEqual(english_number(42), 'forty-two')
        self.assertEqual(english_number(105), 'one hundred five')


class LessonWordsTest(unittest.TestCase):
    def setUp(self):
        self.public = Path(tempfile.mkdtemp(prefix='read-alone-test-'))
        (self.public / 'data/book1').mkdir(parents=True)
        self.lesson = {'book': 1, 'lesson': 1, 'words': [w for w in json.loads((ROOT / 'words/nce_words.json').read_text()) if w['book'] == 1 and w['lesson_seq'] == 1]}

    def tearDown(self):
        shutil.rmtree(self.public)

    def write(self, data):
        (self.public / 'data/book1/lesson-1.json').write_text(json.dumps(data, ensure_ascii=False))

    def test_duplicate_or_missing_words_raise(self):
        self.write(self.lesson)
        self.assertEqual(load_lesson(self.public, 1, 1)['lesson'], 1)
        self.write({**self.lesson, 'words': self.lesson['words'] + self.lesson['words'][:1]})
        with self.assertRaises(SystemExit):
            load_lesson(self.public, 1, 1)
        self.write({**self.lesson, 'words': self.lesson['words'][1:]})
        with self.assertRaises(SystemExit):
            load_lesson(self.public, 1, 1)






if __name__ == '__main__':
    unittest.main()
