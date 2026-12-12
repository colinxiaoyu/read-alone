#!/usr/bin/env python3
"""Batch lesson audio on the Mac: candidates in rounds, final-rule judging, then check, reproduce and publish."""

import argparse
import atexit
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

import batch_recipe
from batch_recipe import ROOT, VOICE_ID
from clip_processing import read_stop, refuse_existing_takes, stop_path, stop_required

VOICE = ROOT / f'voices/{VOICE_ID}'
TOOLS = Path(os.environ.get('READ_ALONE_VOICE_TOOLS', '/Volumes/SSD/Projects/.tools/read-alone-voice'))
TEMP_ROOT = Path('/Volumes/SSD/Developer/tmp')
WORK_ROOT = TEMP_ROOT / 'read-alone-batch'
LOCK_DIR = TEMP_ROOT / 'read-alone-locks'


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
    temporary.replace(path)


def parse_lessons(text):
    lessons = []
    for part in text.split(','):
        if '-' in part:
            first, last = (int(x) for x in part.split('-'))
            if first > last:
                raise SystemExit(f'Lesson range {part} runs backwards')
            lessons += range(first, last + 1)
        else:
            lessons.append(int(part))
    return sorted(set(lessons))


def slug(word):
    return re.sub(r'[^a-z0-9]+', '-', word.lower()).strip('-')


def raw_name(number, word, language):
    return f'{number:02d}-{slug(word)}-{language}-raw.wav'


def candidate_seed(book, lesson, number, round_number, context, k, language):
    if not (lesson < 1000 and number < 100 and round_number < 100 and context < 9 and k < 10):
        raise SystemExit(f'Seed fields out of range: lesson {lesson}, word {number}, round {round_number}, context {context}, seed {k}')
    seed = ((book * 1000 + lesson) * 100 + number) * 10000 + round_number * 100 + (9 if language == 'zh' else context) * 10 + k
    if seed >= 2 ** 31:
        raise SystemExit(f'Seed {seed} does not fit a 32-bit signed integer')
    return seed


def check_work_root(work_root, temp_root=TEMP_ROOT):
    work_root = Path(work_root).resolve()
    temp_root = Path(temp_root).resolve()
    if temp_root not in work_root.parents:
        raise SystemExit(f'--work-root {work_root} must be inside {temp_root}')
    for protected in [ROOT.resolve(), TOOLS.resolve()]:
        if protected == work_root or protected in work_root.parents or work_root in protected.parents:
            raise SystemExit(f'--work-root {work_root} overlaps {protected}')
    return work_root


def exclusive_lock(path, owner):
    """Creates path with O_EXCL; an existing lock means another process owns the work, or a crash left it behind."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise SystemExit(f'{path} exists ({path.read_text().strip()}); another run owns it, or remove it after checking that process is gone')
    os.write(fd, f'pid {os.getpid()} {owner}\n'.encode())
    os.close(fd)
    atexit.register(lambda: path.unlink(missing_ok=True))


def calibration_lock(work_root, owner):
    """The calibration lock, refused while a batch lesson or a rework is running."""
    running = sorted(str(p) for p in [*Path(work_root).glob('book*-*/lock'), *LOCK_DIR.glob('book*-*-rework.lock')])
    if running:
        raise SystemExit(f'Batch lessons are running ({", ".join(running)}); work on the calibration only when none is')
    exclusive_lock(LOCK_DIR / 'calibration.lock', owner)


def lessons_js_add(book, lesson, title, path=ROOT / 'src/lessons.js', lock=LOCK_DIR / 'lessons-js.lock'):
    """Insert { lesson, title } into the book's list in src/lessons.js, keeping lesson order."""
    lock.parent.mkdir(parents=True, exist_ok=True)
    with open(lock, 'a') as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        try:
            _lessons_js_add(book, lesson, title, path)
        finally:
            fcntl.flock(held, fcntl.LOCK_UN)


