#!/usr/bin/env python3
"""Transcribe cloned lesson clips and suggest English extraction intervals."""

import argparse
import json
from pathlib import Path
import re

from asr_rules import WhisperScorer, compound_check, homophone_check, pinyin_matches, spelling_matches, split_compound, word_spans
from generate_cloned_audio import ROOT, write_json, sha
from clip_processing import stop_required
from lesson_inputs import check_raw_words, load_lesson, load_manifest, load_recipe, raw_source, review_rules, take_stop



def whisper_words(model, samples, rate, language):
    import numpy as np

    x = np.interp(np.arange(round(len(samples) * 16000 / rate)) / 16000, np.arange(len(samples)) / rate, samples).astype('float32')
    segments, _ = model.transcribe(x, language=language, beam_size=3, word_timestamps=True,
                                   vad_filter=False, condition_on_previous_text=False)
    return [{'word': w.word, 'start': w.start, 'end': w.end} for s in segments for w in (s.words or [])]


def chinese_boundary(phonemes, whisper, manifest, recipe, raw_dir, word, clip):
    """A trimmed Chinese take must be cut in silence, as English takes are."""
    import soundfile as sf
    from clip_quality import energy_boundary
    from lesson_inputs import raw_take

    samples, rate = sf.read(raw_take(manifest, recipe, raw_dir, word, 'zh', clip), dtype='float32')
    processing = json.loads((ROOT / recipe['voice_profile']).read_text())['processing']
    return energy_boundary(phonemes, samples, rate, clip['word_interval'], None, processing,
                           transcribe=lambda x, r: whisper_words(whisper, x, r, 'zh'))

