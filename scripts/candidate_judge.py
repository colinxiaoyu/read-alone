#!/usr/bin/env python3
"""Cut, export and judge batch candidates with the final-review rules (R1–R4, phoneme margin, declared vowel rules, gate A, energy outside speech)."""

import argparse
import json
from pathlib import Path

from asr_rules import COMPOUND_SILENCE_DB, WhisperScorer, compound_check, homophone_check, pinyin_matches, spelling_matches, split_compound, word_spans
from clip_processing import export_clip, read_stop, stop_required, trim
from acoustic_calibration import integrity_check
from clip_quality import non_speech_check
from generate_cloned_audio import ROOT, write_json
from lesson_inputs import load_recipe
from phoneme_ctc import PhonemeModel, word_targets
from vowel_acoustics import VowelJudge

MAX_RAW_SECONDS = 10


def gate_a_spelling_ok(checks):
    return not any(str(c['phoneme_pass_by']).startswith('gate_a:') for c in checks) or all(c['spelling_matches'] for c in checks)


class Judge:
    def __init__(self, asr_model, phoneme_model, ffmpeg, profile):
        from faster_whisper import WhisperModel

        self.whisper = WhisperModel(str(asr_model), device='cpu', compute_type='int8', cpu_threads=4, local_files_only=True)
        self.scorer = WhisperScorer(self.whisper)
        self.phonemes = PhonemeModel(phoneme_model)
        self.ffmpeg = ffmpeg
        self.processing = profile['processing']
        self.recipes = {}
        self.entries = json.loads((ROOT / 'words/nce_words.json').read_text())

    def recipe(self, book, lesson, path):
        key = (book, lesson)
        if key not in self.recipes:
            recipe = load_recipe(book, lesson, None, path)
            self.recipes[key] = (recipe, VowelJudge(self.phonemes, recipe, ROOT))
        return self.recipes[key]

    def transcribe(self, audio, rate, language):
        import numpy as np

        x = np.interp(np.arange(round(len(audio) * 16000 / rate)) / 16000, np.arange(len(audio)) / rate, audio).astype('float32')
        segments, _ = self.whisper.transcribe(x, language=language, beam_size=3, word_timestamps=True,
                                              vad_filter=False, condition_on_previous_text=False)
        segments = list(segments)
        words = [{'word': w.word, 'start': w.start, 'end': w.end} for s in segments for w in (s.words or [])]
        return ' '.join(s.text.strip() for s in segments), words, x

    def locate(self, audio, rate, word, take):
        """Each cut is the middle of the longest quiet run next to the target occurrence."""
        import numpy as np

        text, words, _ = self.transcribe(audio, rate, 'en')
        found = word_spans(words, word)
        result = {'raw_recognized': text}
        if not found:
            result['reject'] = 'target not found in the raw take'
            return result
        i, j = found[0] if take == 'first' else found[-1]
        frame = max(1, round(rate * .01))
        rms = np.sqrt(np.mean(audio[:len(audio) // frame * frame].reshape(-1, frame) ** 2, axis=1))
        peak = float(rms.max())
        start, end = 0.0, len(audio) / rate
        for side, lo, hi in [('start', words[i - 1]['end'] - .1 if i else None, words[i]['start'] + .05),
                             ('end', words[j]['end'] - .05, words[j + 1]['start'] + .1 if j + 1 < len(words) else None)]:
            if (side == 'start' and lo is None) or (side == 'end' and hi is None):
                continue
            frames = np.arange(max(0, int(lo * 100)), min(len(rms), int(hi * 100) + 1))
            if not len(frames):
                result['reject'] = f'no frames between the words at the {side} cut'
                return result
            quiet = rms[frames] < peak * 10 ** (COMPOUND_SILENCE_DB / 20)
            runs, begin = [], None
            for n, flag in enumerate(list(quiet) + [False]):
                if flag and begin is None:
                    begin = n
                if not flag and begin is not None:
                    runs.append((n - begin, begin, n))
                    begin = None
            if not runs:
                level = float(20 * np.log10(rms[frames].min() / peak + 1e-12))
                result['reject'] = f'no frame below {COMPOUND_SILENCE_DB} dB at the {side} cut (quietest {level:.1f} dB)'
                return result
            _, first, last = max(runs)
            cut = int(frames[(first + last) // 2])
            result[f'{side}_cut_db'] = round(float(20 * np.log10(rms[cut] / peak + 1e-12)), 1)
            result[f'{side}_quiet_seconds'] = round((last - first) * .01, 2)
            if side == 'start':
                start = cut * .01
            else:
                end = cut * .01
        result['trim'] = [start, end]
        return result

    def english(self, job, recipe, vowel_judge, audio, rate, out_dir):
        import numpy as np
        import soundfile as sf

        word = job['word']
        record = {}
        if 'trim' in job:
            record['trim'] = job['trim']
        elif job['take'] == 'whole':
            record['trim'] = [0, len(audio) / rate]
        else:
            record.update(self.locate(audio, rate, word, job['take']))
            if 'reject' in record:
                return record
        if word not in recipe.get('phoneme_targets', {}):
            record['reject'] = 'recipe has no phoneme_targets for this word'
            return record
        expected, confusable = word_targets(recipe, word, True)
        segment = trim(audio, rate, record['trim'])
        margins = []
        for kind, speed in self.processing['english_speeds'].items():
            target = out_dir / f'{job["id"]}-{kind}.wav'
            export_clip(segment.copy(), rate, self.processing, speed, target, self.ffmpeg)
            final, final_rate = sf.read(target, dtype='float32')
            text, words, x = self.transcribe(final, final_rate, 'en')
            logp = self.phonemes.log_probs(final, final_rate)
            source = lambda: {'samples': audio, 'rate': rate, 'trim': record['trim']}
            ctc = vowel_judge(word, logp, final, final_rate, speed, expected, confusable, source)
            calibration_gate = recipe.get('calibration_gate', {}).get(word)
            if calibration_gate:
                ctc['integrity'] = integrity_check(self.phonemes, source, ctc['judgment']['best_expected'],
                                                   calibration_gate['dropped_confusable'], expected)
                if ctc['integrity']['path'] == 'energy_boundary' and not ctc['integrity']['passes']:
                    ctc['passes'] = False
            check = {'recognized': text, 'spelling_matches': spelling_matches(text, word),
                     'phoneme': {k: ctc['judgment'][k] for k in ['best_expected', 'best_confusable', 'margin_nats']},
                     'phoneme_passes': ctc['passes'], 'phoneme_pass_by': ctc['phoneme_pass_by'], 'integrity': ctc['integrity'],
                     'non_speech': non_speech_check(self.phonemes, logp, final, final_rate, ctc['judgment']['best_expected'])}
            if 'vowel_rule' in ctc:
                check['vowel_rule'] = {k: v for k, v in ctc['vowel_rule'].items() if k != 'ctc_without_replaced'}
            asr_ok = check['spelling_matches']
            if not asr_ok:
                homophones = recipe.get('asr_homophones', {}).get(word)
                if split_compound(text, word):
                    rule = compound_check(word, text, words, final, final_rate, self.phonemes, logp, expected)
                elif homophones:
                    rule = homophone_check(homophones, word, text, self.scorer, self.scorer.encode_audio(x), ctc, self.entries)
                    rule.pop('ctc')
                else:
                    rule = {'rule': 'none', 'passes': False}
                check['asr_rule'] = rule
                asr_ok = rule['passes']
            check['passes'] = bool(asr_ok and ctc['passes'] and check['non_speech']['passes'])
            if ctc['passes'] and not ctc['judgment']['passes']:
                margins.append(ctc['vowel_rule']['ctc_without_replaced']['margin_nats'])
            else:
                margins.append(ctc['judgment']['margin_nats'])
            record[kind] = check
            target.unlink()
        record['margin_nats'] = float(np.min(margins))
        record['passes'] = all(record[kind]['passes'] for kind in self.processing['english_speeds'])
        if not gate_a_spelling_ok([record[kind] for kind in self.processing['english_speeds']]):
            record['passes'] = False
            record['gate_a_spelling'] = 'gate A needs Whisper to spell the word exactly at both speeds'
        return record

    def chinese(self, job, recipe, audio, rate, out_dir):
        import soundfile as sf

        target = out_dir / f'{job["id"]}-meaning.wav'
        export_clip(audio.copy(), rate, self.processing, self.processing['chinese_speed'], target, self.ffmpeg)
        final, final_rate = sf.read(target, dtype='float32')
        text, words, _ = self.transcribe(final, final_rate, 'zh')
        target.unlink()
        same, want, got = pinyin_matches(job['text'], text)
        result = {'recognized': text, 'pinyin': {'expected': want, 'recognized': got}, 'passes': bool(same), 'margin_nats': 0.0}
        if recipe['book'] == 1:
            result['non_speech'] = non_speech_check(self.phonemes, None, final, final_rate, words=words)
            result['passes'] = bool(same and result['non_speech']['passes'])
        return result

    def __call__(self, job, out_dir):
        import soundfile as sf

        path = Path(job['file'])
        record = {'id': job['id']}
        if path.with_suffix('.invalid').exists():
            return {**record, 'passes': False, 'reject': 'invalid synthesis: ' + path.with_suffix('.invalid').read_text().strip()}
        recipe, vowel_judge = self.recipe(job['book'], job['lesson'], job['recipe'])
        if stop_required(recipe):
            record['take_stop'] = read_stop(path)
            if record['take_stop']['stop_reason'] != 'eos':
                return {**record, 'passes': False, 'reject': 'synthesis stopped at max_tokens without EOS'}
        audio, rate = sf.read(path, dtype='float32')
        record['raw_seconds'] = round(len(audio) / rate, 3)
        if record['raw_seconds'] > MAX_RAW_SECONDS:
            return {**record, 'passes': False, 'reject': f'raw take longer than {MAX_RAW_SECONDS} s'}
        if job['language'] == 'zh':
            return {**record, **self.chinese(job, recipe, audio, rate, out_dir)}
        result = self.english(job, recipe, vowel_judge, audio, rate, out_dir)
        return {**record, 'passes': False, **result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jobs', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--asr-model', type=Path, required=True)
    parser.add_argument('--phoneme-model', type=Path, required=True)
    parser.add_argument('--ffmpeg', required=True)
    parser.add_argument('--voice-profile', type=Path, default=ROOT / 'voices/uploaded-teacher-20261207/profile.json')
    args = parser.parse_args()
    jobs = json.loads(args.jobs.read_text())
    judge = Judge(args.asr_model, args.phoneme_model, args.ffmpeg, json.loads(args.voice_profile.read_text()))
    results = []
    for job in jobs:
        record = judge(job, args.output.parent)
        results.append(record)
        write_json(args.output, results)
        print(json.dumps({k: record.get(k) for k in ['id', 'passes', 'margin_nats', 'reject']}, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
