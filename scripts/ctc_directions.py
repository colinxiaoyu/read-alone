#!/usr/bin/env python3
"""Per confusion direction, how often a correctly read reference word's expected sequence leads the confusable
that the direction makes of it by at least MARGIN_NATS (normal-speed clip, one per word)."""

import argparse
import json
from pathlib import Path

import batch_recipe
from acoustic_calibration import VOWEL_PHONES
from asr_rules import normalize_spelling
from phoneme_ctc import MARGIN_NATS, MODEL, PhonemeModel

ROOT = Path(__file__).resolve().parents[1]
VOICE = ROOT / f'voices/{batch_recipe.VOICE_ID}'
EVALUATION = VOICE / 'calibration/ctc-direction-evaluation.json'
WORDS = VOICE / 'calibration/direction-words.json'
SYNTH = VOICE / 'calibration/direction-synth.json'
SEED_BASE = 950_000_000
MIN_SAMPLES = 20
MIN_ACCURACY = .95
BOOK2_LESSONS = range(61, 71)
MAX_TAKES = 2
NOT_REFERENCES = {'new': 'the book 1 word whose reading the split of uː→i(ː) fronting by the phone before was made to judge'}


INITIAL = None
CORONAL_OR_J = {'t', 'd', 'n', 's', 'z', 'l', 'θ', 'ð', 'ʃ', 'ʒ', 'tʃ', 'dʒ', 'j'}
OTHER_CONSONANT_OR_INITIAL = {'p', 'b', 'm', 'f', 'v', 'k', 'ɡ', 'h', 'w', INITIAL}


def _swap(source, targets, stressed_only, after=None, not_after=()):
    """after / not_after: sets of the phone before, INITIAL standing for the start of the sequence."""
    def edits(phones, stressed):
        def before(i):
            return phones[i - 1] if i else INITIAL
        return [(i, i + 1, [t]) for i, p in enumerate(phones) if p == source and (i in stressed or not stressed_only)
                and (after is None or before(i) in after) and before(i) not in not_after
                for t in targets]
    return edits


def _final_vowel_dropped(phones, stressed):
    rest = phones[:-1]
    return [(len(rest), len(phones), [])] if rest and phones[-1] in VOWEL_PHONES and not any(p in VOWEL_PHONES for p in rest) else []


def _initial_weak_to_ei(phones, stressed):
    return [(0, 1, ['eɪ'])] if phones[0] == 'ɪ' and 0 not in stressed else []


def _j_after_k_dropped(phones, stressed):
    return [(i, i + 1, []) for i in range(1, len(phones)) if phones[i] == 'j' and phones[i - 1] in ('k', 'ɡ')]


def _initial_d_to_t(phones, stressed):
    return [(0, 1, ['t'])] if phones[0] == 'd' else []


DIRECTIONS = {
    'stressed ʊ→oʊ': _swap('ʊ', ['oʊ'], True),
    'stressed ʊ→ʌ': _swap('ʊ', ['ʌ'], True),
    'stressed ʊ→uː': _swap('ʊ', ['uː'], True),
    'final vowel dropped, consonants left': _final_vowel_dropped,
    'unstressed initial ɪ→eɪ': _initial_weak_to_ei,
    'stressed æ→ɛ': _swap('æ', ['ɛ'], True),
    'j after k or ɡ dropped': _j_after_k_dropped,
    'stressed ɔː→ɑː': _swap('ɔː', ['ɑː'], True),
    'initial d→t': _initial_d_to_t,
    'stressed uː→i(ː) after a coronal or j': _swap('uː', ['i', 'iː'], True, after=CORONAL_OR_J),
    'stressed uː→i(ː) after p b m f v k ɡ h w or initially': _swap('uː', ['i', 'iː'], True, after=OTHER_CONSONANT_OR_INITIAL),
    'stressed uː→i(ː) after any other phone': _swap('uː', ['i', 'iː'], True,
                                                   not_after=CORONAL_OR_J | OTHER_CONSONANT_OR_INITIAL),
    'stressed ɪ→i (short token)': _swap('ɪ', ['i'], True),
}
# Gate A drops only the forms these directions make, not their other length forms (ɪ→i must leave iː to CTC).
NO_LENGTH_FORMS = {'stressed ɪ→i (short token)'}


