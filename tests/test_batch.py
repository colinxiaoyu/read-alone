import hashlib
import json
import os
from pathlib import Path
import multiprocessing
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import batch_lesson_audio as batch
import batch_recipe
from clip_processing import write_stop

LESSONS = ROOT / 'voices/uploaded-teacher-20261207/lessons'


def entry(word):
    return next(e for e in batch_recipe.book_entries(1) if e['word'] == word)


class PhoneticConversionTest(unittest.TestCase):
    def targets(self, word):
        return batch_recipe.phoneme_targets(entry(word), batch_recipe.book_entries(1))

    def test_long_vowels_and_variants(self):
        suit = self.targets('suit')
        self.assertEqual(suit['expected'], ['s uː t', 's j uː t'])
        self.assertIn('s ʊ t', suit['confusable'])
        self.assertIn('s uː d', suit['confusable'])

    def test_two_syllable_ia_without_r(self):
        korean = self.targets('Korean')
        self.assertEqual(korean['expected'][0], 'k ə ɹ iː ə n')

    def test_rhotic_endings(self):
        teacher = self.targets('teacher')
        self.assertEqual(teacher['expected'], ['t iː tʃ ə', 't iː tʃ ɚ'])
        here = self.targets('here')
        self.assertEqual(here['expected'], ['h ɪɹ', 'h iə', 'h ɪ ɚ'])
        self.assertIn('h iː', here['confusable'])

    def test_confusables_never_repeat_expected(self):
        for e in batch_recipe.book_entries(1)[:200]:
            try:
                targets = batch_recipe.phoneme_targets(e, batch_recipe.book_entries(1))
            except batch_recipe.Unconvertible:
                continue
            with self.subTest(word=e['word']):
                self.assertFalse(set(targets['expected']) & set(targets['confusable']))
                self.assertTrue(targets['confusable'])

    def test_unconvertible_words_are_reported(self):
        for word in ['Peugeot', 'Stockholm']:
            with self.subTest(word=word), self.assertRaises(batch_recipe.Unconvertible):
                self.targets(word)

    def test_partial_variant_is_skipped_and_noted(self):
        bedroom = self.targets('bedroom')
        self.assertEqual(bedroom['expected'], ['b ɛ d ɹ ʊ m'])
        self.assertIn('-ru:m', bedroom['source'])

    def test_stress_mark_selects_vowel_swap(self):
        japanese = self.targets('Japanese')
        self.assertIn('dʒ æ p ə n ɪ z', japanese['confusable'])


    def test_phrase_words_get_their_own_final_rules(self):
        options, _, _ = batch_recipe._options("'ɔil rig", 'oil rig')
        self.assertEqual(options, [['ɔɪ'], ['l'], ['ɹ'], ['ɪ'], ['ɡ']])
        with self.assertRaises(batch_recipe.Unconvertible):
            batch_recipe._options('ðə juː ˈes', 'the U.S.')
        with self.assertRaises(batch_recipe.Unconvertible):
            batch_recipe._options('ðə juː ˈes', 'the U.S.', [('the', 'ðə'), ('U.S.', 'juː')])

    def test_source_parts_split_a_word_of_several_syllables(self):
        sources = [('the', 'ðə'), ('U.S.', 'juː ˈes')]
        options, stressed, word_stress = batch_recipe._options('ðə juː ˈes', 'the U.S.', sources)
        self.assertEqual([o[0] for o in options], ['ð', 'ə', 'j', 'uː', 'ɛ', 's'])
        self.assertEqual((stressed, word_stress), (4, {1, 4}))
        us = batch_recipe.phoneme_targets({'word': 'the U.S.', 'phonetic': '[ ðə juː ˈes ]'}, [], 'override', sources)
        self.assertIn('ð ə j uː ɛ s', us['expected'])
        self.assertEqual(us['expected_stress']['ð ə j uː ɛ s'], [1, 4])

    def test_tighter_unit_takes_the_shared_symbol(self):
        self.assertEqual(batch_recipe._tokens("'steriəu")[0], ['s', 't', 'ɛ', 'ɹ', 'ɪ', 'oʊ'])
        self.assertEqual(batch_recipe._tokens("'ləuə")[0], ['l', 'oʊ', 'ə'])
        self.assertEqual(batch_recipe._tokens("'faiə")[0], ['f', 'aɪ', 'ə'])
        self.assertEqual(batch_recipe._tokens("'piəriəd")[0], ['p', 'iə', 'ɹ', 'iə', 'd'])
        self.assertEqual(batch_recipe._tokens("'bi:ə")[0], ['b', 'iː', 'ə'])

    def test_no_truncation(self):
        long = batch_recipe.phoneme_targets({'word': 'examination', 'phonetic': "[ igˌzæmi'neiʃən ]"}, [])
        self.assertGreater(len(long['confusable']), 30)
        self.assertNotIn('not used', long['source'])


