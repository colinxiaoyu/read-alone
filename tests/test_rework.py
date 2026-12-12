import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

import review_phonemes
import rework_lesson
from batch_recipe import VOICE_ID

CHECKSUM = 'Calibration clip checksum differs: public/audio/book1/lesson-1/02-me-teacher-normal.wav'


def snapshot(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob('*')) if p.is_file()}


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data) if not isinstance(data, str) else data)


class FakeTools:
    voice_python, review_python = 'voice-python', 'review-python'
    tts_model, asr_model, phoneme_model = 'tts', 'asr', 'phonemes'

    def __init__(self, words, phonemes_fail, republish_differs=False, audio='new audio'):
        self.words, self.phonemes_fail, self.republish_differs, self.steps = words, phonemes_fail, republish_differs, []
        self.audio = audio

    def run(self, python, args, log):
        args = [str(a) for a in args]
        script = Path(args[0]).name
        self.steps.append(script)
        output = Path(args[args.index('--output') + 1]) if '--output' in args else None
        if script == 'generate_cloned_audio.py' and '--output-public' in args:
            public = Path(args[args.index('--output-public') + 1])
            write(public / 'audio/book1/lesson-5/generation.json', {'clips': [{'file': 'a.wav'}], 'full_audio': {'file': 'full.wav'}})
            write(public / 'audio/book1/lesson-5/a.wav', self.audio)
            write(public / 'audio/book1/lesson-5/full.wav', self.audio + ' full')
            write(public / 'data/book1/lesson-5.json', {'lesson': 5, 'new': True})
        elif script == 'validate_lesson_audio.py' and self.republish_differs and args[args.index('--public-dir') + 1].endswith('republished'):
            return 1, 0.0
        elif script == 'review_cloned_audio.py':
            write(output, {'clips': [{'word': w, 'file': f'{w}-{k}.wav', 'matches': True} for w in self.words for k in 'xyz']})
        elif script == 'review_phonemes.py':
            clip = {'judgment': {'margin_nats': 2.0, 'best_confusable': 'x'}, 'phoneme_pass_by': 'ctc',
                    'non_speech': {'passes': True}, 'passes': True, 'integrity': {'path': 'ctc'}}
            if self.phonemes_fail:
                write(output, {'clips': [{'word': self.words[0], 'kind': 'slow', **clip}]})
                return 1, 0.0
            write(output, {'clips': [{'word': w, 'kind': k, **clip} for w in self.words for k in ['slow', 'normal']]})
        return 0, 0.0


class ReworkTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / 'repo'
        self.work = Path(self.tmp.name) / 'work'
        self.work.mkdir()
        voice = self.root / f'voices/{VOICE_ID}'
        write(voice / 'recipes/book1-5.json', {'english_text': {'a': 'A.', 'b': 'B.'}, 'english_seeds': {'a': 1, 'b': 2}})
        archive = voice / 'lessons/book1-5'
        write(archive / 'trims.json', {'a': [0, 1.0], 'b': [0, 1.2]})
        write(archive / 'raw/raw-generation.json', {'model': 'm', 'requests': []})
        write(archive / 'raw/01-a-en-raw.wav', 'raw audio')
        write(archive / 'raw/phonemes-final.json', {'clips': 'archived'})
        write(archive / 'review-summary.json', {'final_checks_pass': False, 'final_phoneme_failures': ['a slow']})
        write(archive / 'reproduction-check.json', {'book': 1, 'lesson': 5, 'result': 'old'})
        write(self.root / 'public/audio/book1/lesson-5/generation.json', {'clips': [], 'full_audio': {}})
        write(self.root / 'public/audio/book1/lesson-5/a.wav', 'published audio')
        write(self.root / 'public/data/book1/lesson-5.json', {'lesson': 5})
        self.choices = {'a': {'reason': 'noise after the word', 'trim': [0.1, 0.9]}}
        patcher = mock.patch.object(rework_lesson, 'LOCK_DIR', Path(self.tmp.name) / 'locks')
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_failed_final_review_publishes_nothing(self):
        before = snapshot(self.root)
        tools = FakeTools(['a', 'b'], phonemes_fail=True)
        with self.assertRaises(SystemExit) as stop:
            rework_lesson.rework(1, 5, self.choices, tools, self.work, self.root)
        self.assertIn('final phoneme review failed', str(stop.exception))
        self.assertEqual(snapshot(self.root), before)

    def test_failed_compare_after_publishing_restores_the_repository(self):
        before = snapshot(self.root)
        with self.assertRaises(SystemExit) as stop:
            rework_lesson.rework(1, 5, self.choices, FakeTools(['a', 'b'], phonemes_fail=False, republish_differs=True), self.work, self.root)
        self.assertIn('the lesson was restored', str(stop.exception))
        self.assertEqual(snapshot(self.root), before)

    def test_unreadable_reproduction_record_stops_before_any_work(self):
        archive = self.root / f'voices/{VOICE_ID}/lessons/book1-5'
        write(archive / 'reproduction-check.json', '{broken')
        before = snapshot(self.root)
        tools = FakeTools(['a', 'b'], phonemes_fail=False)
        with self.assertRaises(json.JSONDecodeError):
            rework_lesson.rework(1, 5, self.choices, tools, self.work, self.root)
        self.assertEqual(tools.steps, [])
        self.assertEqual(snapshot(self.root), before)

    def test_passing_checks_publish_and_mark_the_summary(self):
        rework_lesson.rework(1, 5, self.choices, FakeTools(['a', 'b'], phonemes_fail=False), self.work, self.root)
        archive = self.root / f'voices/{VOICE_ID}/lessons/book1-5'
        self.assertEqual(json.loads((archive / 'trims.json').read_text())['a'], [0.1, 0.9])
        summary = json.loads((archive / 'review-summary.json').read_text())
        self.assertTrue(summary['final_checks_pass'])
        self.assertEqual(summary['reworks'][-1]['words']['a']['before']['trim'], [0, 1.0])
        self.assertEqual((self.root / 'public/audio/book1/lesson-5/a.wav').read_text(), 'new audio')
        self.assertEqual(len(json.loads((archive / 'raw/phonemes-final.json').read_text())['clips']), 4)
        self.assertEqual(list(self.work.iterdir()), [])

    def test_summary_records_the_recipe_the_checks_ran_on(self):
        rework_lesson.rework(1, 5, self.choices, FakeTools(['a', 'b'], phonemes_fail=False), self.work, self.root)
        voice = self.root / f'voices/{VOICE_ID}'
        summary = json.loads((voice / 'lessons/book1-5/review-summary.json').read_text())
        recipe = voice / 'recipes/book1-5.json'
        self.assertEqual(summary['final_checks_recipe_sha256'], hashlib.sha256(recipe.read_bytes()).hexdigest())
        from lesson_inputs import final_checks_current
        self.assertTrue(final_checks_current(summary, recipe))
        recipe.write_text(recipe.read_text() + ' ')
        self.assertFalse(final_checks_current(summary, recipe))
        self.assertFalse(final_checks_current({'final_checks_pass': True}, recipe))

    def prepare_recheck(self):
        voice = self.root / f'voices/{VOICE_ID}'
        write(voice / 'lessons/book1-5/reproduction-check.json',
              {'book': 1, 'lesson': 5, 'clips': 1, 'full_audio': {'file': 'full.wav'}, 'result': 'matched'})
        write(self.root / 'public/audio/book1/lesson-5/full.wav', 'published audio full')
        return {**json.loads((voice / 'recipes/book1-5.json').read_text()), 'phoneme_targets': {'a': 'revised'}}

    def test_recheck_publishes_the_revised_recipe_and_keeps_the_audio(self):
        voice = self.root / f'voices/{VOICE_ID}'
        revised = self.prepare_recheck()
        tools = FakeTools(['a', 'b'], phonemes_fail=False, audio='published audio')
        rework_lesson.rework(1, 5, {}, tools, self.work, self.root, revised_recipe=revised, reason='new confusables')
        self.assertEqual(json.loads((voice / 'recipes/book1-5.json').read_text())['phoneme_targets'], {'a': 'revised'})
        self.assertEqual((self.root / 'public/audio/book1/lesson-5/a.wav').read_text(), 'published audio')
        summary = json.loads((voice / 'lessons/book1-5/review-summary.json').read_text())
        self.assertEqual(summary['rechecks'][-1]['recipe_changes'], ['phoneme_targets'])
        self.assertTrue(summary['final_checks_pass'])
        self.assertEqual(tools.steps.count('validate_lesson_audio.py'), 4)

    def test_recheck_fails_when_a_published_wav_differs_from_the_export(self):
        revised = self.prepare_recheck()
        write(self.root / 'public/audio/book1/lesson-5/a.wav', 'edited after publishing')
        before = snapshot(self.root)
        with self.assertRaises(SystemExit) as stop:
            rework_lesson.rework(1, 5, {}, FakeTools(['a', 'b'], phonemes_fail=False, audio='published audio'), self.work, self.root,
                                 revised_recipe=revised, reason='new confusables')
        self.assertIn('differ', str(stop.exception))
        self.assertEqual(snapshot(self.root), before)

    def test_recheck_needs_a_complete_reproduction_record_before_any_work(self):
        revised = self.prepare_recheck()
        record = self.root / f'voices/{VOICE_ID}/lessons/book1-5/reproduction-check.json'
        for content in [None, {'book': 1, 'lesson': 5, 'result': 'old'}]:
            if content is None:
                record.unlink()
            else:
                write(record, content)
            before = snapshot(self.root)
            tools = FakeTools(['a', 'b'], phonemes_fail=False, audio='published audio')
            with self.assertRaises(SystemExit):
                rework_lesson.rework(1, 5, {}, tools, self.work, self.root, revised_recipe=revised, reason='new confusables')
            self.assertEqual(tools.steps, [])
            self.assertEqual(list(self.work.iterdir()), [])
            self.assertEqual(snapshot(self.root), before)

    def test_recheck_refuses_synthesis_changes_and_a_missing_reason(self):
        voice = self.root / f'voices/{VOICE_ID}'
        recipe = json.loads((voice / 'recipes/book1-5.json').read_text())
        before = snapshot(self.root)
        for revised, reason in [({**recipe, 'english_seeds': {'a': 9, 'b': 2}}, 'r'), ({**recipe, 'vowel_rules': {}}, None)]:
            with self.assertRaises(SystemExit):
                rework_lesson.rework(1, 5, {}, FakeTools(['a', 'b'], phonemes_fail=False), self.work, self.root,
                                     revised_recipe=revised, reason=reason)
        self.assertEqual(snapshot(self.root), before)

    def test_choices_need_a_reason_and_a_complete_new_take(self):
        path = Path(self.tmp.name) / 'choices.json'
        for bad in [{'a': {'trim': [0, 1]}}, {'a': {'reason': 'r', 'trim': [1, 0]}},
                    {'a': {'reason': 'r', 'trim': [0, 1], 'seed': 3}}, {'a': {'reason': 'r'}},
                    {'a': {'reason': 'r', 'zh_trim': [0.5, 0.2]}},
                    {'a': {'reason': 'r', 'zh_trim': [0, 1], 'text': 'A.', 'seed': 3, 'candidate': __file__}}]:
            path.write_text(json.dumps(bad))
            with self.assertRaises(SystemExit):
                rework_lesson.load_choices(path)
        path.write_text(json.dumps({'a': {'reason': 'breath before the meaning', 'zh_trim': [0.2, 1.9]}}))
        self.assertEqual(rework_lesson.load_choices(path)['a']['zh_trim'], [0.2, 1.9])

    def test_chinese_trim_goes_into_the_recipe(self):
        choices = {'a': {'reason': 'breath before the meaning', 'zh_trim': [0.2, 1.9]}}
        rework_lesson.rework(1, 5, choices, FakeTools(['a', 'b'], phonemes_fail=False), self.work, self.root)
        voice = self.root / f'voices/{VOICE_ID}'
        self.assertEqual(json.loads((voice / 'recipes/book1-5.json').read_text())['chinese_trims'], {'a': [0.2, 1.9]})
        self.assertEqual(json.loads((voice / 'lessons/book1-5/trims.json').read_text())['a'], [0, 1.0])
        summary = json.loads((voice / 'lessons/book1-5/review-summary.json').read_text())
        self.assertEqual(summary['reworks'][-1]['words']['a']['after']['zh_trim'], [0.2, 1.9])