def _apply(phones, edits):
    phones = list(phones)
    for start, end, replacement in sorted(edits, key=lambda e: -e[0]):
        phones[start:end] = replacement
    return phones


def _kept(candidate, expected, stress, final_r):
    return candidate not in expected and not any(batch_recipe.neutralized(candidate, e, stress[e], final_r) for e in expected)


def direction_confusables(name, expected, stress, final_r):
    """Sequences the direction makes of any expected sequence, minus expected ones and ones neutralized against them."""
    made = []
    for sequence in expected:
        phones = sequence.split()
        for edit in DIRECTIONS[name](phones, set(stress[sequence])):
            candidate = ' '.join(_apply(phones, [edit]))
            if candidate not in made and _kept(candidate, expected, stress, final_r):
                made.append(candidate)
    return made


def _after(edit, other):
    """edit and the stressed indices as they stand once the non-overlapping other edit has been applied."""
    shift = len(other[2]) - (other[1] - other[0]) if other[0] < edit[0] else 0
    return (edit[0] + shift, edit[1] + shift, edit[2])


def _stress_after(stressed, other):
    start, end, replacement = other
    return {i if i < start else i + len(replacement) - (end - start) for i in stressed if not start <= i < end}


def direction_combinations(expected, stress, final_r):
    """{sequence: [(direction, direction), ...]}: two different directions applied together at separate phones, each
    judged in the context the other leaves (k j uː → k iː is j deletion with uː→iː after k, not after j)."""
    made = {}
    names = list(DIRECTIONS)
    for sequence in expected:
        phones = sequence.split()
        stressed = set(stress[sequence])
        for first in names:
            for a in DIRECTIONS[first](phones, stressed):
                start, end, replacement = a
                delta = len(replacement) - (end - start)
                after_a = _apply(phones, [a])
                for second in names:
                    if second == first:
                        continue
                    for b in DIRECTIONS[second](after_a, _stress_after(stressed, a)):
                        if b[0] < start + len(replacement) and start < b[1]:
                            continue
                        original = b if b[1] <= start else (b[0] - delta, b[1] - delta, b[2])
                        if _after(a, original) not in DIRECTIONS[first](_apply(phones, [original]), _stress_after(stressed, original)):
                            continue
                        pair = tuple(sorted((first, second), key=names.index))
                        candidate = ' '.join(_apply(after_a, [b]))
                        if _kept(candidate, expected, stress, final_r) and pair not in made.get(candidate, []):
                            made.setdefault(candidate, []).append(pair)
    return made


def accuracy(samples):
    """samples: [(word, lead)] → count, share leading by ≥ MARGIN_NATS, conclusion."""
    n = len(samples)
    share = sum(lead >= MARGIN_NATS for _, lead in samples) / n if n else None
    if n < MIN_SAMPLES:
        conclusion = 'insufficient_samples'
    else:
        conclusion = 'ctc_valid' if share >= MIN_ACCURACY else 'ctc_invalid'
    return {'samples': n, 'accuracy': share, 'conclusion': conclusion}


def direction_targets(word, phonetic, source):
    return batch_recipe.phoneme_targets({'word': word, 'phonetic': phonetic}, [], source)


SOURCES = ('book1_final', 'book2_published', 'direction_synth')


def exempted_directions(record, expected, stress, final_r):
    """Directions whose confusables gate A dropped from the clip's judgment, alone or in a pair."""
    dropped = set(record['vowel_rule']['dropped_confusable'])
    found = {name for name in DIRECTIONS if any(c in dropped for c in direction_confusables(name, expected, stress, final_r))}
    for c, pairs in direction_combinations(expected, stress, final_r).items():
        if c in dropped:
            found.update(name for pair in pairs for name in pair)
    return sorted(found)