class SystematicConfusableTest(unittest.TestCase):
    def targets(self, word, phonetic):
        return batch_recipe.phoneme_targets({'word': word, 'phonetic': phonetic}, [])

    def test_yod_dropping_only_after_alveolars(self):
        new = self.targets('new', '[ nju: ]')
        self.assertEqual(new['expected'], ['n j uː', 'n uː'])
        self.assertEqual(new['expected_basis']['n uː'], batch_recipe.YOD_BASIS)
        for wrong in ['n iː', 'i uː', 'n i uː', 'j uː', 'n ʊ']:
            self.assertIn(wrong, new['confusable'])
        student = self.targets('student', "[ 'stju:dənt ]")
        self.assertIn('s t uː d ə n t', student['expected'])
        for word, phonetic in [('excuse', "[ ik'skju:z ]"), ('few', '[ fju: ]'), ('music', "[ 'mju:zik ]"),
                               ('beautiful', "[ 'bju:tifəl ]")]:
            with self.subTest(word=word):
                targets = self.targets(word, phonetic)
                self.assertTrue(all(' j ' in f' {s} ' for s in targets['expected']), targets['expected'])
                self.assertTrue(any(' j ' not in f' {s} ' for s in targets['confusable']))

    def test_every_vowel_neighbour_and_consonant_deletion(self):
        good = self.targets('good', '[ gud ]')['confusable']
        for wrong in ['ɡ uː d', 'ɡ oʊ d', 'ɡ ʌ d', 'ʊ d', 'ɡ ʊ', 'ɡ ʊ t', 'k ʊ d']:
            self.assertIn(wrong, good)
        korean = self.targets('Korean', "[ kə'riən ]")
        for wrong in ['k oʊ ɹ iː ə n', 'k ɔ ɹ iː ə n', 'k ɔː ɹ iː ə n', 'ə ɹ iː ə n', 'k ə ɹ iː ə']:
            self.assertIn(wrong, korean['confusable'])
        self.assertNotIn('k ʌ ɹ iː ə n', korean['confusable'])

    def test_weak_initial_vowel_gets_strong_forms(self):
        about = self.targets('about', "[ ə'baut ]")['confusable']
        self.assertNotIn('ʌ b aʊ t', about)
        self.assertIn('eɪ b aʊ t', about)
        self.assertIn('æ b aʊ t', about)

    def test_check_targets(self):
        good = self.targets('good', '[ gud ]')
        good.pop('source')
        batch_recipe.check_targets('good', good)
        extra = 'ɡ ʊ d d'
        for bad in [{**good, 'expected_basis': {}},
                    {**good, 'expected_stress': {}},
                    {**good, 'expected': good['expected'] + [extra], 'expected_basis': {**good['expected_basis'], extra: 'my ear'},
                     'expected_stress': {**good['expected_stress'], extra: [1]}},
                    {**good, 'confusable': good['confusable'][1:]},
                    {**good, 'expected': ['ɡ ʊ d', 'ɡ d'], 'expected_basis': {'ɡ ʊ d': 'word list', 'ɡ d': batch_recipe.YOD_BASIS},
                     'expected_stress': {'ɡ ʊ d': [1], 'ɡ d': [0]}}]:
            with self.assertRaises(SystemExit):
                batch_recipe.check_targets('good', bad)
        sourced = {**good, 'expected': ['ɡ ʊ d', 'ɡ uː d'], 'expected_stress': {'ɡ ʊ d': [1], 'ɡ uː d': [1]},
                   'expected_basis': {'ɡ ʊ d': 'word list', 'ɡ uː d': "Oxford Learner's Dictionaries NAmE /ɡuːd/ (test)"}}
        sourced['confusable'] = batch_recipe.systematic_confusables(sourced['expected'], sourced['expected_stress'], False)
        batch_recipe.check_targets('good', sourced)
        for other in ["Merriam-Webster \\ˈgu̇d\\", 'Cambridge US /ɡʊd/']:
            with self.assertRaises(SystemExit):
                batch_recipe.check_targets('good', {**sourced, 'expected_basis': {**sourced['expected_basis'], 'ɡ uː d': other}})

    def test_unstressed_weak_vowels_are_one_class(self):
        excuse = self.targets('excuse', "[ ik'skju:z ]")
        self.assertNotIn('ɛ k s k j uː z', excuse['confusable'])
        self.assertIn('iː k s k j uː z', excuse['confusable'])
        self.assertIn('ɪ k s k j ʊ z', excuse['confusable'])
        ticket = self.targets('ticket', "[ 'tikit ]")
        self.assertNotIn('t ɪ k ɛ t', ticket['confusable'])
        self.assertIn('t ɛ k ɪ t', ticket['confusable'])
        self.assertIn('t iː k ɪ t', ticket['confusable'])
        pencil = self.targets('pencil', "[ 'pensl ]")
        self.assertNotIn('p ɛ n s ɪ l', pencil['confusable'])
        self.assertIn('p ɪ n s əl', pencil['confusable'])
        stressed = {'s ʌ n': [1]}
        self.assertIn('s ʊ n', batch_recipe.systematic_confusables(['s ʌ n'], stressed, False))
        self.assertIn('s ə n', batch_recipe.systematic_confusables(['s ʌ n'], stressed, False))
        self.assertTrue(batch_recipe.neutralized('ʌ m b ɹ ɛ l ə', 'ə m b ɹ ɛ l ə', [4], False))
        self.assertFalse(batch_recipe.neutralized('ɡ ʊ d', 'ɡ ə d', [1], False))
        self.assertTrue(batch_recipe.neutralized('b ʊ k ə', 'b ʊ k ʊ', [1], False))

    def test_i_and_ii_merge_only_before_r(self):
        here = self.targets('here', '[ hiə ]')
        self.assertNotIn('h iː ɚ', here['confusable'])
        self.assertIn('h iː', here['confusable'])
        self.assertIn('h eɪ ɚ', here['confusable'])
        self.assertTrue(batch_recipe.neutralized('h iː ɹ', 'h ɪ ɹ', [1], False))
        self.assertFalse(batch_recipe.neutralized('h iː t', 'h ɪ t', [1], False))
        self.assertNotIn('h i ɚ', here['confusable'])
        self.assertTrue(batch_recipe.neutralized('h i ɚ', 'h ɪ ɚ', [1], False))
        self.assertFalse(batch_recipe.neutralized('h i t', 'h ɪ t', [1], False))
        self.assertTrue(batch_recipe.neutralized('h iː ə', 'h ɪ ə', [1], True))
        self.assertFalse(batch_recipe.neutralized('h iː ə', 'h ɪ ə', [1], False))
        self.assertFalse(batch_recipe.neutralized('θ ɪ ə t ɚ', 'θ iː ə t ɚ', [1], True))
        sit = self.targets('sit', '[ sit ]')
        self.assertIn('s iː t', sit['confusable'])

    def test_stress_follows_the_stress_mark(self):
        self.assertEqual(self.targets('excuse', "[ ik'skju:z ]")['expected_stress']['ɪ k s k j uː z'], [5])
        self.assertEqual(self.targets('student', "[ 'stju:dənt ]")['expected_stress'], {'s t j uː d ə n t': [3], 's t uː d ə n t': [2]})
        self.assertEqual(self.targets('thank you', '[ θæŋk juː ]')['expected_stress']['θ æ ŋ k j uː'], [1, 5])

    def listed(self, word):
        return batch_recipe.phoneme_targets(entry(word), batch_recipe.book_entries(1))

    def test_length_forms_of_generated_confusables(self):
        new = self.listed('new')
        self.assertIn('n iː', new['confusable'])
        self.assertIn('n i', new['confusable'])
        self.assertIn('n j i', new['confusable'])
        self.assertNotIn('n u', new['confusable'])
        self.assertNotIn('n ʉ', new['confusable'])
        self.assertEqual(new['expected'], ['n j uː', 'n uː'])

    def test_combinations_of_two_directions_are_confusables(self):
        thank = self.targets('thank you', '[ θæŋk juː ]')
        self.assertIn('θ ɛ ŋ k uː', thank['confusable'])
        self.assertIn('θ ɛ ŋ k u', thank['confusable'])

    def test_refresh_appends_what_a_target_lacks(self):
        targets = self.listed('new')
        old = {**targets, 'confusable': [c for c in targets['confusable'] if c not in ('n i', 'n iː')] + ['n ɔɪ']}
        fresh, missing = batch_recipe.refresh_confusables('new', old)
        self.assertEqual(sorted(missing), ['n i', 'n iː'])
        self.assertEqual(fresh['confusable'][:len(old['confusable'])], old['confusable'])
        batch_recipe.check_targets('new', fresh)

    def test_book1_recipes_pass_the_target_check(self):
        from lesson_inputs import load_recipe
        for lesson in range(1, 6):
            with self.subTest(lesson=lesson):
                load_recipe(1, lesson, 'uploaded-teacher-20261207')


