import json
import os
from pathlib import Path
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import soundfile as sf

import acoustic_calibration as ac
from phoneme_ctc import PhonemeModel, word_targets
from lesson_inputs import raw_source
from vowel_acoustics import VowelJudge

RECIPES = ROOT / 'voices/uploaded-teacher-20261207/recipes'


def token(word, phone, f1, f2, duration, ctx='voiced'):
    return {'word': word, 'origin': 'published', 'phone': phone, 'context': ctx,
            'vowel': {'f1_hz': f1, 'f2_hz': f2, 'duration_ms': duration}}


class ContextTest(unittest.TestCase):
    def test_following_consonant_groups(self):
        self.assertEqual(ac.context('ɡ ʊ d'.split(), 1), 'voiced')
        self.assertEqual(ac.context('b ʊ k'.split(), 1), 'voiceless')
        self.assertEqual(ac.context('t uː'.split(), 1), 'final')
        self.assertEqual(ac.context('f ʊ l'.split(), 1), 'pre_liquid')

    def test_final_l_classes(self):
        self.assertEqual(ac.token_classes('s k uː l'.split(), 2)[1], ('vowel_l', 2))
        self.assertEqual(ac.token_classes('p ɛ n s əl'.split(), 1)[1], ('vowel_l', 4))
        self.assertEqual(ac.token_classes('n j uː'.split(), 2)[1], ('open', 2))
        self.assertIsNone(ac.token_classes('ɡ ʊ d'.split(), 1)[1])


class ClassifyTest(unittest.TestCase):
    CONTRAST = {'name': 'u', 'kind': 'vowel', 'classes': ['ʊ', 'uː'], 'margin': 1.0}

    def calibration(self):
        tokens = [token(f'u{n}', 'ʊ', 450 + n * 5, 1100 + n * 10, 120 + n) for n in range(4)]
        tokens += [token(f'w{n}', 'uː', 320 + n * 5, 1400 + n * 10, 200 + n) for n in range(4)]
        return {'tokens': tokens + [token('same', 'uː', 451, 1101, 121)]}

    def test_word_never_judges_itself(self):
        words = {t['word'] for t, _ in ac._members(self.calibration(), self.CONTRAST, 'same')}
        self.assertNotIn('same', words)
        self.assertIn('same', {t['word'] for t, _ in ac._members(self.calibration(), self.CONTRAST, None)})

    def test_leave_one_word_out_counts_words(self):
        result, enabled = ac.leave_one_word_out(self.calibration(), self.CONTRAST)
        self.assertEqual(result['ʊ']['word_count'], 4)
        self.assertFalse(enabled)

    def test_nearest_class(self):
        verdict = ac.classify(self.calibration(), self.CONTRAST, token('x', 'ʊ', 460, 1120, 125), 'x')
        self.assertEqual(verdict['nearest'], 'ʊ')