def _lessons_js_add(book, lesson, title, path):
    text = path.read_text()
    name = {1: 'book1Lessons', 2: 'lessons'}[book]
    match = re.search(rf'export const {name} = \[\n(.*?)\];', text, re.S)
    if not match:
        raise SystemExit(f'src/lessons.js has no "export const {name} = [" block')
    lines = match.group(1).splitlines()
    entries = {}
    for line in lines:
        if not line.strip():
            continue
        item = re.fullmatch(r"  \{ lesson: (\d+), title: '((?:[^'\\]|\\.)*)' \},", line)
        if not item:
            raise SystemExit(f'Unrecognized line in src/lessons.js {name}: {line!r}')
        entries[int(item.group(1))] = line
    if lesson in entries:
        raise SystemExit(f'src/lessons.js already lists book {book} lesson {lesson}')
    escaped = title.replace('\\', '\\\\').replace("'", "\\'")
    entries[lesson] = f"  {{ lesson: {lesson}, title: '{escaped}' }},"
    block = '\n'.join(entries[n] for n in sorted(entries)) + '\n'
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=f'.{path.name}.')
    with os.fdopen(fd, 'w') as out:
        out.write(text[:match.start(1)] + block + text[match.end(1):])
    os.chmod(temporary, path.stat().st_mode & 0o777)
    os.replace(temporary, path)


class Tools:
    def __init__(self, root):
        self.voice_python = root / 'venv/bin/python'
        self.review_python = root / 'review-venv/bin/python'
        self.tts_model = root / 'models/Qwen3-TTS-12Hz-1.7B-Base-8bit'
        self.asr_model = root / 'models/faster-whisper-small'
        self.phoneme_model = root / 'models/phoneme-6d4ca885'
        self.ffmpeg = root / 'venv/lib/python3.12/site-packages/imageio_ffmpeg/binaries/ffmpeg-macos-aarch64-v7.1'
        missing = [str(p) for p in [self.voice_python, self.review_python, self.tts_model, self.asr_model,
                                    self.phoneme_model, self.ffmpeg] if not p.exists()]
        if missing:
            raise SystemExit('Missing Mac tools: ' + ', '.join(missing))

    def run(self, python, args, log):
        started = time.time()
        with open(log, 'a') as out:
            out.write(f'\n$ {python} {" ".join(map(str, args))}\n')
            out.flush()
            code = subprocess.run([str(python), *map(str, args)], cwd=ROOT, stdout=out, stderr=subprocess.STDOUT).returncode
        return code, time.time() - started


