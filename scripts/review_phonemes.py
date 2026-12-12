#!/usr/bin/env python3
"""Score both English speeds against each word's expected and confusable phone sequences."""

import argparse
import json
from pathlib import Path

from generate_cloned_audio import ROOT, sha, write_json
from clip_processing import stop_required
from lesson_inputs import check_raw_words, load_lesson, load_manifest, load_recipe, raw_source, review_rules, take_stop
from phoneme_ctc import MARGIN_NATS, MODEL, PhonemeModel, word_targets
from clip_quality import non_speech_check
from vowel_acoustics import VowelJudge


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model-dir', required=True, type=Path)
    parser.add_argument('--book', type=int, choices=[1, 2], default=2)
    parser.add_argument('--lesson', required=True, type=int)
    parser.add_argument('--raw-dir', type=Path, help='Review original English clips instead of final files')
    parser.add_argument('--public-dir', type=Path, default=ROOT / 'public')
    parser.add_argument('--recipe', type=Path, help='Defaults to the lesson voice recipe')
    parser.add_argument('--source-raw-dir', type=Path, help='Raw takes of the final clips; defaults to the recipe raw_archive')
    parser.add_argument('--only', nargs='+')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    import soundfile as sf

    model = PhonemeModel(args.model_dir)
    recipe = None
    if args.raw_dir:
        manifest = json.loads((args.raw_dir / 'raw-generation.json').read_text())
        check_raw_words(manifest, args.book, args.lesson)
        requests = [(r['word'], 'raw', args.raw_dir / r['file'])
                    for r in manifest['requests'] if r['language'] == 'en']
    else:
        lesson = load_lesson(args.public_dir, args.book, args.lesson)
        manifest = load_manifest(args.public_dir, args.book, args.lesson)
        recipe = load_recipe(args.book, args.lesson, lesson['voices']['english'], args.recipe)
        raw_by_file = {c['file']: c['raw_sha256'] for c in manifest['clips']}
        clips = {c['file']: c for c in manifest['clips']}
        sources = {(w['word'], kind): raw_source(manifest, recipe, args.source_raw_dir, w['word'], clips[w['audio'][kind]])
                   for w in lesson['words'] for kind in ['slow', 'normal']}
        files = {(w['word'], kind): w['audio'][kind] for w in lesson['words'] for kind in ['slow', 'normal']}
        speed_by_file = {c['file']: c['speed'] for c in manifest['clips']}
        requests = [(w['word'], kind, args.public_dir / w['audio'][kind])
                    for w in lesson['words'] for kind in ['slow', 'normal']]
        speeds = {(w['word'], kind): speed_by_file[w['audio'][kind]] for w in lesson['words'] for kind in ['slow', 'normal']}
        same_raw = {w['word']: raw_by_file[w['audio']['slow']] == raw_by_file[w['audio']['normal']] for w in lesson['words']}
        if review_rules(recipe) == 1:
            recipe = None
    if args.only:
        unknown = sorted(set(args.only) - {word for word, _, _ in requests})
        if unknown:
            raise SystemExit(f'--only names words without English clips in book {args.book} lesson {args.lesson}: {unknown}')
        requests = [r for r in requests if r[0] in args.only]
    report = {'book': args.book, 'lesson': args.lesson, 'model': MODEL,
              'status': 'judged' if recipe else 'acoustic_evidence_requires_review',
              'margin_nats_required': MARGIN_NATS, 'clips': []}
    failed = []
    vowel_judge = VowelJudge(model, recipe, ROOT) if recipe else None
    for word, kind, path in requests:
        data, rate = sf.read(path, dtype='float32')
        logp = model.log_probs(data, rate)
        phones = model.greedy(logp)
        record = {'word': word, 'kind': kind, 'file': path.name, 'sha256': sha(path),
                  'ipa': ' '.join(p['phone'] for p in phones), 'phones': phones}
        if recipe:
            expected, confusable = word_targets(recipe, word, same_raw[word])
            record.update(vowel_judge(word, logp, data, rate, speeds[(word, kind)], expected, confusable, sources[(word, kind)]))
            if stop_required(recipe):
                record['take_stop'] = take_stop(manifest, recipe, args.source_raw_dir, word, 'en', clips[files[(word, kind)]])
                if record['take_stop']['stop_reason'] != 'eos':
                    record['passes'] = False
            record['non_speech'] = non_speech_check(model, logp, data, rate, record['judgment']['best_expected'])
            if not record['non_speech']['passes']:
                record['passes'] = False
            if not record['passes']:
                failed.append(f'{word} {kind}')
        report['clips'].append(record)
        summary = {k: record[k] for k in ['word', 'kind', 'ipa']}
        if 'judgment' in record:
            summary.update({k: record['judgment'][k] for k in ['best_expected', 'best_confusable', 'margin_nats']})
            summary['passes'] = record['passes']
            summary['non_speech_passes'] = record['non_speech']['passes']
            summary['integrity'] = record['integrity']
            if 'take_stop' in record:
                summary['take_stop'] = record['take_stop']['stop_reason']
            if 'vowel_rule' in record:
                summary['vowel_rule'] = {k: v for k, v in record['vowel_rule'].items() if k != 'ctc_without_replaced'}
        print(json.dumps(summary, ensure_ascii=False), flush=True)
    write_json(args.output, report)
    if failed:
        raise SystemExit(f'Phoneme or non-speech check failed (margin below {MARGIN_NATS} nat, or energy outside speech): ' + ', '.join(failed))


if __name__ == '__main__':
    main()