class PartialReportTest(unittest.TestCase):
    def test_phoneme_review_that_stops_midway_writes_no_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            public = Path(tmp)
            words = [{'word': w, 'audio': {k: f'{w}-{k}.wav' for k in ['slow', 'normal']}} for w in ['a', 'b']]
            for w in words:
                for name in w['audio'].values():
                    (public / name).write_bytes(b'audio')
            manifest = {'clips': [{'file': f'{w}-{k}.wav', 'raw_sha256': w, 'speed': 1.0} for w in 'ab' for k in ['slow', 'normal']]}
            judged = {'judgment': {'best_expected': 'a', 'best_confusable': 'b', 'margin_nats': 2.0}, 'passes': True,
                      'integrity': {'path': 'ctc'}}
            judge = mock.Mock(side_effect=[judged, SystemExit(CHECKSUM)])
            output = public / 'phonemes-final.json'
            argv = ['review_phonemes.py', '--model-dir', tmp, '--book', '1', '--lesson', '5', '--public-dir', tmp, '--output', str(output)]
            with mock.patch.object(sys, 'argv', argv), \
                    mock.patch.object(review_phonemes, 'PhonemeModel'), \
                    mock.patch.object(review_phonemes, 'load_lesson', return_value={'voices': {'english': 'v'}, 'words': words}), \
                    mock.patch.object(review_phonemes, 'load_manifest', return_value=manifest), \
                    mock.patch.object(review_phonemes, 'load_recipe', return_value={'phoneme_targets': {}}), \
                    mock.patch.object(review_phonemes, 'review_rules', return_value=2), \
                    mock.patch.object(review_phonemes, 'VowelJudge', return_value=judge), \
                    mock.patch.object(review_phonemes, 'word_targets', return_value=(['a'], ['b'])), \
                    mock.patch.object(review_phonemes, 'non_speech_check', return_value={'passes': True}), \
                    mock.patch.object(review_phonemes, 'take_stop', return_value={'stop_reason': 'eos', 'token_count': 9}), \
                    mock.patch('soundfile.read', return_value=([0.0], 16000)):
                with self.assertRaises(SystemExit) as stop:
                    review_phonemes.main()
            self.assertEqual(str(stop.exception), CHECKSUM)
            self.assertFalse(output.exists())


if __name__ == '__main__':
    unittest.main()