class LessonWork:
    def __init__(self, book, lesson, work_root, titles, owner=''):
        self.book, self.lesson = book, lesson
        self.entries = batch_recipe.book_entries(book)
        self.words = [w for w in self.entries if w['lesson_seq'] == lesson]
        if not self.words:
            raise SystemExit(f'No words for book {book} lesson {lesson}')
        if (ROOT / f'public/data/book{book}/lesson-{lesson}.json').exists():
            raise SystemExit(f'Book {book} lesson {lesson} is already published; the batch only builds new lessons')
        self.recipe_path = VOICE / f'recipes/book{book}-{lesson}.json'
        self.archive = VOICE / f'lessons/book{book}-{lesson}'
        self.dir = work_root / f'book{book}-{lesson}'
        self.cands = self.dir / 'candidates'
        self.cands.mkdir(parents=True, exist_ok=True)
        exclusive_lock(self.dir / 'lock', owner)
        self.state_path = self.dir / 'state.json'
        self.state = json.loads(self.state_path.read_text()) if self.state_path.exists() else {'candidates': {}, 'rounds': 0}
        if not self.recipe_path.exists():
            title = titles.get(str(lesson))
            if not title:
                raise SystemExit(f'No title for book {book} lesson {lesson} in the titles file')
            write_json(self.recipe_path, batch_recipe.draft(book, lesson, title))

    def recipe(self):
        return json.loads(self.recipe_path.read_text())

    def update_recipe(self, change):
        recipe = self.recipe()
        change(recipe)
        write_json(self.recipe_path, recipe)

    def save(self):
        write_json(self.state_path, self.state)

    def slots(self):
        return [(n, w, lang) for n, w in enumerate(self.words, 1) for lang in ['en', 'zh']]

    def chinese_text(self, recipe, entry):
        if entry['word'] in recipe.get('chinese_text', {}):
            return recipe['chinese_text'][entry['word']]
        if entry['pos'] in batch_recipe.PARTS:
            return batch_recipe.default_chinese_text(entry)
        return None

    def blocked(self, recipe, entry, lang):
        if lang == 'en' and entry['word'] not in recipe.get('phoneme_targets', {}):
            return 'recipe has no phoneme_targets: ' + '; '.join(recipe.get('batch', {}).get('manual', {}).get(entry['word'], []))
        if lang == 'zh' and self.chinese_text(recipe, entry) is None:
            return f'part of speech {entry["pos"]!r} has no Chinese name; set chinese_text'
        return None

    def candidates(self, word, lang):
        return [c for c in self.state['candidates'].values() if c['word'] == word and c['language'] == lang]

    def live(self, candidate):
        """A candidate that can still be judged or chosen; its audio must exist unless synthesis marked it invalid."""
        if candidate.get('deleted'):
            return False
        path = self.candidate_path(candidate)
        if not path.exists() and not path.with_suffix('.invalid').exists():
            raise SystemExit(f'Candidate {candidate["id"]} of book {self.book} lesson {self.lesson} has no audio at {path}')
        return True

    def candidate_path(self, candidate):
        path = Path(candidate['file']).resolve()
        if path.parent != self.cands.resolve():
            raise SystemExit(f'Candidate {candidate["id"]} points outside {self.cands}: {path}')
        return path

    def selectable(self, candidate, recipe):
        if not self.live(candidate) or not candidate.get('result', {}).get('passes'):
            return False
        if candidate['language'] == 'zh':
            entry = next(e for e in self.words if e['word'] == candidate['word'])
            return candidate['text'] == self.chinese_text(recipe, entry)
        return True

    def chosen(self, word, lang, recipe=None):
        recipe = recipe or self.recipe()
        passing = [c for c in self.candidates(word, lang) if self.selectable(c, recipe)]
        if not passing:
            return None
        return max(passing, key=lambda c: (c['result']['margin_nats'], -c['order']))

    def add(self, candidate):
        candidate['order'] = len(self.state['candidates'])
        candidate.update(book=self.book, lesson=self.lesson, recipe=str(self.recipe_path))
        self.state['candidates'][candidate['id']] = candidate
        return candidate

    def new_round(self, round_number, seeds_per_context):
        recipe = self.recipe()
        jobs = []
        for number, entry, lang in self.slots():
            word = entry['word']
            if self.chosen(word, lang, recipe) or self.blocked(recipe, entry, lang):
                continue
            if lang == 'zh':
                contexts = [{'text': self.chinese_text(recipe, entry), 'take': 'whole'}]
            else:
                contexts = recipe.get('candidate_contexts', {}).get(word) or batch_recipe.contexts(word, entry['is_phrase'])
            for c, context in enumerate(contexts):
                for k in range(seeds_per_context):
                    seed = candidate_seed(self.book, self.lesson, number, round_number, c, k, lang)
                    cid = f'{lang}-{number:02d}-r{round_number}-c{c}-s{k}'
                    if cid in self.state['candidates']:
                        continue
                    jobs.append(self.add({'id': cid, 'word': word, 'number': number, 'language': lang,
                                          'text': context['text'], 'take': context['take'], 'seed': seed,
                                          'file': str(self.cands / f'{cid}.wav'), 'source': f'round {round_number}'}))
        return jobs

    def prune(self):
        """Mark every non-chosen take of a resolved slot deleted, save the state, then delete the files of all deleted takes."""
        recipe = self.recipe()
        for _, entry, lang in self.slots():
            best = self.chosen(entry['word'], lang, recipe)
            if not best:
                continue
            for c in self.candidates(entry['word'], lang):
                if c['id'] != best['id'] and not c.get('deleted'):
                    c['deleted'] = True
                    c.pop('result', None)
        self.save()
        for c in self.state['candidates'].values():
            if c.get('deleted'):
                path = self.candidate_path(c)
                path.unlink(missing_ok=True)
                path.with_suffix('.invalid').unlink(missing_ok=True)