class DraftTest(unittest.TestCase):
    def test_contexts(self):
        self.assertEqual([c['text'] for c in batch_recipe.contexts('suit', False)],
                         ['Suit.', 'Suit!', 'Suit, suit.', 'The word. suit.'])
        self.assertEqual([c['text'] for c in batch_recipe.contexts('Mr.', False)],
                         ['Mr.', 'Mr.', 'Mr., Mr.', 'The word. Mr.'])
        self.assertEqual(batch_recipe.contexts('thank you', True)[3]['text'], 'The phrase. thank you.')

    def test_generated_chinese_text_is_flagged(self):
        recipe = batch_recipe.draft(1, 5, 'Nice to meet you.')
        self.assertEqual(recipe['chinese_text']['French'], '形容词，名词，法国人。')
        self.assertIn('French', recipe['batch']['generated_chinese_text'])
        self.assertNotIn('good', recipe['chinese_text'])
        self.assertEqual(recipe['review_rules'], 2)

    def test_unknown_part_of_speech_is_manual(self):
        with self.assertRaises(batch_recipe.Unconvertible):
            batch_recipe.chinese_text({**entry('suit'), 'pos': 'xyz.'})

    OVERRIDE = {'book': 1, 'lesson': 1, 'word': 'thank you', 'ipa': 'θæŋk juː', 'note': 'n',
                'sources': [{'part': 'thank', 'ipa': 'θæŋk', 'source': 'Oxford'}, {'part': 'you', 'ipa': 'juː', 'source': 'Oxford'}]}

    def test_ipa_override_wins_over_word_list(self):
        recipe = batch_recipe.draft(1, 1, 'Excuse me!', {(1, 1, 'thank you'): self.OVERRIDE})
        self.assertEqual(recipe['phoneme_targets']['thank you']['expected'][0], 'θ æ ŋ k j uː')
        self.assertEqual(recipe['batch']['ipa_override_sources']['thank you']['sources'], self.OVERRIDE['sources'])
        self.assertNotIn('thank you', recipe['batch']['manual'])
        self.assertIn('thank you', batch_recipe.draft(1, 1, 'Excuse me!', {(1, 2, 'thank you'): self.OVERRIDE})['batch']['manual'])

    def test_ipa_override_file_is_strict(self):
        missing = {k: v for k, v in self.OVERRIDE.items() if k != 'sources'}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'overrides.json'
            for bad in [{'items': [missing], '_unresolved': []}, {'items': [self.OVERRIDE] * 2, '_unresolved': []},
                        {'items': [self.OVERRIDE], '_unresolved': ['x']}, {'items': [{**self.OVERRIDE, 'ipa': '[ a ]'}]}]:
                path.write_text(json.dumps(bad))
                with self.assertRaises(SystemExit):
                    batch_recipe.ipa_overrides(1, path)
            path.write_text(json.dumps({'items': [self.OVERRIDE], '_unresolved': []}))
            self.assertEqual(list(batch_recipe.ipa_overrides(1, path)), [(1, 1, 'thank you')])

    def test_book1_overrides_convert_by_their_source_parts(self):
        for (book, lesson, word), item in batch_recipe.ipa_overrides(1).items():
            with self.subTest(word=word):
                targets = batch_recipe.phoneme_targets({'word': word, 'phonetic': f'[ {item["ipa"]} ]'}, [], 'IPA override words/book1_ipa_overrides.json',
                                                       batch_recipe.override_parts(item))
                batch_recipe.check_targets(word, targets)