@unittest.skipUnless(ac.CALIBRATION.exists(), 'no calibration file')
class VoiceCalibrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = PhonemeModel(os.environ['PHONEME_MODEL'])
        cls.calibration = ac.load(cls.model)

    def test_leave_one_word_out_reproduces(self):
        for contrast in self.calibration['contrasts']:
            with self.subTest(contrast=contrast['name']):
                result, enabled = ac.leave_one_word_out(self.calibration, contrast)
                self.assertEqual(enabled, contrast['enabled'])
                for name, stats in result.items():
                    self.assertEqual(stats['words'], contrast['leave_one_word_out'][name]['words'])
                    self.assertEqual(stats['accuracy'], contrast['leave_one_word_out'][name]['accuracy'])

    def test_enabled_only_with_enough_words_and_accuracy(self):
        for contrast in self.calibration['contrasts']:
            stats = contrast['leave_one_word_out'].values()
            ready = all(s['word_count'] >= ac.MIN_WORDS and s['accuracy'] is not None and s['accuracy'] >= ac.MIN_ACCURACY
                        for s in stats)
            self.assertEqual(contrast['enabled'], ready, contrast['name'])


    def test_ctc_status_comes_from_the_evaluation(self):
        status = {c['name']: c['ctc'] for c in self.calibration['contrasts']}
        self.assertEqual(status['u_vowels']['invalid_targets'], ['ʊ'])
        self.assertEqual(status['final_dark_l']['invalid_targets'], ['vowel_l'])
        self.assertTrue(status['u_vowels']['gate_a'] and status['final_dark_l']['gate_a'])
        self.assertFalse(status['i_vowels']['gate_a'] or status['ae_e']['gate_a'])
        self.assertEqual(status['u_vowels']['gate_a_targets'], ['ʊ'])
        self.assertEqual(status['final_dark_l']['gate_a_targets'], ['vowel_l'])
        evaluation = json.loads(ac.EVALUATION.read_text())
        self.assertEqual(set(evaluation['reference_origins']), {'published:final_checks_pass', 'published:automatic_review'})

    def test_calibration_screening_drops_what_gate_a_drops(self):
        import build_acoustic_calibration as build
        self.assertEqual(build.gate_a_dropped(['ɡ ʊ d'], ['ɡ uː d', 'ɡ ʌ d', 'ɡ oʊ d', 'k ʊ d'], {'ɡ ʊ d': [1]}, False),
                         ['ɡ oʊ d', 'ɡ uː d', 'ɡ ʌ d'])
        self.assertEqual(build.gate_a_dropped(['f uː d'], ['f ʊ d', 'f ʌ d'], {'f uː d': [1]}, False), [])
        self.assertEqual(build.gate_a_dropped(['f iː l'], ['f iː', 'f ɪ l'], {'f iː l': [1]}, False), ['f iː'])

    def test_direction_gate_takes_approved_invalid_directions_from_the_evaluation(self):
        gate, evidence = ac.direction_validity()
        evaluation = json.loads((ROOT / evidence['evaluation']).read_text())
        self.assertEqual(gate, sorted(n for n, e in evaluation['directions'].items()
                                      if n in ac.GATE_A_APPROVED_DIRECTIONS and e['conclusion'] == 'ctc_invalid'))
        self.assertTrue(all(evaluation['directions'][n]['samples'] >= 20 for n in gate))

    def test_direction_gate_drops_only_what_its_directions_make(self):
        stress = {'θ æ ŋ k j uː': [1, 5]}
        confusable = ['θ ɛ ŋ k j uː', 'θ æ ŋ k uː', 's æ ŋ k j uː']
        self.assertEqual(sorted(ac.gate_a_direction_dropped(['θ æ ŋ k j uː'], confusable, stress, False,
                                                            ['stressed æ→ɛ', 'j after k or ɡ dropped'])), ['θ æ ŋ k uː', 'θ ɛ ŋ k j uː'])
        self.assertEqual(sorted(ac.gate_a_direction_dropped(['θ æ ŋ k j uː'], confusable, stress, False, ['stressed æ→ɛ'])), ['θ ɛ ŋ k j uː'])
        self.assertEqual(ac.gate_a_direction_dropped(['θ æ ŋ k j uː'], confusable, stress, False, []), {})

    def test_a_combination_is_dropped_only_when_both_of_its_directions_are(self):
        stress = {'θ æ ŋ k j uː': [1, 5]}
        confusable = ['θ ɛ ŋ k uː', 'θ ɛ ŋ k i']
        both = ['stressed æ→ɛ', 'j after k or ɡ dropped']
        self.assertEqual(ac.gate_a_direction_dropped(['θ æ ŋ k j uː'], confusable, stress, False, both),
                         {'θ ɛ ŋ k uː': both})
        self.assertEqual(ac.gate_a_direction_dropped(['θ æ ŋ k j uː'], confusable, stress, False, ['stressed æ→ɛ']), {})

    def test_other_lengths_of_a_dropped_confusable_are_dropped_with_it(self):
        stress = {'θ æ ŋ k j uː': [1, 5]}
        confusable = ['θ ɛ ŋ k uː', 'θ ɛ ŋ k u', 'θ ɛː ŋ k ʉ', 'θ ɛ ŋ k i']
        names, records = ac.gate_a_drops(['θ æ ŋ k j uː'], confusable, stress, False, [],
                                         ['stressed æ→ɛ', 'j after k or ɡ dropped'])
        self.assertEqual(names, ['directions'])
        self.assertEqual(sorted(records), ['θ ɛ ŋ k u', 'θ ɛ ŋ k uː', 'θ ɛː ŋ k ʉ'])
        self.assertEqual(records['θ ɛ ŋ k u']['length_form_of'], 'θ ɛ ŋ k uː')

    def test_short_i_token_direction_leaves_the_long_form_to_ctc(self):
        names, records = ac.gate_a_drops(['m ɪ s'], ['m i s', 'm iː s'], {'m ɪ s': [1]}, False, [],
                                         ['stressed ɪ→i (short token)'])
        self.assertEqual(sorted(records), ['m i s'])