def effective_phonetic(recipe, word, listed):
    override = recipe.get('batch', {}).get('ipa_override_sources', {}).get(word)
    return f'[ {override["ipa"]} ]' if override else listed


def reuse_index(book):
    """Lessons published before this run whose final checks passed on their current recipe: English by (word, reading),
    Chinese by prompt text."""
    from lesson_inputs import final_checks_current

    english, chinese = {}, {}
    for summary_path in sorted(VOICE.glob(f'lessons/book{book}-*/review-summary.json'), key=lambda p: int(p.parent.name.split('-')[1])):
        summary = json.loads(summary_path.read_text())
        lesson = summary['lesson']
        recipe_path = VOICE / f'recipes/book{book}-{lesson}.json'
        if not final_checks_current(summary, recipe_path):
            continue
        recipe = json.loads(recipe_path.read_text())
        raw_dir = ROOT / recipe['raw_archive']
        job = json.loads((raw_dir / 'raw-generation.json').read_text())
        trims = json.loads((ROOT / recipe['trim_file']).read_text())
        data = json.loads((ROOT / f'public/data/book{book}/lesson-{lesson}.json').read_text())
        phonetics = {w['word']: w['phonetic'] for w in data['words']}
        for request in job['requests']:
            word = request['word']
            source = {'lesson': lesson, 'file': str(raw_dir / request['file']), 'sha256': sha(raw_dir / request['file']),
                      'text': request['text'], 'seed': request['seed']}
            if request['language'] == 'en':
                key = (word, effective_phonetic(recipe, word, phonetics[word]))
                source.update(trim=trims[word], phoneme_targets=recipe['phoneme_targets'][word],
                              asr_homophones=recipe.get('asr_homophones', {}).get(word),
                              vowel_rules=recipe.get('vowel_rules', {}).get(word))
                english.setdefault(key, source)
            else:
                chinese.setdefault(request['text'], source)
    return english, chinese


def add_reuse(work, english, chinese):
    recipe = work.recipe()
    for number, entry, lang in work.slots():
        word = entry['word']
        if work.candidates(word, lang):
            continue
        if lang == 'en':
            source = english.get((word, effective_phonetic(recipe, word, entry['phonetic'])))
            if source:
                differing = [field for field, current in [('phoneme_targets', recipe.get('phoneme_targets', {}).get(word)),
                                                          ('asr_homophones', recipe.get('asr_homophones', {}).get(word)),
                                                          ('vowel_rules', recipe.get('vowel_rules', {}).get(word))]
                             if current is not None and current != source[field]]
                if differing:
                    def note(r, word=word, source=source, differing=differing):
                        r.setdefault('batch', {}).setdefault('reuse_rejected', {})[word] = (
                            f'book{work.book}-{source["lesson"]} differs in {", ".join(differing)}')
                    work.update_recipe(note)
                    recipe = work.recipe()
                    continue
        else:
            text = work.chinese_text(recipe, entry)
            source = chinese.get(text) if text else None
        if not source:
            continue
        cid = f'{lang}-{number:02d}-reuse'
        shutil.copyfile(source['file'], work.cands / f'{cid}.wav')
        if stop_required(recipe):
            shutil.copyfile(stop_path(source['file']), stop_path(work.cands / f'{cid}.wav'))
        candidate = {'id': cid, 'word': word, 'number': number, 'language': lang, 'text': source['text'],
                     'take': 'whole', 'seed': source['seed'], 'file': str(work.cands / f'{cid}.wav'),
                     'source': f'reused book{work.book}-{source["lesson"]} {Path(source["file"]).name} sha256 {source["sha256"]}'}
        if lang == 'en':
            candidate['trim'] = source['trim']

            def copy_rules(r, word=word, source=source):
                if word not in r.get('phoneme_targets', {}):
                    r.setdefault('phoneme_targets', {})[word] = source['phoneme_targets']
                    r.setdefault('batch', {}).setdefault('target_sources', {})[word] = f'reused from book{work.book}-{source["lesson"]} recipe'
                for field in ['asr_homophones', 'vowel_rules']:
                    if source[field] is not None:
                        r.setdefault(field, {})[word] = source[field]
            work.update_recipe(copy_rules)
            recipe = work.recipe()
        work.add(candidate)


