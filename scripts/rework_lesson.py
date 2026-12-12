#!/usr/bin/env python3
"""Rework words of a published book 1 lesson (retrim or swap in judged takes) or recheck it under a revised recipe:
check a staging export, then publish.

Nothing under the repository changes until every check has passed; a failed check after publishing restores the lesson."""

import argparse
from datetime import date
import hashlib
import json
from pathlib import Path
import shutil
import tempfile

from batch_lesson_audio import LOCK_DIR, ROOT, TOOLS, WORK_ROOT, Tools, check_work_root, exclusive_lock, sha, write_json
from batch_recipe import VOICE_ID
from clip_processing import read_stop, stop_path

SYNTHESIS_KEYS = ['book', 'lesson', 'title', 'review_rules', 'seed_base', 'voice_profile', 'english_text', 'chinese_text',
                  'english_seeds', 'chinese_seeds', 'chinese_trims', 'trim_file', 'raw_archive', 'approved_manifest', 'review_report']
FINAL_RULES = ('review_rules 2: R1 homophone, R2 split compound, R3 CTC margin >= 1 nat over the systematic confusables '
               'with declared vowel_rules or gate A, R4 tone pinyin, no energy outside speech')


class Paths:
    def __init__(self, root, book, lesson):
        voice = root / f'voices/{VOICE_ID}'
        self.recipe = voice / f'recipes/book{book}-{lesson}.json'
        self.archive = voice / f'lessons/book{book}-{lesson}'
        self.trims = self.archive / 'trims.json'
        self.raw = self.archive / 'raw'
        self.summary = self.archive / 'review-summary.json'
        self.repro = self.archive / 'reproduction-check.json'
        self.audio = root / f'public/audio/book{book}/lesson-{lesson}'
        self.data = root / f'public/data/book{book}/lesson-{lesson}.json'


def load_choices(path):
    """{word: {reason, trim, [text, seed, candidate], [zh_trim]}}: trim cuts the English take, zh_trim the Chinese one."""
    choices = json.loads(Path(path).read_text())
    if type(choices) is not dict or not choices:
        raise SystemExit(f'{path}: expected {{word: {{reason, trim, [text, seed, candidate], [zh_trim]}}}}')

    def interval(value):
        return type(value) is list and len(value) == 2 and all(type(x) in (int, float) for x in value) and 0 <= value[0] < value[1]

    for word, choice in choices.items():
        if type(choice.get('reason')) is not str or not choice['reason'].strip():
            raise SystemExit(f'{path}: {word} needs a reason')
        if 'trim' not in choice and 'zh_trim' not in choice:
            raise SystemExit(f'{path}: {word} needs a trim, a zh_trim or both')
        for key in ['trim', 'zh_trim']:
            if key in choice and not interval(choice[key]):
                raise SystemExit(f'{path}: {word} {key} must be [start, end] with 0 <= start < end')
        fresh = [k in choice for k in ['text', 'seed', 'candidate']]
        if any(fresh) and not (all(fresh) and 'trim' in choice):
            raise SystemExit(f'{path}: a new take of {word} needs text, seed, candidate and trim')
        if all(fresh) and not Path(choice['candidate']).is_file():
            raise SystemExit(f'{path}: candidate of {word} not found: {choice["candidate"]}')
    return choices


def compare_published(stage_audio, published_audio, book, lesson):
    """Every clip and the full audio the recheck exported must equal the published WAV byte for byte."""
    manifest = json.loads((stage_audio / 'generation.json').read_text())
    files = [Path(c['file']).name for c in manifest['clips']] + [Path(manifest['full_audio']['file']).name]
    published = sorted(p.name for p in published_audio.glob('*.wav'))
    if sorted(files) != published:
        raise SystemExit(f'book {book} lesson {lesson}: the recheck exported {sorted(set(files) ^ set(published))} '
                         f'differently from the published WAV files')
    differ = [name for name in files if (stage_audio / name).read_bytes() != (published_audio / name).read_bytes()]
    if differ:
        raise SystemExit(f'book {book} lesson {lesson}: published WAV files differ from the recheck export: {differ}')


class Publication:
    """Replaces published files and directories, keeping every original until commit() so rollback() restores them."""

    def __init__(self):
        self.files, self.dirs = {}, []

    def file(self, path, data):
        if path not in self.files:
            self.files[path] = path.read_bytes() if path.exists() else None
        atomic_write_bytes(path, data)

    def dir(self, source, target):
        incoming, outgoing = target.with_name(target.name + '.incoming'), target.with_name(target.name + '.outgoing')
        for path in [incoming, outgoing]:
            if path.exists():
                raise SystemExit(f'{path} is left over from an interrupted publish; inspect it before rerunning')
        self.dirs.append((target, incoming, outgoing))
        shutil.copytree(source, incoming)
        target.rename(outgoing)
        incoming.rename(target)

    def rollback(self):
        for target, incoming, outgoing in reversed(self.dirs):
            if outgoing.exists():
                if target.exists():
                    shutil.rmtree(target)
                outgoing.rename(target)
            if incoming.exists():
                shutil.rmtree(incoming)
        for path, data in self.files.items():
            if data is None:
                path.unlink(missing_ok=True)
            else:
                atomic_write_bytes(path, data)

    def commit(self):
        for _, _, outgoing in self.dirs:
            shutil.rmtree(outgoing)


