#!/usr/bin/env python3
"""Calibration words (synth) and the voice's acoustic calibration (build); never run while a batch is running."""

import argparse
import json
import os
from pathlib import Path
import shutil
import tempfile
import time

import acoustic_calibration as ac
import batch_recipe
from batch_lesson_audio import WORK_ROOT, Tools, calibration_lock, check_work_root, judge_jobs, sha, slug, synthesize_jobs, write_json
from clip_processing import stop_path
from generate_cloned_audio import PUBLIC, ROOT
from phoneme_ctc import MARGIN_NATS

VOICE = ROOT / 'voices/uploaded-teacher-20261207'
CALIBRATION_DIR = VOICE / 'calibration'
WORDS = CALIBRATION_DIR / 'words.json'
SYNTH = CALIBRATION_DIR / 'synth.json'
CANDIDATES = CALIBRATION_DIR / 'candidate-reference.json'
CALIBRATION_MARGIN_NATS = 2.0
SEED_BASE = 900_000_000
NORMAL = 'normal'


def calibration_seed(index, round_number, context, k):
    if not (index < 1000 and round_number < 100 and context < 10 and k < 10):
        raise SystemExit(f'Calibration seed fields out of range: {index} {round_number} {context} {k}')
    return SEED_BASE + index * 10000 + round_number * 100 + context * 10 + k


def plain_ctc_pass(result, minimum):
    speeds = [result.get(kind) for kind in ['slow', 'normal']]
    return bool(result.get('passes') and all(s and 'vowel_rule' not in s for s in speeds)
                and result['margin_nats'] >= minimum)


def reference_pass(result):
    """CTC alone at both speeds by CALIBRATION_MARGIN_NATS, Whisper's spelling identical and, where gate A dropped an edge
    confusable, the energy boundary passing at both speeds."""
    return plain_ctc_pass(result, CALIBRATION_MARGIN_NATS) and all(
        result[k]['spelling_matches'] and (result[k]['integrity']['path'] == 'ctc' or result[k]['integrity']['passes'])
        for k in ['slow', 'normal'])


def gate_a_dropped(expected, confusable, stress, final_r):
    """The same confusables gate A drops at review time: approved directions where the evaluation shows CTC invalid."""
    contrasts = [(c, ac.ctc_validity(c)['gate_a_targets']) for c in ac.CONTRASTS]
    _, records = ac.gate_a_drops(expected, confusable, stress, final_r, contrasts, ac.direction_validity()[0])
    return sorted(records)


def pseudo_recipe(words):
    recipe = {'book': 0, 'lesson': 0, 'voice_id': VOICE.name, 'review_rules': 2, 'acoustic_calibration': False,
              'phoneme_targets': {}, 'calibration_gate': {}}
    for word, item in words.items():
        targets = batch_recipe.phoneme_targets({'word': word, 'phonetic': item['phonetic']}, [])
        targets.pop('source')
        dropped = gate_a_dropped(targets['expected'], targets['confusable'], targets['expected_stress'], batch_recipe._final_r(word))
        targets['confusable'] = [c for c in targets['confusable'] if c not in dropped]
        if not targets['confusable']:
            raise SystemExit(f'Calibration word {word} has no confusable left after gate A')
        recipe['phoneme_targets'][word] = targets
        recipe['calibration_gate'][word] = {'dropped_confusable': dropped}
    return recipe


def export_normal(raw, trim, target, tools):
    import soundfile as sf
    from clip_processing import export_clip, trim as cut

    profile = json.loads((VOICE / 'profile.json').read_text())
    audio, rate = sf.read(raw, dtype='float32')
    segment = cut(audio, rate, trim) if trim else audio
    target.parent.mkdir(parents=True, exist_ok=True)
    export_clip(segment.copy(), rate, profile['processing'], profile['processing']['english_speeds'][NORMAL], target, str(tools.ffmpeg))