def job_key(job):
    return f'b{job["book"]}-l{job["lesson"]}-{job["id"]}'


def judge_jobs(tools, jobs, work_root, log):
    if not jobs:
        return 0.0
    folder = Path(tempfile.mkdtemp(prefix='judge-', dir=work_root))
    batch, output = folder / 'jobs.json', folder / 'results.json'
    write_json(batch, [{k: j[k] for k in ['book', 'lesson', 'word', 'language', 'text', 'take', 'file', 'recipe']}
                       | {'id': job_key(j)} | ({'trim': j['trim']} if 'trim' in j else {}) for j in jobs])
    code, seconds = tools.run(tools.review_python, ['scripts/candidate_judge.py', '--jobs', batch, '--output', output,
                                                    '--asr-model', tools.asr_model, '--phoneme-model', tools.phoneme_model,
                                                    '--ffmpeg', tools.ffmpeg], log)
    if code:
        raise SystemExit(f'Candidate judging failed (exit {code}); see {log}')
    results = {r['id']: r for r in json.loads(output.read_text())}
    for job in jobs:
        job['result'] = results[job_key(job)]
    shutil.rmtree(folder)
    return seconds


def synthesize_jobs(tools, jobs, work_root, log):
    if not jobs:
        return 0.0
    folder = Path(tempfile.mkdtemp(prefix='synth-', dir=work_root))
    batch = folder / 'jobs.json'
    write_json(batch, [{k: j[k] for k in ['id', 'language', 'text', 'seed', 'file']} for j in jobs])
    code, seconds = tools.run(tools.voice_python, ['scripts/candidate_synth.py', '--jobs', batch, '--model', tools.tts_model], log)
    if code:
        raise SystemExit(f'Candidate synthesis failed (exit {code}); see {log}')
    shutil.rmtree(folder)
    return seconds


def check_chinese_texts(works):
    from asr_rules import pinyin_syllables

    refused = []
    for work in works:
        recipe = work.recipe()
        for _, entry, lang in work.slots():
            text = work.chinese_text(recipe, entry) if lang == 'zh' else None
            if text is None:
                continue
            try:
                if not pinyin_syllables(text):
                    refused.append(f'book{work.book} lesson {work.lesson} {entry["word"]!r}: {text!r}: no syllables')
            except ValueError as error:
                refused.append(f'book{work.book} lesson {work.lesson} {entry["word"]!r}: {text!r}: {error}')
    if refused:
        raise SystemExit('Chinese texts the pinyin comparison refuses; fix chinese_text before synthesis:\n' + '\n'.join(refused))


def rejudge_saved(tools, works, english, chinese, work_root, log):
    rejudge = []
    for work in works:
        add_reuse(work, english, chinese)
        rejudge += [c for c in work.state['candidates'].values() if work.live(c)]
    seconds = judge_jobs(tools, rejudge, work_root, log)
    for work in works:
        work.prune()
    return seconds


def run_round(tools, works, seeds_per_context, work_root, log):
    """One round of new candidates; None when every slot is resolved or blocked."""
    jobs = []
    for work in works:
        work.state['rounds'] += 1
        jobs += work.new_round(work.state['rounds'], seeds_per_context)
    if not jobs:
        for work in works:
            work.state['rounds'] -= 1
        return None
    refuse_existing_takes(j['file'] for j in jobs)
    synthesis = synthesize_jobs(tools, jobs, work_root, log)
    # Saved before judging: if judging fails, the next start rejudges these takes instead of losing them.
    for work in works:
        work.save()
    judging = judge_jobs(tools, jobs, work_root, log)
    for work in works:
        work.prune()
    return synthesis, judging


