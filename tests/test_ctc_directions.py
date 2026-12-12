import argparse
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

import ctc_directions as cd


def made(name, expected, stress, final_r=False):
    return cd.direction_confusables(name, expected, stress, final_r)


class DirectionTest(unittest.TestCase):
    def test_good_vowel_directions(self):
        good = (['ɡ ʊ d'], {'ɡ ʊ d': [1]})
        self.assertEqual(made('stressed ʊ→oʊ', *good), ['ɡ oʊ d'])
        self.assertEqual(made('stressed ʊ→ʌ', *good), ['ɡ ʌ d'])
        self.assertEqual(made('stressed ʊ→uː', *good), ['ɡ uː d'])

    def test_unstressed_vowels_are_not_swapped(self):
        self.assertEqual(made('stressed ʊ→ʌ', ['f ʊ k ʊ'], {'f ʊ k ʊ': [1]}), ['f ʌ k ʊ'])

    def test_final_vowel_dropped(self):
        self.assertEqual(made('final vowel dropped, consonants left', ['n uː', 'n j uː'], {'n uː': [1], 'n j uː': [2]}), ['n', 'n j'])
        self.assertEqual(made('final vowel dropped, consonants left', ['ɡ ʊ d'], {'ɡ ʊ d': [1]}), [])
        self.assertEqual(made('final vowel dropped, consonants left', ['f ɪ ɚ'], {'f ɪ ɚ': [1]}), [])

    def test_initial_weak_vowel(self):
        excuse = ['ɪ k s k j uː z']
        self.assertEqual(made('unstressed initial ɪ→eɪ', excuse, {excuse[0]: [5]}), ['eɪ k s k j uː z'])
        self.assertEqual(made('unstressed initial ɪ→eɪ', ['ɪ t'], {'ɪ t': [0]}), [])

    def test_thank_you_directions(self):
        thank = ['θ æ ŋ k j uː']
        stress = {thank[0]: [1, 5]}
        self.assertEqual(made('stressed æ→ɛ', thank, stress), ['θ ɛ ŋ k j uː'])
        self.assertEqual(made('j after k or ɡ dropped', thank, stress), ['θ æ ŋ k uː'])
        self.assertEqual(made('j after k or ɡ dropped', ['ɑː ɡ j uː'], {'ɑː ɡ j uː': [0]}), ['ɑː ɡ uː'])

    def test_daughter_directions(self):
        daughter = ['d ɔː t ɚ']
        stress = {daughter[0]: [1]}
        self.assertEqual(made('stressed ɔː→ɑː', daughter, stress), ['d ɑː t ɚ'])
        self.assertEqual(made('initial d→t', daughter, stress), ['t ɔː t ɚ'])

    def test_stressed_uu_fronted_split_by_the_phone_before(self):
        new, stress = ['n uː', 'n j uː'], {'n uː': [1], 'n j uː': [2]}
        coronal = 'stressed uː→i(ː) after a coronal or j'
        other = 'stressed uː→i(ː) after p b m f v k ɡ h w or initially'
        rest = 'stressed uː→i(ː) after any other phone'
        self.assertEqual(made(coronal, new, stress), ['n i', 'n iː', 'n j i', 'n j iː'])
        self.assertEqual(made(other, new, stress), [])
        self.assertEqual(made(other, ['m uː n', 'uː z'], {'m uː n': [1], 'uː z': [0]}), ['m i n', 'm iː n', 'i z', 'iː z'])
        self.assertEqual(made(rest, ['ɹ uː m'], {'ɹ uː m': [1]}), ['ɹ i m', 'ɹ iː m'])
        self.assertEqual(made(coronal, ['ɹ uː m'], {'ɹ uː m': [1]}), [])

    def test_stressed_short_i_token(self):
        self.assertEqual(made('stressed ɪ→i (short token)', ['m ɪ s'], {'m ɪ s': [1]}), ['m i s'])
        self.assertEqual(made('stressed ɪ→i (short token)', ['ɪ k s k j uː z'], {'ɪ k s k j uː z': [5]}), [])

    def test_two_directions_together(self):
        combos = cd.direction_combinations(['θ æ ŋ k j uː'], {'θ æ ŋ k j uː': [1, 5]}, False)
        self.assertEqual(combos['θ ɛ ŋ k uː'], [('stressed æ→ɛ', 'j after k or ɡ dropped')])
        self.assertEqual(combos['θ æ ŋ k i'], [('j after k or ɡ dropped', 'stressed uː→i(ː) after p b m f v k ɡ h w or initially')])
        cute = cd.direction_combinations(['k j uː t'], {'k j uː t': [2]}, False)
        self.assertEqual(cute['k iː t'], [('j after k or ɡ dropped', 'stressed uː→i(ː) after p b m f v k ɡ h w or initially')])
        self.assertFalse(any('stressed uː→i(ː) after a coronal or j' in pair for pairs in cute.values() for pair in pairs
                             if 'j after k or ɡ dropped' in pair))
        self.assertNotIn('θ ɛ ŋ k j uː', combos)

    def test_directions_on_one_phone_do_not_combine(self):
        combos = cd.direction_combinations(['ɡ ʊ d'], {'ɡ ʊ d': [1]}, False)
        self.assertEqual(combos, {})

    def test_exempted_directions_read_the_dropped_confusables(self):
        thank, stress = ['θ æ ŋ k j uː'], {'θ æ ŋ k j uː': [1, 5]}
        record = {'vowel_rule': {'dropped_confusable': ['θ ɛ ŋ k uː']}}
        self.assertEqual(cd.exempted_directions(record, thank, stress, False), ['j after k or ɡ dropped', 'stressed æ→ɛ'])
        record = {'vowel_rule': {'dropped_confusable': ['θ æ ŋ k uː']}}
        self.assertEqual(cd.exempted_directions(record, thank, stress, False), ['j after k or ɡ dropped'])

    def test_expected_and_neutralized_results_are_left_out(self):
        self.assertEqual(made('stressed ʊ→uː', ['ɡ ʊ d', 'ɡ uː d'], {'ɡ ʊ d': [1], 'ɡ uː d': [1]}), [])
        self.assertEqual(made('final vowel dropped, consonants left', ['n uː', 'n'], {'n uː': [1], 'n': []}), [])