def references(with_synth=True):
    """One normal-speed clip per word, keyed by normalized spelling, taken from the first source in SOURCES that has the
    word: published book 1 lessons whose final checks pass on their current recipe, book 2 lessons 61–70 words spelled
    exactly by Whisper at both speeds, then the synthesized direction references. A book 1 clip that passed by a vowel
    rule or an acoustic contrast is no reference, and one that passed by gate A is no reference for the directions gate A
    dropped. Returns the tokens, the skipped words, the book 1 lessons, the clips set aside because an earlier source
    already had the word, and the exclusions."""
    from lesson_inputs import book1_recipe_evidence, final_checks_current, final_phoneme_records
    from voice_prompt import sha256

    index, skipped, shadowed, book1, excluded = {}, [], [], [], []

    def add(token, source):
        key = normalize_spelling(token['word'])
        if key in NOT_REFERENCES:
            excluded.append({'lesson': token['lesson'], 'word': token['word'], 'reason': NOT_REFERENCES[key], 'directions': 'all'})
            return
        if key in index:
            shadowed.append({'word': token['word'], 'lesson': token['lesson'], 'source': source,
                             'kept': {k: index[key][k] for k in ['lesson', 'source']}})
            return
        index[key] = {**token, 'source': source}

    for path in sorted((ROOT / 'public/data/book1').glob('lesson-*.json'), key=lambda p: int(p.stem.split('-')[1])):
        data = json.loads(path.read_text())
        name = f'book1-{data["lesson"]}'
        summary = VOICE / f'lessons/{name}/review-summary.json'
        recipe_path = VOICE / f'recipes/{name}.json'
        if data['voices']['english'] != VOICE.name:
            continue
        if not final_checks_current(json.loads(summary.read_text()), recipe_path):
            excluded.append({'lesson': name, 'reason': 'final checks did not pass on the current recipe'})
            continue
        book1.append(name)
        recipe = json.loads(recipe_path.read_text())
        records = final_phoneme_records(1, data['lesson'])
        for word in data['words']:
            if normalize_spelling(word['word']) in NOT_REFERENCES:
                excluded.append({'lesson': name, 'word': word['word'], 'reason': NOT_REFERENCES[normalize_spelling(word['word'])],
                                 'directions': 'all'})
                continue
            targets = recipe['phoneme_targets'][word['word']]
            file = Path('public') / word['audio']['normal']
            record = records[(word['word'], 'normal')]
            passed_by = record['phoneme_pass_by']
            token = {'word': word['word'], 'lesson': name, 'file': str(file), 'sha256': sha256(ROOT / file), **book1_recipe_evidence(name),
                     'expected': targets['expected'], 'stress': targets['expected_stress'], 'basis': 'recipe phoneme_targets'}
            if passed_by is None or not record['passes']:
                raise SystemExit(f'{name} {word["word"]} normal did not pass its final phoneme check')
            if passed_by.startswith(('vowel_rule:', 'acoustic:')):
                excluded.append({'lesson': name, 'word': word['word'], 'passed_by': passed_by, 'directions': 'all'})
                continue
            if passed_by.startswith('gate_a:'):
                token['excluded_directions'] = exempted_directions(record, targets['expected'], targets['expected_stress'],
                                                                   batch_recipe._final_r(word['word']))
                excluded.append({'lesson': name, 'word': word['word'], 'passed_by': passed_by,
                                 'directions': token['excluded_directions']})
            add(token, SOURCES[0])
    entries = batch_recipe.book_entries(2)
    for lesson in BOOK2_LESSONS:
        lesson_path = ROOT / f'public/data/book2/lesson-{lesson}.json'
        if not lesson_path.exists():
            continue
        data = json.loads(lesson_path.read_text())
        review = json.loads((VOICE / f'lessons/book2-{lesson}/raw/review-final.json').read_text())
        clips = {}
        for clip in review['clips']:
            if clip['language'] != 'en':
                continue
            if sha256(ROOT / 'public' / clip['file']) != clip['sha256']:
                raise SystemExit(f'book2-{lesson} review-final.json describes {clip["file"]} before its current audio')
            clips.setdefault(clip['word'], {})[clip['kind']] = normalize_spelling(clip['recognized']) == normalize_spelling(clip['word'])
        for word in data['words']:
            if clips.get(word['word'], {}) != {'slow': True, 'normal': True}:
                skipped.append([f'book2-{lesson}', word['word'], 'not spelled exactly at both speeds'])
                continue
            entry = next(e for e in entries if e['word'] == word['word'] and e['lesson_seq'] == lesson)
            try:
                targets = batch_recipe.phoneme_targets(entry, entries)
            except batch_recipe.Unconvertible as error:
                skipped.append([f'book2-{lesson}', word['word'], f'unconvertible: {error}'])
                continue
            file = Path('public') / word['audio']['normal']
            add({'word': word['word'], 'lesson': f'book2-{lesson}', 'file': str(file), 'sha256': sha256(ROOT / file),
                 'expected': targets['expected'], 'stress': targets['expected_stress'], 'basis': 'word list'}, SOURCES[1])
    if with_synth and SYNTH.exists():
        for token in json.loads(SYNTH.read_text())['tokens']:
            if sha256(ROOT / token['file']) != token['sha256']:
                raise SystemExit(f'Direction reference clip checksum differs: {token["file"]}')
            targets = direction_targets(token['word'], token['phonetic'], token['source'])
            add({'word': token['word'], 'lesson': 'direction-synth', 'file': token['file'], 'sha256': token['sha256'],
                 'expected': targets['expected'], 'stress': targets['expected_stress'], 'basis': token['source']}, SOURCES[2])
    return list(index.values()), skipped, book1, shadowed, excluded