def unresolved_report(work):
    recipe = work.recipe()
    items = []
    for _, entry, lang in work.slots():
        if work.chosen(entry['word'], lang, recipe):
            continue
        item = {'word': entry['word'], 'language': lang, 'phonetic': entry['phonetic']}
        reason = work.blocked(recipe, entry, lang)
        if reason:
            item['blocked'] = reason
        else:
            item['phoneme_targets'] = recipe.get('phoneme_targets', {}).get(entry['word'])
            item['candidates'] = [{k: c.get(k) for k in ['id', 'text', 'take', 'seed', 'file', 'source', 'result']}
                                  for c in sorted(work.candidates(entry['word'], lang), key=lambda c: c['order'])]
        items.append(item)
    return items


def finalize(work, tools, log):
    """Assemble the chosen takes, check a staging export, reproduce it from scratch, then publish."""
    book, lesson = work.book, work.lesson
    timings = {}
    choice = {}
    current = work.recipe()
    for number, entry, lang in work.slots():
        choice[(entry['word'], lang)] = work.chosen(entry['word'], lang, current)

    def record_choices(recipe):
        recipe['english_text'], recipe['english_seeds'], recipe['chinese_seeds'] = {}, {}, {}
        sources = {}
        for entry in work.words:
            word = entry['word']
            en, zh = choice[(word, 'en')], choice[(word, 'zh')]
            recipe['english_text'][word] = en['text']
            recipe['english_seeds'][word] = en['seed']
            recipe['chinese_seeds'][word] = zh['seed']
            if zh['text'] != work.chinese_text(recipe, entry):
                raise SystemExit(f'Chosen Chinese take for {word} reads {zh["text"]!r}, the recipe asks for {work.chinese_text(recipe, entry)!r}')
            sources[word] = {'en': en['source'], 'en_margin_nats': en['result']['margin_nats'], 'zh': zh['source']}
        recipe.setdefault('batch', {})['sources'] = sources
    recipe = work.recipe()
    record_choices(recipe)
    trims = {e['word']: choice[(e['word'], 'en')]['result']['trim'] for e in work.words}
    recipe_path, trims_path = work.dir / 'recipe.json', work.dir / 'trims.json'
    write_json(recipe_path, recipe)
    write_json(trims_path, trims)
    raw = work.dir / 'raw'
    if raw.resolve() == (ROOT / recipe['raw_archive']).resolve():
        raise SystemExit(f'Work directory {work.dir} would stage over the raw archive')
    if raw.exists():
        shutil.rmtree(raw)
    raw.mkdir()
    for number, entry, lang in work.slots():
        source = work.candidate_path(choice[(entry['word'], lang)])
        shutil.copyfile(source, raw / raw_name(number, entry['word'], lang))
        if stop_required(recipe):
            shutil.copyfile(stop_path(source), stop_path(raw / raw_name(number, entry['word'], lang)))
    generate = ['scripts/generate_cloned_audio.py', '--book', book, '--lesson', lesson, '--model', tools.tts_model]
    checked = generate + ['--recipe', recipe_path]
    export = checked + ['--trim-json', trims_path, '--finalize-only']
    stage, stage2, repro = work.dir / 'stage', work.dir / 'stage-repro', work.dir / 'raw-repro'
    for path in [stage, stage2, repro]:
        if path.exists():
            shutil.rmtree(path)
    steps = [('manifest', tools.voice_python, checked + ['--synthesize-only', '--raw-dir', raw]),
             ('stage_export', tools.voice_python, export + ['--raw-dir', raw, '--output-public', stage]),
             ('validate', tools.review_python, ['scripts/validate_lesson_audio.py', '--book', book, '--lesson', lesson, '--public-dir', stage,
                                                '--recipe', recipe_path]),
             ('final_asr', tools.review_python, ['scripts/review_cloned_audio.py', '--book', book, '--lesson', lesson, '--mode', 'final',
                                                 '--public-dir', stage, '--recipe', recipe_path, '--offline', '--asr-model', tools.asr_model,
                                                 '--phoneme-model-dir', tools.phoneme_model, '--source-raw-dir', raw,
                                                 '--output', raw / 'review-final.json']),
             ('final_phonemes', tools.review_python, ['scripts/review_phonemes.py', '--model-dir', tools.phoneme_model, '--book', book,
                                                      '--lesson', lesson, '--public-dir', stage, '--recipe', recipe_path, '--source-raw-dir', raw,
                                                      '--output', raw / 'phonemes-final.json']),
             ('reproduce_synthesis', tools.voice_python, checked + ['--synthesize-only', '--raw-dir', repro]),
             ('reproduce_export', tools.voice_python, export + ['--raw-dir', repro, '--output-public', stage2]),
             ('compare_approved', tools.review_python, ['scripts/validate_lesson_audio.py', '--book', book, '--lesson', lesson,
                                                        '--public-dir', stage2, '--recipe', recipe_path, '--compare-approved',
                                                        stage / f'audio/book{book}/lesson-{lesson}/generation.json'])]
    for name, python, args in steps:
        code, timings[name] = tools.run(python, args, log)
        if code:
            return {'status': 'final_check_failed', 'step': name, 'exit_code': code, 'log': str(log)}
    raw_files = sorted(p.name for p in raw.glob('*-raw.wav'))
    differing = [name for name in raw_files if sha(raw / name) != sha(repro / name)
                 or (stop_required(recipe) and read_stop(raw / name) != read_stop(repro / name))]
    if differing:
        return {'status': 'final_check_failed', 'step': 'reproduce_raw_bytes', 'differing': differing}
    archive_raw = ROOT / recipe['raw_archive']
    if archive_raw.exists():
        raise SystemExit(f'{archive_raw} already exists; remove it only if it belongs to this unpublished lesson')
    write_json(work.recipe_path, recipe)
    if sha(work.recipe_path) != sha(recipe_path):
        raise SystemExit(f'{work.recipe_path} differs from the recipe the final checks ran on')
    write_json(ROOT / recipe['trim_file'], trims)
    shutil.copytree(raw, archive_raw)
    code, timings['publish'] = tools.run(tools.voice_python, generate + ['--finalize-only'], log)
    if code:
        raise SystemExit(f'Publishing failed after all checks passed (exit {code}); see {log}')
    approved = stage / f'audio/book{book}/lesson-{lesson}/generation.json'
    code, timings['publish_compare'] = tools.run(tools.review_python, ['scripts/validate_lesson_audio.py', '--book', book,
                                                                       '--lesson', lesson, '--compare-approved', approved], log)
    if code:
        raise SystemExit(f'Published files differ from the checked staging export (exit {code}); see {log}')
    manifest = json.loads((ROOT / f'public/audio/book{book}/lesson-{lesson}/generation.json').read_text())
    write_json(work.archive / 'reproduction-check.json', {
        'book': book, 'lesson': lesson, 'clips': len(manifest['clips']), 'full_audio': manifest['full_audio'],
        'result': 'fresh synthesis of every request reproduced the archived raw files byte for byte; '
                  'its export matched the checked staging export clip for clip'})
    lessons_js_add(book, lesson, recipe['title'])
    return {'status': 'published', 'recipe_sha256': sha(recipe_path),
            'timings_seconds': {k: round(v, 1) for k, v in timings.items()}}