def suggested_trim(words, word, audio, rate, duration):
    """The last occurrence of word, cut at the quiet gap nearest its first Whisper timestamp; None when it is not heard."""
    import numpy as np

    matches = word_spans(words, word)
    if not matches:
        return None
    i, j = matches[-1]
    start = words[i]['start']
    end = words[j]['end']
    previous_end = words[i - 1]['end'] if i else 0
    frame = max(1, round(rate * .01))
    rms = np.sqrt(np.mean(audio[:len(audio) // frame * frame].reshape(-1, frame) ** 2, axis=1))
    quiet = rms < .001
    gaps = []
    begin = None
    for n, silent in enumerate(list(quiet) + [False]):
        if silent and begin is None:
            begin = n
        if not silent and begin is not None:
            a, b = begin * .01, n * .01
            if b - a >= .12 and a >= previous_end - .15 and b <= end - .15:
                gaps.append((a + b) / 2)
            begin = None
    if gaps:
        start = min(gaps, key=lambda mid: abs(mid - start))
    return [round(start, 6), round(duration, 6)]


def tokens(text):
    return re.findall(r'[a-z]+', text.lower())


def gate_a_spelling(clips):
    """A word passed by gate A on any English clip needs Whisper's exact spelling on every English clip."""
    failed = False
    english = [c for c in clips if c['language'] == 'en']
    for word in {c['word'] for c in english}:
        own = [c for c in english if c['word'] == word]
        if any(str(c.get('phoneme_pass_by')).startswith('gate_a:') for c in own) and not all(c['spelling_matches'] for c in own):
            for c in own:
                c['matches'] = False
                c['gate_a_spelling'] = 'gate A needs Whisper to spell the word exactly at both speeds'
            failed = True
    return failed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--book', type=int, choices=[1, 2], default=2)
    parser.add_argument('--lesson', type=int, required=True)
    parser.add_argument('--mode', choices=['raw', 'final'], required=True)
    parser.add_argument('--raw-dir', type=Path)
    parser.add_argument('--public-dir', type=Path, default=ROOT / 'public')
    parser.add_argument('--language', choices=['en', 'zh', 'all'], default='all')
    parser.add_argument('--english-kind', choices=['slow', 'normal', 'both'], default='both')
    parser.add_argument('--only', help='Review a single vocabulary item')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--asr-model', default='small')
    parser.add_argument('--offline', action='store_true')
    parser.add_argument('--cpu-threads', type=int, help='Defaults to 4 under review_rules 2, otherwise 1')
    parser.add_argument('--recipe', type=Path, help='Defaults to the lesson voice recipe (final mode)')
    parser.add_argument('--phoneme-model-dir', type=Path, help='Required when a final English clip is not spelled exactly')
    parser.add_argument('--source-raw-dir', type=Path, help='Raw takes of the final clips; defaults to the recipe raw_archive')
    args = parser.parse_args()
    import numpy as np
    import soundfile as sf
    from faster_whisper import WhisperModel

    if args.mode == 'raw':
        if not args.raw_dir:
            parser.error('--raw-dir is required for raw review')
        manifest = json.loads((args.raw_dir / 'raw-generation.json').read_text())
        check_raw_words(manifest, args.book, args.lesson)
        requests = [{**r, 'path': args.raw_dir / r['file'], 'expected': r['text']} for r in manifest['requests']]
    else:
        lesson = load_lesson(args.public_dir, args.book, args.lesson)
        manifest = load_manifest(args.public_dir, args.book, args.lesson)
        recipe = load_recipe(args.book, args.lesson, lesson['voices']['english'], args.recipe)
        rules = review_rules(recipe)
        if args.only and args.only not in {w['word'] for w in lesson['words']}:
            raise SystemExit(f'--only {args.only!r} is not a word of book {args.book} lesson {args.lesson}')
        records = {r['file']: r for r in manifest['clips']}
        same_raw = {w['word']: records[w['audio']['slow']]['raw_sha256'] == records[w['audio']['normal']]['raw_sha256']
                    for w in lesson['words']}
        kinds = [('slow', 'en'), ('normal', 'en'), ('meaning', 'zh')]
        kinds = [(kind, lang) for kind, lang in kinds
                 if lang == 'zh' or args.english_kind in ['both', kind]]
        requests = [{'word': w['word'], 'kind': kind, 'file': w['audio'][kind], 'path': args.public_dir / w['audio'][kind],
                     'language': lang, 'expected': records[w['audio'][kind]]['text']}
                    for w in lesson['words'] for kind, lang in kinds]
    requests = [r for r in requests if (not args.only or r['word'] == args.only)
                and (args.language == 'all' or r['language'] == args.language)]
    if not requests:
        raise SystemExit('No matching recordings')
    threads = args.cpu_threads or (4 if args.mode == 'final' and rules == 2 else 1)
    model = WhisperModel(args.asr_model, device='cpu', compute_type='int8', cpu_threads=threads,
                         download_root=str(Path.home() / '.cache/read-alone/whisper'), local_files_only=args.offline)
    phonemes = scorer = vowel_judge = None
    report = {'book': args.book, 'lesson': args.lesson, 'mode': args.mode,
              **({'review_rules': rules} if args.mode == 'final' else {}), 'cpu_threads': threads,
              'method': f'faster-whisper-{args.asr_model}',
              'interval_status': 'suggestions_require_boundary_review', 'clips': [], 'suggested_trims': {}}
    failed = False
    for request in requests:
        audio, rate = sf.read(request['path'], dtype='float32')
        if audio.ndim != 1:
            raise RuntimeError('Expected a mono WAV')
        duration = len(audio) / rate
        x = np.interp(np.arange(round(len(audio) * 16000 / rate)) / 16000,
                      np.arange(len(audio)) / rate, audio).astype('float32')
        segments, _ = model.transcribe(x, language=request['language'], beam_size=3, word_timestamps=True,
                                      vad_filter=False, condition_on_previous_text=False)
        segments = list(segments)
        text = ' '.join(s.text.strip() for s in segments)
        words = [{'word': w.word, 'start': w.start, 'end': w.end, 'probability': w.probability}
                 for s in segments for w in (s.words or [])]
        record = {'file': request['file'], 'word': request['word'], 'language': request['language'],
                  'expected': request['expected'], 'recognized': text, 'word_timestamps': words,
                  'sha256': sha(request['path']), 'duration_seconds': duration}
        if 'kind' in request:
            record['kind'] = request['kind']
        if request['language'] == 'zh':
            same, want, got = pinyin_matches(request['expected'], text)
            record['pinyin'] = {'expected': want, 'recognized': got, 'matches': same}
            if args.mode == 'final' and rules == 2:
                record['matches'] = same
                if stop_required(recipe):
                    record['take_stop'] = take_stop(manifest, recipe, args.source_raw_dir, request['word'], 'zh', records[request['file']])
                    record['matches'] = same and record['take_stop']['stop_reason'] == 'eos'
                if recipe['book'] == 1:
                    from clip_quality import non_speech_check
                    from phoneme_ctc import PhonemeModel
                    if args.phoneme_model_dir is None:
                        raise SystemExit('Final review of book 1 Chinese clips needs --phoneme-model-dir')
                    if phonemes is None:
                        phonemes, scorer = PhonemeModel(args.phoneme_model_dir), WhisperScorer(model)
                    record['non_speech'] = non_speech_check(phonemes, None, audio, rate, words=words)
                    record['matches'] = record['matches'] and record['non_speech']['passes']
                    zh_trim = recipe.get('chinese_trims', {}).get(request['word'])
                    if zh_trim != records[request['file']]['word_interval']:
                        raise SystemExit(f'{request["file"]} was cut at {records[request["file"]]["word_interval"]}, '
                                         f'the recipe chinese_trims says {zh_trim}')
                    if zh_trim:
                        record['energy_boundary'] = chinese_boundary(phonemes, model, manifest, recipe, args.source_raw_dir,
                                                                     request['word'], records[request['file']])
                        record['matches'] = record['matches'] and record['energy_boundary']['passes']
                failed |= not record['matches']
        elif args.mode == 'final':
            if rules == 2:
                record['matches'] = record['spelling_matches'] = spelling_matches(text, request['word'])
            else:
                record['matches'] = tokens(text) == tokens(request['word'])
            if rules == 2:
                if args.phoneme_model_dir is None:
                    raise SystemExit('Final review with review_rules 2 needs --phoneme-model-dir')
                from phoneme_ctc import PhonemeModel, word_targets
                from vowel_acoustics import VowelJudge
                if phonemes is None:
                    phonemes, scorer = PhonemeModel(args.phoneme_model_dir), WhisperScorer(model)
                if vowel_judge is None:
                    vowel_judge = VowelJudge(phonemes, recipe, ROOT)
                if request['word'] not in recipe.get('phoneme_targets', {}):
                    raise SystemExit(f'Recipe has no phoneme_targets for {request["word"]}')
                logp = phonemes.log_probs(audio, rate)
                expected, confusable = word_targets(recipe, request['word'], same_raw[request['word']])
                source = raw_source(manifest, recipe, args.source_raw_dir, request['word'], records[request['file']])
                ctc = vowel_judge(request['word'], logp, audio, rate, records[request['file']]['speed'], expected, confusable, source)
                record['phoneme_pass_by'] = ctc['phoneme_pass_by']
            if not record['matches'] and rules == 2:
                homophones = recipe.get('asr_homophones', {}).get(request['word'])
                if split_compound(text, request['word']):
                    record['rule'] = compound_check(request['word'], text, words, audio, rate, phonemes, logp, expected)
                elif homophones:
                    record['rule'] = homophone_check(homophones, request['word'], text, scorer, scorer.encode_audio(x), ctc,
                                                     json.loads((ROOT / 'words/nce_words.json').read_text()))
                else:
                    record['rule'] = {'rule': 'none', 'passes': False}
                record['matches'] = record['rule']['passes']
            failed |= not record['matches']
        elif tokens(request['expected']) == tokens(request['word']):
            report['suggested_trims'][request['word']] = [0, round(duration, 6)]
        else:
            trim = suggested_trim(words, request['word'], audio, rate, duration)
            if trim:
                report['suggested_trims'][request['word']] = trim
            else:
                record['target_found'] = False
        report['clips'].append(record)
        print(json.dumps({k: v for k, v in record.items() if k != 'word_timestamps'}, ensure_ascii=False), flush=True)
    if args.mode == 'final' and rules == 2:
        failed |= gate_a_spelling(report['clips'])
    write_json(args.output, report)
    if failed:
        raise SystemExit('Final review failed: English recognition or Chinese pinyin differs; inspect before publishing')


if __name__ == '__main__':
    main()