def atomic_write_bytes(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f'.{path.name}.tmp')
    temporary.write_bytes(data)
    temporary.replace(path)


def json_bytes(data):
    return (json.dumps(data, ensure_ascii=False, indent=2) + '\n').encode()


def check_report(path, words, per_word):
    report = json.loads(path.read_text())
    counts = {}
    for clip in report['clips']:
        counts[clip['word']] = counts.get(clip['word'], 0) + 1
    if counts != {w: per_word for w in words}:
        raise SystemExit(f'{path.name} does not cover every clip of the lesson: {counts}')
    return report


def rework(book, lesson, choices, tools, work_root, root=ROOT, revised_recipe=None, reason=None):
    """choices may be empty only for a recheck: a revised recipe whose synthesis keys equal the published one."""
    paths = Paths(root, book, lesson)
    for path in [paths.recipe, paths.trims, paths.raw, paths.summary, paths.audio, paths.data]:
        if not path.exists():
            raise SystemExit(f'{path} not found; only a published lesson can be reworked')
    if not choices and (revised_recipe is None or not reason):
        raise SystemExit('A recheck without choices needs a revised recipe and a reason')
    published_recipe = json.loads(paths.recipe.read_text())
    recipe = published_recipe if revised_recipe is None else revised_recipe
    changed_keys = sorted(k for k in set(published_recipe) | set(recipe) if published_recipe.get(k) != recipe.get(k))
    synthesis = [k for k in changed_keys if k in SYNTHESIS_KEYS]
    if synthesis:
        raise SystemExit(f'The revised recipe changes {synthesis}; new takes go through choices')
    if not choices:
        if not paths.repro.exists():
            raise SystemExit(f'A recheck keeps the published audio, so it needs {paths.repro}')
        missing = sorted({'book', 'lesson', 'clips', 'full_audio', 'result'} - set(json.loads(paths.repro.read_text())))
        if missing:
            raise SystemExit(f'{paths.repro} lacks {missing}')
    if (LOCK_DIR / 'calibration.lock').exists():
        raise SystemExit(f'{LOCK_DIR / "calibration.lock"} exists; rework only when the calibration is not being rebuilt')
    exclusive_lock(LOCK_DIR / f'book{book}-{lesson}-rework.lock', f'rework book {book} lesson {lesson}')
    work = Path(tempfile.mkdtemp(prefix=f'rework-book{book}-{lesson}-', dir=work_root))
    log = work / 'rework.log'
    trims = json.loads(paths.trims.read_text())
    summary = json.loads(paths.summary.read_text())
    repro = json.loads(paths.repro.read_text()) if paths.repro.exists() else {'book': book, 'lesson': lesson}
    for name, data in [(paths.summary, summary), (paths.repro, repro)]:
        if type(data) is not dict or data.get('book', book) != book or data.get('lesson', lesson) != lesson:
            raise SystemExit(f'{name} is not a record of book {book} lesson {lesson}')
    before = {w: {'text': recipe['english_text'].get(w), 'seed': recipe['english_seeds'].get(w), 'trim': trims.get(w),
                  'zh_trim': recipe.get('chinese_trims', {}).get(w)} for w in choices}
    unknown = sorted(w for w in choices if w not in trims)
    if unknown:
        raise SystemExit(f'Not words of book {book} lesson {lesson}: {unknown}')
    fresh = [w for w, c in choices.items() if 'seed' in c]
    for word, choice in choices.items():
        if 'trim' in choice:
            trims[word] = choice['trim']
        if 'zh_trim' in choice:
            recipe.setdefault('chinese_trims', {})[word] = choice['zh_trim']
        if word in fresh:
            recipe['english_text'][word], recipe['english_seeds'][word] = choice['text'], choice['seed']
    write_json(work / 'recipe.json', recipe)
    write_json(work / 'trims.json', trims)
    raw = work / 'raw'
    shutil.copytree(paths.raw, raw)

    def step(name, python, args):
        code, _ = tools.run(python, args, log)
        if code:
            raise SystemExit(f'{name} failed (exit {code}); nothing was published; see {log}')

    generate = ['scripts/generate_cloned_audio.py', '--book', book, '--lesson', lesson, '--model', tools.tts_model,
                '--recipe', work / 'recipe.json']
    if fresh:
        step('synthesis', tools.voice_python, generate + ['--synthesize-only', '--only', *fresh, '--language', 'en',
                                                          '--raw-dir', work / 'fresh'])
        base = json.loads((raw / 'raw-generation.json').read_text())
        made = json.loads((work / 'fresh/raw-generation.json').read_text())
        if {k: v for k, v in base.items() if k != 'requests'} != {k: v for k, v in made.items() if k != 'requests'}:
            raise SystemExit('Fresh synthesis settings differ from the archived lesson')
        requests = {(r['word'], r['language']): r for r in base['requests']}
        for request in made['requests']:
            key = (request['word'], request['language'])
            if key not in requests or request['word'] not in fresh:
                raise SystemExit(f'Unexpected fresh request {key}')
            if sha(work / 'fresh' / request['file']) != sha(choices[request['word']]['candidate']):
                raise SystemExit(f'{request["word"]}: synthesis from the recipe differs from the judged candidate')
            if read_stop(work / 'fresh' / request['file']) != read_stop(choices[request['word']]['candidate']):
                raise SystemExit(f'{request["word"]}: synthesis stop record differs from the judged candidate')
            shutil.copyfile(work / 'fresh' / request['file'], raw / request['file'])
            shutil.copyfile(stop_path(work / 'fresh' / request['file']), stop_path(raw / request['file']))
            requests[key] = request
        if sorted(r['word'] for r in made['requests']) != sorted(fresh):
            raise SystemExit('Fresh synthesis did not cover every new take')
        base['requests'] = [requests[(r['word'], r['language'])] for r in base['requests']]
        write_json(raw / 'raw-generation.json', base)
        for name in ['review-raw.json', 'phonemes-raw.json']:
            (raw / name).unlink(missing_ok=True)
    for name in ['review-final.json', 'phonemes-final.json']:
        (raw / name).unlink(missing_ok=True)
    stage, check = work / 'stage', work / 'stage-check'
    finalize = generate + ['--finalize-only', '--raw-dir', raw, '--trim-json', work / 'trims.json']
    step('stage export', tools.voice_python, finalize + ['--output-public', stage])
    step('validate', tools.review_python, ['scripts/validate_lesson_audio.py', '--book', book, '--lesson', lesson,
                                           '--public-dir', stage, '--recipe', work / 'recipe.json'])
    step('final ASR review', tools.review_python, ['scripts/review_cloned_audio.py', '--book', book, '--lesson', lesson, '--mode', 'final',
                                                   '--public-dir', stage, '--recipe', work / 'recipe.json', '--offline',
                                                   '--asr-model', tools.asr_model, '--phoneme-model-dir', tools.phoneme_model,
                                                   '--source-raw-dir', raw,
                                                   '--output', raw / 'review-final.json'])
    step('final phoneme review', tools.review_python, ['scripts/review_phonemes.py', '--model-dir', tools.phoneme_model, '--book', book,
                                                       '--lesson', lesson, '--public-dir', stage, '--recipe', work / 'recipe.json',
                                                       '--source-raw-dir', raw,
                                                       '--output', raw / 'phonemes-final.json'])
    approved = stage / f'audio/book{book}/lesson-{lesson}/generation.json'
    step('second export', tools.voice_python, finalize + ['--output-public', check])
    step('compare exports', tools.review_python, ['scripts/validate_lesson_audio.py', '--book', book, '--lesson', lesson,
                                                  '--public-dir', check, '--recipe', work / 'recipe.json', '--compare-approved', approved])
    if not choices:
        step('compare published', tools.review_python, ['scripts/validate_lesson_audio.py', '--book', book, '--lesson', lesson,
                                                        '--public-dir', stage, '--recipe', work / 'recipe.json',
                                                        '--compare-approved', paths.audio / 'generation.json'])
    if not choices:
        compare_published(stage / f'audio/book{book}/lesson-{lesson}', paths.audio, book, lesson)
    words = list(trims)
    asr = check_report(raw / 'review-final.json', words, 3)
    phonemes = check_report(raw / 'phonemes-final.json', words, 2)
    failures = ([c['file'] for c in asr['clips'] if c.get('matches') is False],
                [f"{c['word']} {c['kind']}" for c in phonemes['clips'] if not c['passes']])
    if any(failures):
        raise SystemExit(f'Final reviews exited 0 but list failures {failures}; nothing was published')

    clips = {c['word']: {} for c in phonemes['clips']}
    for c in phonemes['clips']:
        clips[c['word']][c['kind']] = {'margin_nats': c['judgment']['margin_nats'], 'best_confusable': c['judgment']['best_confusable'],
                                       'phoneme_pass_by': c['phoneme_pass_by'], 'non_speech_passes': c['non_speech']['passes'],
                                       'integrity': c['integrity']}
        if 'vowel_rule' in c:
            rule = c['vowel_rule']
            clips[c['word']][c['kind']]['rule'] = {'rule': rule['rule'], 'dropped_confusable': rule.get('dropped_confusable'),
                                                   **{k: rule['ctc_without_replaced'][k] for k in ['margin_nats', 'best_confusable']
                                                      if 'ctc_without_replaced' in rule}}
    if choices:
        summary.setdefault('reworks', []).append({
            'date': date.today().isoformat(),
            'words': {w: {'reason': c['reason'], 'change': 'new take' if w in fresh else 'trim only', 'before': before[w],
                          'after': {'text': recipe['english_text'].get(w), 'seed': recipe['english_seeds'].get(w), 'trim': trims[w],
                                    'zh_trim': recipe.get('chinese_trims', {}).get(w)},
                          'final_phonemes': clips[w]} for w, c in choices.items()},
            **({'recipe_changes': changed_keys, 'recipe_change_reason': reason} if changed_keys else {}),
            **({'raw_reviews_removed': 'the raw-stage reviews described the replaced takes'} if fresh else {})})
    else:
        summary.setdefault('rechecks', []).append({'date': date.today().isoformat(), 'reason': reason,
                                                   'recipe_changes': changed_keys, 'final_phonemes': clips})
    summary.update(final_rules=FINAL_RULES, final_asr_failures=[], final_phoneme_failures=[], final_checks_pass=True,
                   final_checks_recipe_sha256=hashlib.sha256(json_bytes(recipe)).hexdigest())

    if choices:
        manifest = json.loads(approved.read_text())
        repro.update(clips=len(manifest['clips']), full_audio=manifest['full_audio'],
                     result='re-export from the archived raw files matched the published files byte for byte; '
                            'new takes were synthesized again from the recipe and matched the judged candidates byte for byte')

    publication = Publication()
    try:
        publication.file(paths.recipe, json_bytes(recipe))
        publication.file(paths.trims, json_bytes(trims))
        publication.dir(raw, paths.raw)
        if choices:
            publication.dir(stage / f'audio/book{book}/lesson-{lesson}', paths.audio)
            publication.file(paths.data, (stage / f'data/book{book}/lesson-{lesson}.json').read_bytes())
        publication.file(paths.summary, json_bytes(summary))
        publication.file(paths.repro, json_bytes(repro))
        code, _ = tools.run(tools.voice_python, ['scripts/generate_cloned_audio.py', '--book', book, '--lesson', lesson,
                                                 '--model', tools.tts_model, '--finalize-only', '--output-public', work / 'republished'], log)
        if code:
            raise SystemExit(f'Re-export from the published archive failed (exit {code}); the lesson was restored; see {log}')
        code, _ = tools.run(tools.review_python, ['scripts/validate_lesson_audio.py', '--book', book, '--lesson', lesson,
                                                  '--public-dir', work / 'republished', '--compare-approved', paths.audio / 'generation.json'], log)
        if code:
            raise SystemExit(f'Re-export from the published archive differs from the published files (exit {code}); '
                             f'the lesson was restored; see {log}')
        if sha(paths.recipe) != summary['final_checks_recipe_sha256']:
            raise SystemExit('The published recipe differs from the recipe the final checks ran on; the lesson was restored')
    except BaseException:
        publication.rollback()
        raise
    publication.commit()
    shutil.rmtree(work)
    return {'book': book, 'lesson': lesson, 'words': list(choices), 'new_takes': fresh, 'recipe_changes': changed_keys}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--book', type=int, choices=[1], required=True)
    parser.add_argument('--lesson', type=int, required=True)
    parser.add_argument('--choices', type=Path,
                        help='JSON {word: {reason, trim: [start, end], text, seed, candidate}}; text, seed and candidate only for a new take')
    parser.add_argument('--recipe', type=Path, help='Revised recipe to check and publish; its synthesis keys must equal the published one')
    parser.add_argument('--reason', help='Why the recipe is revised; required with --recipe')
    parser.add_argument('--work-root', type=Path, default=WORK_ROOT)
    args = parser.parse_args()
    if args.recipe and not args.reason:
        parser.error('--recipe needs --reason')
    if not args.choices and not args.recipe:
        parser.error('give --choices, --recipe, or both')
    args.work_root.mkdir(parents=True, exist_ok=True)
    revised = json.loads(args.recipe.read_text()) if args.recipe else None
    result = rework(args.book, args.lesson, load_choices(args.choices) if args.choices else {}, Tools(TOOLS),
                    check_work_root(args.work_root), revised_recipe=revised, reason=args.reason)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