def evaluate(model, tokens):
    import soundfile as sf
    from evaluate_phoneme_models import spell

    words = [normalize_spelling(t['word']) for t in tokens]
    repeated = sorted({w for w in words if words.count(w) > 1})
    if repeated:
        raise SystemExit(f'Direction references repeat words: {repeated}')
    result = {name: {'words': [], 'misses': [], 'excluded': []} for name in DIRECTIONS}
    for token in tokens:
        made = {name: direction_confusables(name, token['expected'], token['stress'], batch_recipe._final_r(token['word']))
                for name in DIRECTIONS}
        if not any(made.values()):
            continue
        samples, rate = sf.read(ROOT / token['file'], dtype='float32')
        logp = model.log_probs(samples, rate)
        own = max(model.score(logp, spell(model, e.split())) for e in token['expected'])
        for name, confusables in made.items():
            if not confusables:
                continue
            if name in token.get('excluded_directions', []):
                result[name]['excluded'].append([token['lesson'], token['word'], 'passed by gate A dropping this direction'])
                continue
            scores = {c: model.score(logp, spell(model, c.split())) for c in confusables}
            worst = max(scores, key=scores.get)
            lead = own - scores[worst]
            result[name]['words'].append([token['lesson'], token['word'], lead])
            if lead < MARGIN_NATS:
                result[name]['misses'].append([token['lesson'], token['word'], worst, round(lead, 3)])
    for name, entry in result.items():
        entry.update(accuracy([(w, lead) for _, w, lead in entry['words']]))
        origins = {}
        for lesson, _, _ in entry['words']:
            key = 'direction-synth' if lesson == 'direction-synth' else lesson.split('-')[0]
            origins[key] = origins.get(key, 0) + 1
        entry['origins'] = origins
    return result


def accepted(result):
    """Spelled exactly by Whisper and clean outside speech at both speeds, and any declared vowel rule passes; the CTC
    margin plays no part, so the evaluation is not filtered by the measure it evaluates."""
    speeds = [result.get(kind) for kind in ['slow', 'normal']]
    return bool(not result.get('reject') and all(s and s['spelling_matches'] and s['non_speech']['passes']
                                                 and s.get('vowel_rule', {}).get('passes', True) for s in speeds))