def lesson_counts(work):
    return {'slots': len(work.slots()),
            'reused': sum(1 for _, e, l in work.slots() if (c := work.chosen(e['word'], l)) and c['id'].endswith('reuse')),
            'candidates_synthesized': sum(1 for c in work.state['candidates'].values() if not c['id'].endswith('reuse'))}


def report_unresolved(work, unresolved):
    write_json(work.archive / 'batch-unresolved.json', {'book': work.book, 'lesson': work.lesson, 'items': unresolved,
                                                        'candidate_dir': str(work.cands)})
    return {'status': 'unresolved', **lesson_counts(work), 'unresolved': [f'{i["word"]} {i["language"]}' for i in unresolved],
            'report': str(work.archive / 'batch-unresolved.json')}


def publish(work, tools, log):
    """Finalize a lesson whose every slot has a chosen take; on success its work directory is removed."""
    lesson_started = time.time()
    counts = lesson_counts(work)
    (work.archive / 'batch-unresolved.json').unlink(missing_ok=True)
    result = finalize(work, tools, log)
    result.update(counts)
    result['finalize_seconds'] = round(time.time() - lesson_started, 1)
    if result['status'] == 'published':
        recipe = work.recipe()
        write_json(work.archive / 'review-summary.json', {
            'book': work.book, 'lesson': work.lesson, 'voice_id': VOICE_ID, 'words': len(work.words),
            'clips': len(work.words) * 3, 'review_rules': 2, 'automatic_review': True, 'human_listening_review': False,
            'final_rules': 'review_rules 2: R1 homophone, R2 split compound, R3 CTC margin >= 1 nat with declared vowel_rules or gate A, R4 tone pinyin, no energy outside speech',
            'final_asr_failures': [], 'final_phoneme_failures': [], 'final_checks_pass': True,
            'final_checks_recipe_sha256': result.pop('recipe_sha256'),
            'reproduction_all_files_identical': True,
            'selection': recipe['batch']['sources'], 'batch_counts': counts,
            'generated_chinese_text': recipe['batch'].get('generated_chinese_text', [])})
        shutil.rmtree(work.dir)
    return result