class DriverTest(unittest.TestCase):
    def test_lesson_ranges(self):
        self.assertEqual(batch.parse_lessons('4-6,9'), [4, 5, 6, 9])
        with self.assertRaises(SystemExit):
            batch.parse_lessons('6-4')

    def test_seeds_are_distinct_and_bounded(self):
        seeds = {batch.candidate_seed(1, 143, n, r, c, k, lang)
                 for n in [1, 99] for r in [0, 99] for c in range(4) for k in range(3) for lang in ['en', 'zh']}
        self.assertEqual(len(seeds), 2 * 2 * 4 * 3 + 2 * 2 * 3)
        self.assertLess(max(seeds), 2 ** 31)
        with self.assertRaises(SystemExit):
            batch.candidate_seed(1, 4, 100, 1, 0, 0, 'en')
        with self.assertRaises(SystemExit):
            batch.candidate_seed(1, 4, 1, 100, 0, 0, 'en')

    def test_judge_keys_differ_between_lessons(self):
        jobs = [{'book': 1, 'lesson': n, 'id': 'en-02-r1-c0-s0'} for n in (4, 5)]
        self.assertNotEqual(batch.job_key(jobs[0]), batch.job_key(jobs[1]))

    def test_lessons_js_insert_in_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'lessons.js'
            shutil.copyfile(ROOT / 'src/lessons.js', path)
            lock = Path(tmp) / 'lessons.lock'
            batch.lessons_js_add(1, 5, 'Nice to meet you.', path, lock)
            batch.lessons_js_add(1, 141, "Sally's first train ride", path, lock)
            batch.lessons_js_add(1, 140, 'Who called out to the man?', path, lock)
            text = path.read_text()
            self.assertLess(text.index('lesson: 5,'), text.index('lesson: 140,'))
            self.assertLess(text.index('lesson: 140,'), text.index('lesson: 141,'))
            self.assertIn("title: 'Sally\\'s first train ride' }", text)
            with self.assertRaises(SystemExit):
                batch.lessons_js_add(1, 5, 'again', path, lock)

    def test_lessons_js_parallel_processes_keep_every_lesson(self):
        with tempfile.TemporaryDirectory() as tmp:
            path, lock = Path(tmp) / 'lessons.js', Path(tmp) / 'lessons.lock'
            shutil.copyfile(ROOT / 'src/lessons.js', path)
            mode = path.stat().st_mode
            context = multiprocessing.get_context('spawn')
            with context.Pool(8) as pool:
                pool.starmap(_add_lesson, [(str(path), str(lock), n) for n in range(150, 174)])
            text = path.read_text()
            for n in range(150, 174):
                self.assertEqual(text.count(f'lesson: {n},'), 1)
            self.assertEqual(path.stat().st_mode, mode)
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ['lessons.js', 'lessons.lock'])

    def test_lesson_lock_admits_one_process(self):
        with tempfile.TemporaryDirectory() as tmp:
            lock = Path(tmp) / 'lock'
            context = multiprocessing.get_context('spawn')
            ready, release = context.Event(), context.Event()
            holder = context.Process(target=_hold_lock, args=(str(lock), ready, release))
            holder.start()
            self.assertTrue(ready.wait(30))
            with context.Pool(1) as pool:
                self.assertEqual(pool.apply(_try_lock, (str(lock),)), 'refused')
            release.set()
            holder.join(30)
            self.assertFalse(lock.exists())
            with context.Pool(1) as pool:
                self.assertEqual(pool.apply(_try_lock, (str(lock),)), 'held')

    def test_work_root_must_be_a_temp_subdirectory(self):
        with tempfile.TemporaryDirectory() as tmp:
            temp_root = Path(tmp)
            self.assertEqual(batch.check_work_root(temp_root / 'a', temp_root), (temp_root / 'a').resolve())
            for bad in [temp_root, temp_root / '..', ROOT / 'tmp', Path('/')]:
                with self.subTest(bad=bad), self.assertRaises(SystemExit):
                    batch.check_work_root(bad, temp_root)
            (temp_root / 'link').symlink_to(ROOT)
            with self.assertRaises(SystemExit):
                batch.check_work_root(temp_root / 'link', temp_root)

    def test_reuse_index_carries_rules_and_trims(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            voice = root / 'voice'
            rule = {'kind': 'rhotic_ending'}
            for lesson, word, passed in [(1, 'here', True), (2, 'excuse', False)]:
                raw = voice / f'lessons/book1-{lesson}/raw'
                raw.mkdir(parents=True)
                (raw / 'en.wav').write_bytes(word.encode())
                (raw / 'zh.wav').write_bytes(word.encode() + b'zh')
                (raw / 'raw-generation.json').write_text(json.dumps({'requests': [
                    {'word': word, 'language': 'en', 'file': 'en.wav', 'text': f'{word}.', 'seed': lesson},
                    {'word': word, 'language': 'zh', 'file': 'zh.wav', 'text': f'名词，{word}。', 'seed': lesson + 10}]}))
                (voice / f'lessons/book1-{lesson}/trims.json').write_text(json.dumps({word: [0.1, 0.9]}))
                (voice / 'recipes').mkdir(exist_ok=True)
                recipe_path = voice / f'recipes/book1-{lesson}.json'
                recipe_path.write_text(json.dumps({
                    'raw_archive': str(raw.relative_to(root)),
                    'trim_file': f'voice/lessons/book1-{lesson}/trims.json',
                    'phoneme_targets': {word: {'expected': ['x']}}, 'vowel_rules': {word: rule}}))
                (voice / f'lessons/book1-{lesson}/review-summary.json').write_text(
                    json.dumps({'lesson': lesson, 'final_checks_pass': passed,
                                'final_checks_recipe_sha256': hashlib.sha256(recipe_path.read_bytes()).hexdigest()}))
                (root / 'public/data/book1').mkdir(parents=True, exist_ok=True)
                (root / f'public/data/book1/lesson-{lesson}.json').write_text(
                    json.dumps({'words': [{'word': word, 'phonetic': f'[ {word} ]'}]}))
            with mock.patch.object(batch, 'ROOT', root), mock.patch.object(batch, 'VOICE', voice):
                english, chinese = batch.reuse_index(1)
        here = english[('here', '[ here ]')]
        self.assertEqual((here['lesson'], here['seed'], here['trim'], here['vowel_rules']), (1, 1, [0.1, 0.9], rule))
        self.assertFalse(any(word == 'excuse' for word, _ in english))
        self.assertIn('名词，here。', chinese)
        self.assertNotIn('名词，excuse。', chinese)


def _add_lesson(path, lock, lesson):
    batch.lessons_js_add(1, lesson, f'Title {lesson}', Path(path), Path(lock))


def _hold_lock(path, ready, release):
    batch.exclusive_lock(Path(path), 'holder')
    ready.set()
    release.wait(30)


def _try_lock(path):
    try:
        batch.exclusive_lock(Path(path), 'second')
    except SystemExit:
        return 'refused'
    return 'held'


class LessonWorkStateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = object.__new__(batch.LessonWork)
        self.work.book, self.work.lesson = 1, 999
        self.work.cands = Path(self.tmp.name) / 'candidates'
        self.work.cands.mkdir()
        self.work.words = [{'word': 'suit', 'pos': 'n.'}]
        self.work.state = {'candidates': {}}
        self.work.state_path = Path(self.tmp.name) / 'state.json'
        self.recipe = {'chinese_text': {'suit': '名词，套装。'}}
        self.work.recipe = lambda: self.recipe

    def tearDown(self):
        self.tmp.cleanup()

    def add(self, cid, lang, margin, text='Suit.', audio=True, **extra):
        path = self.work.cands / f'{cid}.wav'
        if audio:
            path.write_bytes(b'x')
        self.work.state['candidates'][cid] = {'id': cid, 'word': 'suit', 'language': lang, 'text': text, 'file': str(path),
                                              'order': len(self.work.state['candidates']),
                                              'result': {'passes': True, 'margin_nats': margin}, **extra}

    def test_deleted_and_stale_candidates_are_never_chosen(self):
        self.add('en-a', 'en', 5, deleted=True)
        self.add('en-b', 'en', 2)
        self.assertEqual(self.work.chosen('suit', 'en')['id'], 'en-b')
        self.add('zh-old', 'zh', 0, text='名词，西装。')
        self.assertIsNone(self.work.chosen('suit', 'zh'))
        self.add('zh-new', 'zh', 0, text='名词，套装。')
        self.assertEqual(self.work.chosen('suit', 'zh')['id'], 'zh-new')

    def test_missing_audio_stops_the_run(self):
        self.add('en-a', 'en', 5, audio=False)
        with self.assertRaises(SystemExit):
            self.work.chosen('suit', 'en')
        self.add('en-b', 'en', 1, audio=False)
        (self.work.cands / 'en-b.invalid').write_text('0 samples')
        self.work.state['candidates'].pop('en-a')
        self.assertTrue(self.work.live(self.work.state['candidates']['en-b']))

    def test_candidate_outside_the_lesson_folder_is_refused(self):
        self.add('en-a', 'en', 5)
        self.work.state['candidates']['en-a']['file'] = str(Path(self.tmp.name) / 'elsewhere.wav')
        (Path(self.tmp.name) / 'elsewhere.wav').write_bytes(b'x')
        with self.assertRaises(SystemExit):
            self.work.chosen('suit', 'en')

    def test_prune_clears_results_of_deleted_takes(self):
        self.add('en-a', 'en', 5)
        self.add('en-b', 'en', 2)
        self.work.prune()
        b = self.work.state['candidates']['en-b']
        self.assertTrue(b['deleted'])
        self.assertNotIn('result', b)
        self.assertFalse((self.work.cands / 'en-b.wav').exists())
        self.assertEqual(self.work.chosen('suit', 'en')['id'], 'en-a')
        self.assertTrue(json.loads(self.work.state_path.read_text())['candidates']['en-b']['deleted'])


class RoundStateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.recipe = {'phoneme_targets': {'suit': {'expected': ['s uː t'], 'confusable': ['s ʊ t']}},
                       'candidate_contexts': {'suit': [{'text': 'Suit.', 'take': 'whole'}]},
                       'chinese_text': {'suit': '名词，套装。'}}

    def work(self):
        work = object.__new__(batch.LessonWork)
        work.book, work.lesson = 1, 999
        work.dir = self.root / 'book1-999'
        work.cands = work.dir / 'candidates'
        work.cands.mkdir(parents=True, exist_ok=True)
        work.recipe_path = self.root / 'recipe.json'
        work.state_path = work.dir / 'state.json'
        work.state = json.loads(work.state_path.read_text()) if work.state_path.exists() else {'candidates': {}, 'rounds': 0}
        work.words = [{'word': 'suit', 'pos': 'n.', 'is_phrase': False, 'phonetic': '[ sjuːt ]'}]
        work.recipe = lambda: self.recipe
        return work

    def tools(self, judge_exit):
        class FakeTools:
            voice_python, review_python, tts_model, asr_model, phoneme_model, ffmpeg = 'v', 'r', 't', 'a', 'p', 'f'
            synthesized, judged = [], []

            def run(self, python, args, log):
                args = [str(a) for a in args]
                jobs = json.loads(Path(args[args.index('--jobs') + 1]).read_text())
                if 'scripts/candidate_synth.py' in args:
                    for job in jobs:
                        Path(job['file']).write_bytes(job['id'].encode())
                    self.synthesized += [j['id'] for j in jobs]
                    return 0, 0.0
                self.judged += [j['id'] for j in jobs]
                if judge_exit:
                    return judge_exit, 0.0
                batch.write_json(Path(args[args.index('--output') + 1]),
                                 [{'id': j['id'], 'passes': True, 'margin_nats': 1.0, 'trim': [0, 1]} for j in jobs])
                return 0, 0.0
        return FakeTools()

    def test_failed_judging_keeps_the_round_for_the_next_start(self):
        work, tools = self.work(), self.tools(judge_exit=1)
        with self.assertRaises(SystemExit):
            batch.run_round(tools, [work], 1, self.root, self.root / 'log')
        self.assertEqual(sorted(tools.synthesized), ['en-01-r1-c0-s0', 'zh-01-r1-c0-s0'])
        saved = json.loads(work.state_path.read_text())
        self.assertEqual(saved['rounds'], 1)
        self.assertEqual(sorted(saved['candidates']), ['en-01-r1-c0-s0', 'zh-01-r1-c0-s0'])
        self.assertTrue(all('result' not in c and Path(c['file']).exists() for c in saved['candidates'].values()))

        restarted, tools = self.work(), self.tools(judge_exit=0)
        batch.rejudge_saved(tools, [restarted], {}, {}, self.root, self.root / 'log')
        self.assertIsNone(batch.run_round(tools, [restarted], 1, self.root, self.root / 'log'))
        self.assertEqual(tools.synthesized, [])
        self.assertEqual(sorted(tools.judged), ['b1-l999-en-01-r1-c0-s0', 'b1-l999-zh-01-r1-c0-s0'])
        self.assertEqual(restarted.chosen('suit', 'zh')['id'], 'zh-01-r1-c0-s0')
        self.assertEqual(json.loads(restarted.state_path.read_text())['rounds'], 1)

    def test_a_failed_deletion_leaves_a_state_the_next_start_can_rejudge(self):
        work, tools = self.work(), self.tools(judge_exit=0)
        unlink, calls = Path.unlink, []

        def failing_unlink(path, missing_ok=False):
            calls.append(path)
            if len(calls) == 2:
                raise OSError('disk error')
            return unlink(path, missing_ok=missing_ok)
        with mock.patch.object(Path, 'unlink', failing_unlink), self.assertRaises(OSError):
            batch.run_round(tools, [work], 2, self.root, self.root / 'log')
        saved = json.loads(work.state_path.read_text())['candidates']
        self.assertEqual(sorted(c for c in saved if saved[c].get('deleted')), ['en-01-r1-c0-s1', 'zh-01-r1-c0-s1'])
        self.assertEqual(sorted(c for c in saved if 'result' in saved[c]), ['en-01-r1-c0-s0', 'zh-01-r1-c0-s0'])

        restarted, tools = self.work(), self.tools(judge_exit=0)
        batch.rejudge_saved(tools, [restarted], {}, {}, self.root, self.root / 'log')
        self.assertEqual(sorted(tools.judged), ['b1-l999-en-01-r1-c0-s0', 'b1-l999-zh-01-r1-c0-s0'])
        self.assertEqual(sorted(p.name for p in restarted.cands.iterdir()), ['en-01-r1-c0-s0.wav', 'zh-01-r1-c0-s0.wav'])

    def test_files_left_by_a_lost_round_stop_the_next_round(self):
        work, tools = self.work(), self.tools(judge_exit=0)
        leftovers = [work.cands / 'en-01-r1-c0-s0.invalid', work.cands / 'zh-01-r1-c0-s0.stop.json']
        for path in leftovers:
            path.write_text('old')
        with self.assertRaises(SystemExit) as raised:
            batch.run_round(tools, [work], 1, self.root, self.root / 'log')
        self.assertEqual(str(raised.exception).splitlines()[1:], [str(p) for p in leftovers])
        self.assertEqual(tools.synthesized, [])
        self.assertEqual([p.read_text() for p in leftovers], ['old', 'old'])
        self.assertFalse(work.state_path.exists())

    def test_existing_wav_is_refused(self):
        wav = self.root / 'a.wav'
        batch.refuse_existing_takes([wav])
        wav.write_bytes(b'x')
        with self.assertRaises(SystemExit) as raised:
            batch.refuse_existing_takes([wav, self.root / 'b.wav'])
        self.assertEqual(str(raised.exception).splitlines()[1:], [str(wav)])


class PublishAsResolvedTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def work(self, lesson):
        work = object.__new__(batch.LessonWork)
        work.book, work.lesson = 1, lesson
        work.dir = self.root / f'book1-{lesson}'
        work.cands = work.dir / 'candidates'
        work.cands.mkdir(parents=True)
        work.archive = self.root / f'archive-{lesson}'
        work.recipe_path = self.root / f'recipe-{lesson}.json'
        work.state_path = work.dir / 'state.json'
        work.state = {'candidates': {}, 'rounds': 0}
        work.words = [{'word': 'suit', 'pos': 'n.', 'is_phrase': False, 'phonetic': '[ sjuːt ]'}]
        recipe = {'phoneme_targets': {'suit': {'expected': ['s uː t'], 'confusable': ['s ʊ t']}},
                  'candidate_contexts': {'suit': [{'text': 'Suit.', 'take': 'whole'}]},
                  'chinese_text': {'suit': '名词，套装。'}, 'batch': {'sources': {}}}
        work.recipe = lambda: recipe
        return work

    def test_a_lesson_is_published_after_the_round_that_resolves_it(self):
        works = [self.work(998), self.work(999)]
        synthesized, published = [], []

        class FakeTools:
            voice_python, review_python, tts_model, asr_model, phoneme_model, ffmpeg = 'v', 'r', 't', 'a', 'p', 'f'

            def run(self, python, args, log):
                args = [str(a) for a in args]
                jobs = json.loads(Path(args[args.index('--jobs') + 1]).read_text())
                if 'scripts/candidate_synth.py' in args:
                    for job in jobs:
                        Path(job['file']).write_bytes(b'x')
                    synthesized.append(sorted(f"{Path(j['file']).parent.parent.name}/{j['id']}" for j in jobs))
                    return 0, 0.0
                batch.write_json(Path(args[args.index('--output') + 1]),
                                 [{'id': j['id'], 'passes': '-l998-' in j['id'] or '-r2-' in j['id'], 'margin_nats': 1.0, 'trim': [0, 1]}
                                  for j in jobs])
                return 0, 0.0

        def finalize(work, tools, log):
            published.append((work.lesson, len(synthesized)))
            return {'status': 'published', 'recipe_sha256': 'x', 'timings_seconds': {}}
        with mock.patch.object(batch, 'finalize', finalize):
            lessons, _ = batch.run_batch(FakeTools(), works, {}, {}, 4, 1, self.root, self.root / 'log')
        self.assertEqual(published, [(998, 1), (999, 2)])
        self.assertEqual(synthesized, [['book1-998/en-01-r1-c0-s0', 'book1-998/zh-01-r1-c0-s0', 'book1-999/en-01-r1-c0-s0', 'book1-999/zh-01-r1-c0-s0'],
                                       ['book1-999/en-01-r2-c0-s0', 'book1-999/zh-01-r2-c0-s0']])
        self.assertEqual([v['status'] for v in lessons.values()], ['published', 'published'])
        self.assertFalse(works[0].dir.exists())
        self.assertTrue((works[0].archive / 'review-summary.json').exists())


class ChineseTextCheckTest(unittest.TestCase):
    def work(self, lesson, chinese_text):
        work = object.__new__(batch.LessonWork)
        work.book, work.lesson = 1, lesson
        work.words = [{'word': w, 'pos': 'n.'} for w in chinese_text]
        recipe = {'chinese_text': chinese_text}
        work.recipe = lambda: recipe
        return work

    def test_every_refused_text_is_listed_before_synthesis(self):
        works = [self.work(5, {'TV': '名词，TV。', 'bee': '名词，蜜蜂。', 'to be': '动词，be。'}),
                 self.work(6, {'CD': '名词，CD光盘。', 'son': '名词，儿子。'})]
        with self.assertRaises(SystemExit) as raised:
            batch.check_chinese_texts(works)
        lines = str(raised.exception).splitlines()[1:]
        self.assertEqual(len(lines), 2)
        self.assertIn("book1 lesson 5 'TV': '名词，TV。'", lines[0])
        self.assertIn('Latin text in a Chinese meaning: TV', lines[0])
        self.assertIn("book1 lesson 6 'CD': '名词，CD光盘。'", lines[1])

    def test_accepted_texts_pass(self):
        batch.check_chinese_texts([self.work(5, {'bee': '名词，蜜蜂。', 'to be': '动词，be。'})])


class ReuseTest(unittest.TestCase):
    def test_reuse_is_refused_when_rules_differ(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = object.__new__(batch.LessonWork)
            work.book, work.lesson = 1, 999
            work.cands = Path(tmp)
            work.state = {'candidates': {}}
            work.words = [{'word': 'son', 'pos': 'n.', 'phonetic': '[ sʌn ]'}]
            recipe = {'phoneme_targets': {'son': {'expected': ['s ʌ n'], 'confusable': ['s ɑ n']}},
                      'chinese_text': {'son': '名词，儿子。'}}
            work.recipe = lambda: recipe

            def update(change):
                change(recipe)
            work.update_recipe = update
            source = {'lesson': 4, 'file': str(Path(tmp) / 'src.wav'), 'sha256': 'x', 'text': 'Son.', 'seed': 1, 'trim': [0, 1],
                      'phoneme_targets': {'expected': ['s ʌ n'], 'confusable': ['s ɔ n']}, 'asr_homophones': None, 'vowel_rules': None}
            batch.add_reuse(work, {('son', '[ sʌn ]'): source}, {})
            self.assertEqual(work.state['candidates'], {})
            self.assertIn('phoneme_targets', recipe['batch']['reuse_rejected']['son'])

    def test_reuse_key_uses_the_ipa_override(self):
        recipe = {'batch': {'ipa_override_sources': {'thank you': {'ipa': 'θæŋk juː'}}}}
        self.assertEqual(batch.effective_phonetic(recipe, 'thank you', ''), '[ θæŋk juː ]')
        self.assertEqual(batch.effective_phonetic(recipe, 'son', '[ sʌn ]'), '[ sʌn ]')


class FinalizeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / 'repo'
        voice = self.root / 'voices/v'
        self.work = object.__new__(batch.LessonWork)
        self.work.dir = Path(self.tmp.name) / 'work'
        self.work.cands = self.work.dir / 'candidates'
        self.work.cands.mkdir(parents=True)
        self.work.archive = voice / 'lessons/x'
        self.work.words = [{'word': 'suit', 'pos': 'n.'}]
        self.work.state = {'candidates': {}}
        for patch in [mock.patch.object(batch, 'ROOT', self.root), mock.patch.object(batch, 'lessons_js_add')]:
            patch.start()
            self.addCleanup(patch.stop)

    def setup_lesson(self, book):
        self.work.book, self.work.lesson = book, 9
        self.work.recipe_path = self.root / f'voices/v/recipes/book{book}-9.json'
        self.recipe = {'book': book, 'lesson': 9, 'review_rules': 2, 'title': 't', 'chinese_text': {'suit': '名词，套装。'},
                       'trim_file': f'voices/v/lessons/book{book}-9/trims.json', 'raw_archive': f'voices/v/lessons/book{book}-9/raw'}
        batch.write_json(self.work.recipe_path, self.recipe)
        for cid, lang, text in [('en-a', 'en', 'Suit.'), ('zh-a', 'zh', '名词，套装。')]:
            path = self.work.cands / f'{cid}.wav'
            path.write_bytes(cid.encode())
            if book == 1:
                write_stop(path, {'stop_reason': 'eos', 'token_count': 9, 'max_tokens': 192})
            self.work.state['candidates'][cid] = {'id': cid, 'word': 'suit', 'language': lang, 'text': text, 'file': str(path), 'order': 0,
                                                  'seed': 1, 'source': 's', 'result': {'passes': True, 'margin_nats': 2.0, 'trim': [0, 1]}}
        return snapshot(self.root)

    def tools(self, fail_step=None):
        work = self.work

        class FakeTools:
            voice_python, review_python, tts_model, asr_model, phoneme_model = 'v', 'r', 't', 'a', 'p'
            steps = []

            def run(self, python, args, log):
                args = [str(a) for a in args]
                self.steps.append(args)
                if fail_step and fail_step in ' '.join(args):
                    return 1, 0.0
                if '--synthesize-only' in args and args[args.index('--raw-dir') + 1].endswith('raw-repro'):
                    repro = Path(args[args.index('--raw-dir') + 1])
                    repro.mkdir(exist_ok=True)
                    for f in (work.dir / 'raw').glob('*-raw*'):
                        shutil.copyfile(f, repro / f.name)
                if '--output-public' not in args and '--finalize-only' in args:
                    target = batch.ROOT / f'public/audio/book{work.book}/lesson-9/generation.json'
                    batch.write_json(target, {'clips': [], 'full_audio': {}})
                return 0, 0.0
        return FakeTools()

    def test_failed_final_check_leaves_the_published_recipe_and_trims(self):
        before = self.setup_lesson(1)
        tools = self.tools(fail_step='review_phonemes.py')
        result = batch.finalize(self.work, tools, Path(self.tmp.name) / 'log')
        self.assertEqual(result['step'], 'final_phonemes')
        self.assertEqual(snapshot(self.root), before)
        recipe = str(self.work.dir / 'recipe.json')
        self.assertTrue(all('--recipe' in a and a[a.index('--recipe') + 1] == recipe for a in tools.steps))

    def test_book2_reproduction_needs_no_stop_record(self):
        self.setup_lesson(2)
        result = batch.finalize(self.work, self.tools(), Path(self.tmp.name) / 'log')
        self.assertEqual(result['status'], 'published')
        self.assertEqual(json.loads((self.root / 'voices/v/lessons/book2-9/trims.json').read_text()), {'suit': [0, 1]})
        self.assertEqual(json.loads(self.work.recipe_path.read_text())['english_text'], {'suit': 'Suit.'})
        self.assertEqual(list((self.root / 'voices/v/lessons/book2-9/raw').glob('*.stop.json')), [])

    def test_book1_reproduction_compares_stop_records(self):
        self.setup_lesson(1)
        tools = self.tools()
        original = tools.run

        def run(python, args, log):
            code = original(python, args, log)
            if '--synthesize-only' in [str(a) for a in args] and str(args[args.index('--raw-dir') + 1]).endswith('raw-repro'):
                write_stop(self.work.dir / 'raw-repro/01-suit-en-raw.wav', {'stop_reason': 'max_tokens', 'token_count': 192, 'max_tokens': 192})
            return code
        tools.run = run
        result = batch.finalize(self.work, tools, Path(self.tmp.name) / 'log')
        self.assertEqual(result, {'status': 'final_check_failed', 'step': 'reproduce_raw_bytes', 'differing': ['01-suit-en-raw.wav']})


def snapshot(root):
    import hashlib
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob('*')) if p.is_file()}