class GateATest(unittest.TestCase):
    U = {'name': 'u_vowels', 'kind': 'vowel', 'classes': ['ʊ', 'uː', 'ʌ']}
    L = {'name': 'final_dark_l', 'kind': 'final_l', 'classes': ['vowel_l', 'open']}
    AE = {'name': 'ae_e', 'kind': 'vowel', 'classes': ['æ', 'ɛ']}

    def test_drops_only_the_invalid_direction(self):
        confusable = ['ɡ uː d', 'ɡ ʌ d', 'ɡ ɔ d', 'k ʊ d']
        self.assertEqual(ac.gate_a_dropped(self.U, ['ɡ ʊ d'], confusable, ['ʊ']), ['ɡ uː d', 'ɡ ʌ d'])
        self.assertEqual(ac.gate_a_dropped(self.U, ['f uː d'], ['f ʊ d', 'f oʊ d'], ['ʊ']), [])
        self.assertEqual(ac.gate_a_dropped(self.U, ['ɡ ʊ d'], confusable, []), [])

    def test_edge_confusables_of_an_invalid_direction_need_the_energy_boundary(self):
        new = {'n uː': [1]}
        dropped = sorted(ac.gate_a_direction_dropped(['n uː'], ['n', 'uː', 'n ʊ'], new, False, ['final vowel dropped, consonants left']))
        self.assertEqual(dropped, ['n'])
        self.assertEqual(ac.edge_confusables(['n uː'], dropped), ['n'])

    def test_edge_confusables_outside_invalid_directions_stay_with_ctc(self):
        stress = {'θ æ ŋ k j uː': [1, 5]}
        confusable = ['θ æ ŋ k j', 'æ ŋ k j uː', 'θ æ ŋ k uː']
        dropped = sorted(ac.gate_a_direction_dropped(['θ æ ŋ k j uː'], confusable, stress, False,
                                                     ['final vowel dropped, consonants left', 'j after k or ɡ dropped']))
        self.assertEqual(dropped, ['θ æ ŋ k uː'])
        self.assertEqual(ac.edge_confusables(['θ æ ŋ k j uː'], dropped), [])
        self.assertEqual(ac.integrity_check(None, None, 'θ æ ŋ k j uː', dropped, ['θ æ ŋ k j uː']), {'path': 'ctc'})

    def test_energy_boundary_needs_the_raw_take(self):
        with self.assertRaises(SystemExit):
            ac.integrity_check(None, None, 'n uː', ['n'], ['n uː'])

    def test_final_l_drop(self):
        self.assertEqual(ac.gate_a_dropped(self.L, ['s k uː l'], ['s k uː', 's k oʊ l'], ['vowel_l']), ['s k uː'])
        self.assertEqual(ac.gate_a_dropped(self.L, ['t uː'], ['t uː l', 't oʊ'], ['vowel_l']), [])

    def evaluation(self, classes, reference):
        from phoneme_ctc import MODEL
        from voice_prompt import sha256
        return {'margin_nats': 1.0, 'reference_origins': {'published:automatic_review': 3},
                'references_used': [{'file': reference.name, 'sha256': sha256(reference)}],
                'models': {'onnx:x': {'files_sha256': MODEL['sha256'], 'contrasts': {
                    name: {'classes': {c: {'accuracy': a, 'false_accept_rate': 0.0} for c, a in values.items()}}
                    for name, values in classes.items()}}}}

    def validity(self, contrast, classes):
        import tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            path, reference = Path(tmp) / 'evaluation.json', Path(tmp) / 'clip.wav'
            reference.write_bytes(b'clip')
            path.write_text(json.dumps(self.evaluation(classes, reference)))
            with mock.patch.object(ac, 'EVALUATION', path), mock.patch.object(ac, 'ROOT', Path(tmp)):
                return ac.ctc_validity(contrast)

    def test_gate_a_takes_approved_and_invalid_directions_only(self):
        both = self.validity(self.U, {'u_vowels': {'ʊ': .1, 'uː': .5, 'ʌ': 1.0}})
        self.assertEqual(both['invalid_targets'], ['uː', 'ʊ'])
        self.assertEqual(both['gate_a_targets'], ['ʊ'])
        self.assertTrue(both['gate_a'])
        valid = self.validity(self.U, {'u_vowels': {'ʊ': .96, 'uː': .5, 'ʌ': 1.0}})
        self.assertEqual(valid['gate_a_targets'], [])
        self.assertFalse(valid['gate_a'])
        unapproved = self.validity(self.AE, {'ae_e': {'æ': .5, 'ɛ': .5}})
        self.assertEqual(unapproved['invalid_targets'], ['æ', 'ɛ'])
        self.assertFalse(unapproved['gate_a'])

    def test_a_changed_reference_stops(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            reference = Path(tmp) / 'clip.wav'
            reference.write_bytes(b'clip')
            evaluation = self.evaluation({'u_vowels': {'ʊ': .1, 'uː': 1.0, 'ʌ': 1.0}}, reference)
            reference.write_bytes(b'changed')
            with mock.patch.object(ac, 'ROOT', Path(tmp)), self.assertRaises(SystemExit):
                ac.check_references(evaluation, 'e.json')
            with self.assertRaises(SystemExit):
                ac.check_references({**evaluation, 'references_used': []}, 'e.json')

    def test_missing_accuracy_stops(self):
        for bad in [None, float('nan'), 1.5, '0.9']:
            with self.subTest(bad=bad), self.assertRaises(SystemExit):
                self.validity(self.U, {'u_vowels': {'ʊ': bad, 'uː': 1.0, 'ʌ': 1.0}})

    def test_spelling_is_judged_per_word(self):
        from candidate_judge import gate_a_spelling_ok
        from review_cloned_audio import gate_a_spelling
        exact = {'phoneme_pass_by': 'ctc', 'spelling_matches': True}
        gate = {'phoneme_pass_by': 'gate_a:u_vowels', 'spelling_matches': True}
        homophone = {'phoneme_pass_by': 'ctc', 'spelling_matches': False}
        self.assertTrue(gate_a_spelling_ok([gate, exact]))
        self.assertFalse(gate_a_spelling_ok([gate, homophone]))
        self.assertTrue(gate_a_spelling_ok([exact, homophone]))
        clips = [{'word': 'good', 'language': 'en', 'matches': True, **gate}, {'word': 'good', 'language': 'en', 'matches': True, **homophone},
                 {'word': 'too', 'language': 'en', 'matches': True, **homophone}, {'word': 'good', 'language': 'zh', 'matches': True}]
        self.assertTrue(gate_a_spelling(clips))
        self.assertEqual([c['matches'] for c in clips], [False, False, True, True])
        self.assertFalse(gate_a_spelling([{'word': 'too', 'language': 'en', 'matches': True, **homophone}]))

    def test_atomic_write_leaves_no_partial_file(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'a.json'
            ac.atomic_write_json(path, {'x': 1})
            self.assertEqual(json.loads(path.read_text()), {'x': 1})
            self.assertEqual([p.name for p in Path(tmp).iterdir()], ['a.json'])


class EvaluationMarginTest(unittest.TestCase):
    def test_margin_must_match_the_review(self):
        ac.check_margin({'margin_nats': 1.0}, Path('e.json'))
        for bad in [{}, {'margin_nats': '1.0'}, {'margin_nats': 2.0}, {'margin_nats': None}]:
            with self.assertRaises(SystemExit):
                ac.check_margin(bad, Path('e.json'))


class CalibrationIntegrityTest(unittest.TestCase):
    def result(self, slow_integrity):
        clip = {'spelling_matches': True, 'integrity': {'path': 'ctc'}}
        return {'passes': True, 'margin_nats': 3.0, 'slow': {**clip, 'integrity': slow_integrity}, 'normal': clip}

    def test_failing_energy_boundary_excludes_a_reference(self):
        import build_acoustic_calibration as bac
        self.assertTrue(bac.reference_pass(self.result({'path': 'ctc'})))
        self.assertTrue(bac.reference_pass(self.result({'path': 'energy_boundary', 'passes': True})))
        self.assertFalse(bac.reference_pass(self.result({'path': 'energy_boundary', 'passes': False})))

    def test_blue_drops_an_edge_confusable_so_judging_checks_the_boundary(self):
        import build_acoustic_calibration as bac
        dropped = bac.pseudo_recipe({'blue': {'phonetic': '[ bluː ]'}})['calibration_gate']['blue']['dropped_confusable']
        self.assertIn('b l', ac.edge_confusables(['b l uː'], dropped))



class RecipeEvidenceTest(unittest.TestCase):
    def test_changing_the_source_recipe_invalidates_the_evaluation(self):
        import hashlib
        import tempfile
        import lesson_inputs

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            voice = root / 'voices/uploaded-teacher-20261207'
            (voice / 'recipes').mkdir(parents=True)
            (voice / 'lessons/book1-9').mkdir(parents=True)
            (root / 'public').mkdir()
            clip = root / 'public/a.wav'
            clip.write_bytes(b'audio')
            recipe = voice / 'recipes/book1-9.json'

            def publish(text):
                recipe.write_text(text)
                digest = hashlib.sha256(recipe.read_bytes()).hexdigest()
                (voice / 'lessons/book1-9/review-summary.json').write_text(
                    json.dumps({'final_checks_pass': True, 'final_checks_recipe_sha256': digest}))
                return digest

            evaluation = {'references_used': [{'lesson': 'book1-9', 'word': 'a', 'source': 'book1_final', 'file': 'public/a.wav',
                                               'sha256': hashlib.sha256(b'audio').hexdigest(), 'recipe_sha256': publish('{}')}]}
            with mock.patch.object(ac, 'ROOT', root), mock.patch.object(lesson_inputs, 'ROOT', root):
                ac.check_references(evaluation, 'evaluation.json')
                publish('{"phoneme_targets": {}}')
                with self.assertRaises(SystemExit):
                    ac.check_references(evaluation, 'evaluation.json')
                recipe.write_text('{}')
                with self.assertRaises(SystemExit):
                    ac.check_references(evaluation, 'evaluation.json')
                del evaluation['references_used'][0]['recipe_sha256']
                with self.assertRaises(SystemExit):
                    ac.check_references(evaluation, 'evaluation.json')


if __name__ == '__main__':
    unittest.main()