def publish_resolved(works, tools, log, lessons):
    """Finalize every lesson with no unresolved slot and return the lessons still waiting for candidates."""
    waiting = []
    for work in works:
        if unresolved_report(work):
            waiting.append(work)
        else:
            lessons[work.lesson] = publish(work, tools, log)
    return waiting


def run_batch(tools, works, english, chinese, rounds, seeds_per_context, work_root, log):
    seconds = {'synthesis': 0.0, 'judging': 0.0}
    lessons = {}
    seconds['judging'] += rejudge_saved(tools, works, english, chinese, work_root, log)
    works = publish_resolved(works, tools, log, lessons)
    for _ in range(rounds):
        if not works:
            break
        spent = run_round(tools, works, seeds_per_context, work_root, log)
        if spent is None:
            break
        seconds['synthesis'] += spent[0]
        seconds['judging'] += spent[1]
        works = publish_resolved(works, tools, log, lessons)
    for work in works:
        lessons[work.lesson] = report_unresolved(work, unresolved_report(work))
    return dict(sorted(lessons.items())), seconds


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--book', type=int, choices=[1, 2], required=True)
    parser.add_argument('--lessons', required=True, help='e.g. 4-10 or 4,6,8')
    parser.add_argument('--rounds', type=int, default=4, help='New candidate rounds per run')
    parser.add_argument('--seeds-per-context', type=int, default=1)
    parser.add_argument('--titles', type=Path, help='JSON {lesson: title}; defaults to words/nce_book{B}_titles.json')
    parser.add_argument('--work-root', type=Path, default=WORK_ROOT)
    args = parser.parse_args()
    started = time.time()
    tools = Tools(TOOLS)
    titles_path = args.titles or ROOT / f'words/nce_book{args.book}_titles.json'
    titles = json.loads(titles_path.read_text())
    args.work_root.mkdir(parents=True, exist_ok=True)
    args.work_root = check_work_root(args.work_root)
    log = args.work_root / f'batch-book{args.book}-{args.lessons}.log'
    works = [LessonWork(args.book, lesson, args.work_root, titles, f'book {args.book} lessons {args.lessons}')
             for lesson in parse_lessons(args.lessons)]
    check_chinese_texts(works)
    english, chinese = reuse_index(args.book)
    report = {'book': args.book, 'log': str(log)}
    report['lessons'], seconds = run_batch(tools, works, english, chinese, args.rounds, args.seeds_per_context, args.work_root, log)
    report['seconds'] = {**{k: round(v, 1) for k, v in seconds.items()}, 'total': round(time.time() - started, 1)}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if any(v['status'] != 'published' for v in report['lessons'].values()):
        sys.exit(1)


if __name__ == '__main__':
    main()