class HomophoneDeclarationTest(unittest.TestCase):
    def test_load_time_validation(self):
        from lesson_inputs import check_homophones
        good = {'homophones': ['two', '2'], 'exact': True, 'ipa': {'too': {'ipa': 'tuː', 'source': 's'}}}
        check_homophones({'asr_homophones': {'too': good, 'your': {'homophones': ["you're"]}}}, 'r')
        for bad in [{'homophones': 'two'}, {'homophones': []}, {'homophones': [2]}, {'homophones': ['two'], 'exact': 'yes'},
                    {'homophones': ['two'], 'exact': True}, {'homophones': ['two'], 'ipa': {}}, {'homophones': ['two'], 'extra': 1}, []]:
            with self.subTest(bad=bad), self.assertRaises(SystemExit):
                check_homophones({'asr_homophones': {'too': bad}}, 'r')


class VideoScriptTest(unittest.TestCase):
    SCRIPT = ROOT / 'scripts/record_book_video.sh'

    def run_script(self, *args):
        return subprocess.run(['bash', str(self.SCRIPT), *args], capture_output=True, text=True, timeout=60)

    def test_syntax(self):
        self.assertEqual(subprocess.run(['bash', '-n', str(self.SCRIPT)]).returncode, 0)

    def test_bad_ranges_exit_2(self):
        for lessons in ['5-4', '0', '0-2', '', 'a', '3,', '-2']:
            with self.subTest(lessons=lessons):
                self.assertEqual(self.run_script('--book', '1', '--lessons', lessons).returncode, 2)

    def test_busy_port_is_refused(self):
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from threading import Thread
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
            def log_message(self, *args):
                pass
        with HTTPServer(('127.0.0.1', 0), Handler) as busy:
            worker = Thread(target=busy.serve_forever, daemon=True)
            worker.start()
            port = busy.server_port
            result = self.run_script('--book', '1', '--lessons', '1', '--port', str(port))
            busy.shutdown()
            worker.join()
        self.assertEqual(result.returncode, 1)
        self.assertIn(f'Port {port} is already in use', result.stderr)