class AcceptanceTest(unittest.TestCase):
    def clip(self, **change):
        return {'spelling_matches': True, 'non_speech': {'passes': True}, **change}

    def test_spelling_and_quiet_edges_at_both_speeds_ignore_the_margin(self):
        self.assertTrue(cd.accepted({'margin_nats': -5.0, 'slow': self.clip(), 'normal': self.clip()}))

    def test_any_failing_condition_rejects(self):
        for result in [{'slow': self.clip(), 'normal': self.clip(spelling_matches=False)},
                       {'slow': self.clip(non_speech={'passes': False}), 'normal': self.clip()},
                       {'slow': self.clip(vowel_rule={'passes': False}), 'normal': self.clip()},
                       {'slow': self.clip()},
                       {'reject': 'target not found in the raw take'}]:
            self.assertFalse(cd.accepted(result))


class AccuracyTest(unittest.TestCase):
    def test_share_leading_by_the_margin(self):
        result = cd.accuracy([('w', 1.0)] * 19 + [('x', 0.99)])
        self.assertEqual((result['samples'], result['accuracy'], result['conclusion']), (20, 0.95, 'ctc_valid'))
        result = cd.accuracy([('w', 2.0)] * 18 + [('x', 0.5)] * 2)
        self.assertEqual((result['accuracy'], result['conclusion']), (0.9, 'ctc_invalid'))

    def test_too_few_samples_give_no_conclusion(self):
        self.assertEqual(cd.accuracy([('w', 3.0)] * 19)['conclusion'], 'insufficient_samples')
        self.assertEqual(cd.accuracy([]), {'samples': 0, 'accuracy': None, 'conclusion': 'insufficient_samples'})


class FakeModel:
    def __init__(self, leads):
        self.leads = leads

    def log_probs(self, samples, rate):
        return None

    def score(self, logp, spelled):
        return -self.leads.get(spelled, 0.0)


class EvaluationTest(unittest.TestCase):
    def token(self, word, expected, stress):
        return {'word': word, 'lesson': 'book1-1', 'file': f'{word}.wav', 'expected': [expected], 'stress': {expected: stress}}

    def run_evaluate(self, tokens, leads):
        with mock.patch('soundfile.read', return_value=([0.0], 16000)), \
                mock.patch('evaluate_phoneme_models.spell', lambda model, phones: ' '.join(phones)):
            return cd.evaluate(FakeModel(leads), tokens)

    def test_lead_just_under_the_margin_does_not_count(self):
        result = self.run_evaluate([self.token('good', 'ɡ ʊ d', [1])], {'ɡ oʊ d': 0.9996})
        entry = result['stressed ʊ→oʊ']
        self.assertEqual(entry['words'][0][2], 0.9996)
        self.assertEqual(entry['misses'][0][3], 1.0)
        self.assertEqual(cd.accuracy([(w, lead) for _, w, lead in entry['words']])['accuracy'], 0.0)

    def test_excluded_direction_is_not_counted(self):
        token = {**self.token('good', 'ɡ ʊ d', [1]), 'excluded_directions': ['stressed ʊ→uː']}
        result = self.run_evaluate([token], {})
        self.assertEqual(result['stressed ʊ→uː']['words'], [])
        self.assertEqual(result['stressed ʊ→uː']['excluded'], [['book1-1', 'good', 'passed by gate A dropping this direction']])
        self.assertEqual(len(result['stressed ʊ→oʊ']['words']), 1)


    def test_repeated_words_are_refused(self):
        with self.assertRaises(SystemExit):
            self.run_evaluate([self.token('good', 'ɡ ʊ d', [1]), self.token('Good', 'ɡ ʊ d', [1])], {})


    def test_takes_beyond_the_per_word_limit_are_refused(self):
        for seeds, max_takes in [(3, 2), (1, 3), (0, 2)]:
            with self.assertRaises(SystemExit):
                cd.synth(argparse.Namespace(seeds=seeds, max_takes=max_takes, rounds=1, work_root=Path('/nonexistent')))


class ModelEvaluationExclusionTest(unittest.TestCase):
    def test_gate_a_exclusion_follows_the_dropped_confusables_exactly(self):
        import evaluate_phoneme_models as epm

        miss = {'sequence': 'm ɪ s', 'stressed': 1}
        self.assertEqual(epm.gate_a_contrasts({'vowel_rule': {'dropped_confusable': ['m i s']}}, miss), [])
        self.assertEqual(epm.gate_a_contrasts({'vowel_rule': {'dropped_confusable': ['m iː s']}}, miss), ['i_vowels'])


if __name__ == '__main__':
    unittest.main()