def synth(args):
    import shutil
    import tempfile

    from acoustic_calibration import atomic_write_json
    from clip_processing import stop_path
    from batch_lesson_audio import TOOLS, Tools, calibration_lock, check_work_root, judge_jobs, sha, slug, synthesize_jobs, write_json
    from build_acoustic_calibration import export_normal

    if not 0 < args.seeds <= MAX_TAKES or not 0 < args.max_takes <= MAX_TAKES:
        raise SystemExit(f'--seeds and --max-takes must be 1 to {MAX_TAKES}, the takes allowed per word')
    work_root = check_work_root(args.work_root)
    calibration_lock(work_root, 'ctc_directions synth')
    tools = Tools(TOOLS)
    words = json.loads(WORDS.read_text())['words']
    published = {normalize_spelling(t['word']) for t in references(with_synth=False)[0]}
    covered = sorted(w for w in words if normalize_spelling(w) in published)
    previous = json.loads(SYNTH.read_text()) if SYNTH.exists() else {'tokens': [], 'not_kept': {}}
    kept = {t['word']: t for t in previous['tokens']}
    tried = {w: list(t) for w, t in previous['not_kept'].items()}
    order = list(words)
    work = Path(tempfile.mkdtemp(prefix='directions-', dir=work_root))
    log = work / 'directions.log'
    recipe_path = work / 'recipe.json'
    recipe = {'book': 0, 'lesson': 0, 'voice_id': VOICE.name, 'review_rules': 2, 'acoustic_calibration': False,
              'phoneme_targets': {}}
    for word, item in words.items():
        targets = direction_targets(word, item['phonetic'], item['source'])
        targets.pop('source')
        recipe['phoneme_targets'][word] = targets
    write_json(recipe_path, recipe)
    used = [t['seed'] for t in previous['tokens']] + [t['seed'] for tries in previous['not_kept'].values() for t in tries]
    first = max((seed - SEED_BASE) % 10000 // 100 for seed in used) + 1 if used else 0
    for round_number in range(first, first + args.rounds):
        jobs = []
        for word in words:
            remaining = args.max_takes - len(tried.get(word, []))
            if word in kept or word in covered or remaining <= 0:
                continue
            for k in range(min(args.seeds, remaining)):
                cid = f'{slug(word)}-r{round_number}-s{k}'
                jobs.append({'id': cid, 'book': 0, 'lesson': 0, 'word': word, 'language': 'en', 'text': f'{word[0].upper() + word[1:]}.',
                             'take': 'whole', 'seed': SEED_BASE + order.index(word) * 10000 + round_number * 100 + k,
                             'file': str(work / f'{cid}.wav'), 'recipe': str(recipe_path)})
        if not jobs:
            break
        synthesize_jobs(tools, jobs, work, log)
        judge_jobs(tools, jobs, work, log)
        for job in jobs:
            result = job['result']
            summary = {k: job[k] for k in ['id', 'text', 'seed']} | {
                'reject': result.get('reject'), 'margin_nats': result.get('margin_nats'),
                **{kind: {'recognized': result[kind]['recognized'], 'spelling_matches': result[kind]['spelling_matches'],
                          'non_speech_passes': result[kind]['non_speech']['passes']} for kind in ['slow', 'normal'] if kind in result}}
            if job['word'] in kept or not accepted(result):
                tried.setdefault(job['word'], []).append(summary)
                continue
            raw = VOICE / f'calibration/direction-raw/{slug(job["word"])}.wav'
            clip = VOICE / f'calibration/direction-clips/{slug(job["word"])}-normal.wav'
            raw.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(job['file'], raw)
            shutil.copyfile(stop_path(job['file']), stop_path(raw))
            export_normal(raw, None, clip, tools)
            item = words[job['word']]
            kept[job['word']] = {'word': job['word'], 'phonetic': item['phonetic'], 'source': item['source'],
                                 'directions': item['directions'], **summary, 'raw': str(raw.relative_to(ROOT)), 'raw_sha256': sha(raw),
                                 'file': str(clip.relative_to(ROOT)), 'sha256': sha(clip)}
            tried.pop(job['word'], None)
    atomic_write_json(SYNTH, {'voice': VOICE.name, 'profile_sha256': sha(VOICE / 'profile.json'),
                              'accepted_by': 'Whisper spelling exact and no energy outside speech at both speeds, declared vowel rules pass; '
                                             'the first accepted seed is kept, the CTC margin is not consulted',
                              'tokens': [kept[w] for w in words if w in kept],
                              'not_kept': {w: tried[w] for w in words if w not in kept and w in tried}})
    shutil.rmtree(work)
    print(json.dumps({'kept': len(kept), 'not_kept': sorted(w for w in words if w not in kept and w not in covered),
                      'covered_by_published': covered}, ensure_ascii=False))


def evaluate_main(args):
    from acoustic_calibration import atomic_write_json
    from voice_prompt import sha256

    from batch_lesson_audio import calibration_lock, check_work_root

    files = {n: sha256(args.model_dir / n) for n in ['phonemes.onnx', 'vocab.json']}
    if files != MODEL['sha256']:
        raise SystemExit(f'{args.model_dir} is not the pinned phoneme model')
    calibration_lock(check_work_root(args.work_root), 'ctc_directions evaluate')
    tokens, skipped, book1, shadowed, excluded = references()
    composition = {}
    for t in tokens:
        composition[t['lesson']] = composition.get(t['lesson'], 0) + 1
    report = {'model': MODEL, 'margin_nats': MARGIN_NATS, 'min_samples': MIN_SAMPLES, 'min_accuracy': MIN_ACCURACY,
              'references': 'normal-speed clips, one per word: published book 1 lessons whose final checks pass (book1-N), '
                            'book 2 lessons 61-70 words Whisper spelled exactly at both speeds (book2-N), and synthesized '
                            f'direction references ({SYNTH.relative_to(ROOT)}, direction-synth)',
              'source_priority': list(SOURCES),
              'book1_lessons': book1, 'reference_words': len(tokens), 'reference_lessons': composition, 'skipped': skipped,
              'set_aside_for_an_earlier_source': shadowed,
              'excluded': {'rule': 'book 1 clips that passed by a vowel rule or an acoustic contrast are no reference; clips '
                                   'that passed by gate A are no reference for the directions gate A dropped',
                           'items': excluded},
              'references_used': [{k: t[k] for k in ['lesson', 'word', 'source', 'file', 'sha256', 'basis', 'recipe_sha256'] if k in t}
                                  for t in tokens],
              'directions': evaluate(PhonemeModel(args.model_dir), tokens)}
    atomic_write_json(args.output, report)
    for name, entry in report['directions'].items():
        print(json.dumps({'direction': name, **{k: entry[k] for k in ['samples', 'accuracy', 'conclusion', 'origins']}}, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='stage', required=True)
    run = sub.add_parser('evaluate')
    run.add_argument('--model-dir', type=Path, required=True)
    run.add_argument('--output', type=Path, default=EVALUATION)
    run.add_argument('--work-root', type=Path, default=Path('/Volumes/SSD/Developer/tmp/read-alone-batch'))
    make = sub.add_parser('synth', help=f'Synthesize and accept references for the words of {WORDS.name}')
    make.add_argument('--rounds', type=int, default=1)
    make.add_argument('--seeds', type=int, default=1)
    make.add_argument('--max-takes', type=int, default=MAX_TAKES, help=f'Takes per word before it is given up, at most {MAX_TAKES}')
    make.add_argument('--work-root', type=Path, default=Path('/Volumes/SSD/Developer/tmp/read-alone-batch'))
    args = parser.parse_args()
    if args.stage == 'synth':
        synth(args)
    else:
        evaluate_main(args)


if __name__ == '__main__':
    main()