class CandidateLocateTest(unittest.TestCase):
    def test_both_locators_agree_on_the_spellings_a_target_allows(self):
        from candidate_judge import Judge
        from review_cloned_audio import suggested_trim

        rate = 16000
        audio = np.zeros(3 * rate, dtype='float32')
        for start, end in [(.2, .8), (1.2, 2.0), (2.4, 2.8)]:
            audio[round(start * rate):round(end * rate)] = .3 * np.sin(np.arange(round(start * rate), round(end * rate)) * .2)
        judge = object.__new__(Judge)
        cases = [('hard-working', [' hardworking'], True), ('hard-working', [' hard', ' working'], True),
                 ('hard-working', [' hard', '-working'], True), ('hard-working', [' hard', ' work', ' ing'], False),
                 ('football', [' football'], True), ('football', [' foot', ' ball'], False),
                 ('the U.S.', [' the', ' U.S.'], True), ('the U.S.', [' the', ' us'], False),
                 ("o'clock", [" o'clock"], True), ("o'clock", [' oclock'], False)]
        for target, middle, found in cases:
            step = .7 / len(middle)
            words = [{'word': ' Say', 'start': .2, 'end': .8},
                     *[{'word': w, 'start': 1.25 + n * step, 'end': 1.25 + (n + 1) * step} for n, w in enumerate(middle)],
                     {'word': ' now', 'start': 2.45, 'end': 2.8}]
            judge.transcribe = lambda *args, words=words: (''.join(w['word'] for w in words), words, None)
            located = judge.locate(audio, rate, target, 'last')
            suggested = suggested_trim(words, target, audio, rate, 3.0)
            with self.subTest(target=target, middle=middle):
                if found:
                    self.assertAlmostEqual(located['trim'][0], 1.0, delta=.05)
                    self.assertAlmostEqual(located['trim'][1], 2.2, delta=.05)
                    self.assertAlmostEqual(suggested[0], 1.0, delta=.05)
                else:
                    self.assertEqual(located['reject'], 'target not found in the raw take')
                    self.assertIsNone(suggested)



if __name__ == '__main__':
    unittest.main()