def synth(args, tools):
    words = json.loads(WORDS.read_text())['words']
    published = {t['word'].lower() for t in published_sources()}
    previous = json.loads(SYNTH.read_text()) if SYNTH.exists() else {'tokens': [], 'not_kept': {}}
    work = Path(tempfile.mkdtemp(prefix='calibration-', dir=args.work_root))
    log = work / 'calibration.log'
    recipe_path = work / 'recipe.json'
    recipe = pseudo_recipe(words)
    write_json(recipe_path, recipe)
    order = list(words)
    seconds = {'synthesis': 0.0, 'judging': 0.0}
    old = [{'id': f'kept-{slug(t["word"])}', 'book': 0, 'lesson': 0, 'word': t['word'], 'language': 'en', 'text': t['text'],
            'take': 'whole', 'seed': t['seed'], 'file': str(ROOT / t['raw']), 'recipe': str(recipe_path), 'token': t}
           for t in previous['tokens']]
    seconds['judging'] += judge_jobs(tools, old, work, log)
    kept, dropped_tokens = {}, []
    for job in old:
        if reference_pass(job['result']):
            kept[job['word']] = job
        else:
            dropped_tokens.append(job['word'])
    todo = [w for w in words if w.lower() not in published and w not in kept]
    tried = {w: list(tries) for w, tries in previous['not_kept'].items()}
    seeds = [t['seed'] for t in previous['tokens']] + [t['seed'] for tries in previous['not_kept'].values() for t in tries]
    first = max((seed - SEED_BASE) % 10000 // 100 for seed in seeds) + 1 if seeds else 0
    for round_number in range(first, first + args.rounds):
        jobs = []
        for word in todo:
            if word in kept:
                continue
            capital = word[0].upper() + word[1:]
            for c, text in enumerate([f'{capital}.', f'{capital}!']):
                for k in range(args.seeds):
                    cid = f'{slug(word)}-r{round_number}-c{c}-s{k}'
                    jobs.append({'id': cid, 'book': 0, 'lesson': 0, 'word': word, 'language': 'en', 'text': text,
                                 'take': 'whole', 'seed': calibration_seed(order.index(word), round_number, c, k),
                                 'file': str(work / f'{cid}.wav'), 'recipe': str(recipe_path)})
        if not jobs:
            break
        seconds['synthesis'] += synthesize_jobs(tools, jobs, work, log)
        seconds['judging'] += judge_jobs(tools, jobs, work, log)
        for job in jobs:
            tried.setdefault(job['word'], []).append({k: job[k] for k in ['id', 'text', 'seed']} | {
                'passes': job['result'].get('passes'), 'margin_nats': job['result'].get('margin_nats'),
                'reject': job['result'].get('reject')})
            if reference_pass(job['result']):
                best = kept.get(job['word'])
                if best is None or job['result']['margin_nats'] > best['result']['margin_nats']:
                    kept[job['word']] = job
    records = []
    for word, job in kept.items():
        if 'token' in job:
            raw, clip = ROOT / job['token']['raw'], ROOT / job['token']['file']
        else:
            raw = CALIBRATION_DIR / f'raw/{slug(word)}-{job["seed"]}.wav'
            clip = CALIBRATION_DIR / f'clips/{slug(word)}-{job["seed"]}-normal.wav'
            raw.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(job['file'], raw)
            shutil.copyfile(stop_path(job['file']), stop_path(raw))
            export_normal(raw, None, clip, tools)
        records.append({'word': word, 'text': job['text'], 'seed': job['seed'], 'raw': str(raw.relative_to(ROOT)),
                        'raw_sha256': sha(raw), 'file': str(clip.relative_to(ROOT)), 'sha256': sha(clip),
                        'margin_nats_required': CALIBRATION_MARGIN_NATS, 'gate': 'A', 'judged_against': recipe['phoneme_targets'][word],
                        'dropped_confusable': recipe['calibration_gate'][word]['dropped_confusable'], 'judgment': job['result']})
    ac.atomic_write_json(SYNTH, {'voice': VOICE.name, 'profile_sha256': sha(VOICE / 'profile.json'), 'tokens': records,
                                 'not_kept': {w: tried.get(w, []) for w in todo if w not in kept}})
    referenced = {path for r in records for path in [ROOT / r['raw'], stop_path(ROOT / r['raw']), ROOT / r['file']]}
    for token in previous['tokens']:
        for path in [ROOT / token['raw'], stop_path(ROOT / token['raw']), ROOT / token['file']]:
            if path not in referenced:
                path.unlink()
    shutil.rmtree(work)
    print(json.dumps({'rejudged_dropped': sorted(dropped_tokens), 'kept': sorted(kept), 'not_kept': sorted(set(todo) - set(kept)),
                      'seconds': seconds}, ensure_ascii=False))


def published_sources(rejected=None):
    """Normal-speed clips of published lessons: book 1 lessons whose final checks passed on their current recipe, book 2
    lessons by their automatic review; book 1 lessons refused for a stale check go into rejected."""
    from lesson_inputs import book1_recipe_evidence, final_checks_current

    sources = []
    for path in sorted((PUBLIC / 'data').glob('book*/lesson-*.json')):
        lesson = json.loads(path.read_text())
        if lesson.get('voices', {}).get('english') != VOICE.name:
            continue
        name = f'book{lesson["book"]}-{lesson["lesson"]}'
        summary = VOICE / f'lessons/{name}/review-summary.json'
        if not summary.exists():
            continue
        review = json.loads(summary.read_text())
        if lesson['book'] == 1:
            if not final_checks_current(review, VOICE / f'recipes/{name}.json'):
                if rejected is not None:
                    rejected.append({'lesson': name, 'reason': 'final checks did not pass on the current recipe'})
                continue
            gate = 'final_checks_pass'
        else:
            gate = 'automatic_review' if review.get('automatic_review') else None
        if gate is None:
            continue
        for word in lesson['words']:
            if ' ' in word['word']:
                continue
            try:
                sequence, stressed = batch_recipe.primary_sequence(word['phonetic'], word['word'])
            except batch_recipe.Unconvertible:
                continue
            file = PUBLIC / word['audio'][NORMAL]
            sources.append({'word': word['word'], 'origin': 'published', 'file': str(file.relative_to(ROOT)),
                            'sha256': sha(file), 'lesson': f'book{lesson["book"]}-{lesson["lesson"]}', 'lesson_review': gate,
                            'speed': None, 'sequence': sequence, 'stressed': stressed,
                            **(book1_recipe_evidence(name) if lesson['book'] == 1 else {})})
    return sources


def candidate_sources(args, tools):
    """Chosen English candidates of unpublished batch lessons that passed by CTC alone, exported once into calibration/."""
    for token in json.loads(CANDIDATES.read_text())['tokens'] if CANDIDATES.exists() else []:
        if sha(ROOT / token['file']) != token['sha256']:
            raise SystemExit(f'Candidate reference {token["file"]} changed since it was recorded')
    sources = json.loads(CANDIDATES.read_text())['tokens'] if CANDIDATES.exists() else []
    known = {s['word'].lower() for s in sources}
    for state_path in sorted(args.work_root.glob('book*-*/state.json')):
        state = json.loads(state_path.read_text())
        by_slot = {}
        for c in state['candidates'].values():
            if c['language'] == 'en' and not c.get('deleted') and plain_ctc_pass(c.get('result', {}), MARGIN_NATS):
                best = by_slot.get(c['word'])
                if best is None or c['result']['margin_nats'] > best['result']['margin_nats']:
                    by_slot[c['word']] = c
        for word, c in by_slot.items():
            if word.lower() in known or ' ' in word:
                continue
            if not Path(c['file']).exists():
                raise SystemExit(f'Candidate {c["id"]} of {state_path.parent.name} has no audio at {c["file"]}')
            entry = next(e for e in batch_recipe.book_entries(c['book']) if e['word'] == word and e['lesson_seq'] == c['lesson'])
            try:
                sequence, stressed = batch_recipe.primary_sequence(entry['phonetic'], word)
            except batch_recipe.Unconvertible:
                continue
            clip = CALIBRATION_DIR / f'candidate-reference/book{c["book"]}-{c["lesson"]}-{slug(word)}-normal.wav'
            export_normal(Path(c['file']), c['result']['trim'], clip, tools)
            sources.append({'word': word, 'origin': 'candidate_reference', 'file': str(clip.relative_to(ROOT)),
                            'sha256': sha(clip), 'lesson': f'book{c["book"]}-{c["lesson"]}', 'candidate': c['id'],
                            'text': c['text'], 'seed': c['seed'], 'raw_sha256': sha(Path(c['file'])),
                            'trim': c['result']['trim'], 'judgment': c['result'], 'speed': None,
                            'sequence': sequence, 'stressed': stressed})
            known.add(word.lower())
    ac.atomic_write_json(CANDIDATES, {'voice': VOICE.name, 'tokens': sources})
    return sources


def build(args, tools):
    from phoneme_ctc import PhonemeModel

    speed = json.loads((VOICE / 'profile.json').read_text())['processing']['english_speeds'][NORMAL]
    words = json.loads(WORDS.read_text())['words']
    chosen = {}
    rejected = []
    for source in published_sources(rejected) + candidate_sources(args, tools):
        chosen.setdefault(source['word'].lower(), source)
    for token in json.loads(SYNTH.read_text())['tokens']:
        sequence, stressed = batch_recipe.primary_sequence(words[token['word']]['phonetic'], token['word'])
        chosen.setdefault(token['word'].lower(), {
            'word': token['word'], 'origin': 'calibration_synth', 'file': token['file'], 'sha256': token['sha256'],
            'text': token['text'], 'seed': token['seed'], 'raw': token['raw'], 'raw_sha256': token['raw_sha256'],
            'speed': None, 'sequence': sequence, 'stressed': stressed})
    relevant = []
    for source in chosen.values():
        source['speed'] = speed
        phones = source['sequence'].split()
        (phone, ctx), final = ac.token_classes(phones, source['stressed'])
        if final or any(c['kind'] == 'vowel' and phone in c['classes'] for c in ac.CONTRASTS):
            relevant.append(source)
    model = PhonemeModel(tools.phoneme_model)
    calibration = ac.build(model, relevant)
    ac.write(calibration)
    print(json.dumps({'lessons_refused': rejected}, ensure_ascii=False))
    print(json.dumps({c['name']: {'enabled': c['enabled'], **{k: {x: v[x] for x in ['word_count', 'accuracy', 'origins']}
                                                              for k, v in c['leave_one_word_out'].items()}}
                      for c in calibration['contrasts']}, ensure_ascii=False, indent=1))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=['synth', 'build'])
    parser.add_argument('--rounds', type=int, default=3)
    parser.add_argument('--seeds', type=int, default=3)
    parser.add_argument('--work-root', type=Path, default=WORK_ROOT)
    args = parser.parse_args()
    args.work_root.mkdir(parents=True, exist_ok=True)
    args.work_root = check_work_root(args.work_root)
    calibration_lock(args.work_root, f'build_acoustic_calibration {args.stage}')
    tools = Tools(Path(os.environ.get('READ_ALONE_VOICE_TOOLS', '/Volumes/SSD/Projects/.tools/read-alone-voice')))
    started = time.time()
    (synth if args.stage == 'synth' else build)(args, tools)
    print(f'seconds {time.time() - started:.1f}')


if __name__ == '__main__':
    main()
