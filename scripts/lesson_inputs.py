"""Shared loaders that tie a lesson's word list, lesson JSON and recipe to one book and lesson."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def lesson_entries(book, lesson):
    entries = [w for w in json.loads((ROOT / 'words/nce_words.json').read_text())
               if w['book'] == book and w['lesson_seq'] == lesson]
    if not entries:
        raise SystemExit(f'No words for book {book} lesson {lesson}')
    return entries


def load_lesson(public_dir, book, lesson):
    data = json.loads((public_dir / f'data/book{book}/lesson-{lesson}.json').read_text())
    if data['book'] != book or data['lesson'] != lesson:
        raise SystemExit(f'Lesson JSON is book {data["book"]} lesson {data["lesson"]}, expected book {book} lesson {lesson}')
    words = [w['word'] for w in data['words']]
    duplicates = sorted({w for w in words if words.count(w) > 1})
    if duplicates:
        raise SystemExit(f'Lesson JSON repeats words: {duplicates}')
    expected = {w['word'] for w in lesson_entries(book, lesson)}
    if set(words) != expected:
        raise SystemExit(f'Lesson JSON words differ from book {book} lesson {lesson}: '
                         f'missing {sorted(expected - set(words))}, extra {sorted(set(words) - expected)}')
    return data


def load_manifest(public_dir, book, lesson):
    return json.loads((public_dir / f'audio/book{book}/lesson-{lesson}/generation.json').read_text())


def load_recipe(book, lesson, voice_id, recipe_path=None):
    path = recipe_path or ROOT / f'voices/{voice_id}/recipes/book{book}-{lesson}.json'
    recipe = json.loads(Path(path).read_text())
    if recipe['book'] != book or recipe['lesson'] != lesson:
        raise SystemExit(f'Recipe {path} is book {recipe["book"]} lesson {recipe["lesson"]}, expected book {book} lesson {lesson}')
    check_homophones(recipe, path)
    if recipe['book'] == 1 and recipe.get('review_rules') == 2:
        from batch_recipe import check_targets
        for word, targets in recipe.get('phoneme_targets', {}).items():
            check_targets(word, targets)
    return recipe


def check_homophones(recipe, path):
    for word, rule in recipe.get('asr_homophones', {}).items():
        if type(rule) is not dict or set(rule) - {'homophones', 'exact', 'ipa'}:
            raise SystemExit(f'{path}: asr_homophones.{word} must be an object with homophones, exact and ipa only')
        if type(rule.get('homophones')) is not list or not rule['homophones'] or not all(
                type(h) is str and h.strip() for h in rule['homophones']):
            raise SystemExit(f'{path}: asr_homophones.{word}.homophones must be a nonempty list of strings')
        if 'exact' in rule and type(rule['exact']) is not bool:
            raise SystemExit(f'{path}: asr_homophones.{word}.exact must be true or false')
        if rule.get('exact') and type(rule.get('ipa')) is not dict:
            raise SystemExit(f'{path}: asr_homophones.{word} is exact and needs ipa')
        if 'ipa' in rule and not rule.get('exact'):
            raise SystemExit(f'{path}: asr_homophones.{word} declares ipa without exact')


def check_raw_words(manifest, book, lesson):
    requested = {r['word'] for r in manifest['requests']}
    expected = {w['word'] for w in lesson_entries(book, lesson)}
    if requested != expected:
        raise SystemExit(f'Raw requests differ from book {book} lesson {lesson} words: '
                         f'missing {sorted(expected - requested)}, extra {sorted(requested - expected)}')



def raw_take(manifest, recipe, raw_dir, word, language, clip):
    """Raw take an exported clip was cut from; raw_dir defaults to the recipe raw_archive, and the take must match the
    manifest checksum."""
    import hashlib

    files = [r['file'] for r in manifest['requests'] if r['word'] == word and r['language'] == language]
    if len(files) != 1:
        raise SystemExit(f'Manifest lists {len(files)} {language} raw takes for {word}')
    path = (Path(raw_dir) if raw_dir else ROOT / recipe['raw_archive']) / files[0]
    if hashlib.sha256(path.read_bytes()).hexdigest() != clip['raw_sha256']:
        raise SystemExit(f'{path} is not the raw take {clip["file"]} was exported from')
    return path


def take_stop(manifest, recipe, raw_dir, word, language, clip):
    from clip_processing import read_stop

    return read_stop(raw_take(manifest, recipe, raw_dir, word, language, clip))


def raw_source(manifest, recipe, raw_dir, word, clip):
    """Loader of the raw English take and the trim an exported clip was cut from."""
    def load():
        import soundfile as sf

        path = raw_take(manifest, recipe, raw_dir, word, 'en', clip)
        samples, rate = sf.read(path, dtype='float32')
        # The export cuts a take without a trim as a whole.
        trim = clip['word_interval'] or [0, len(samples) / rate]
        return {'samples': samples, 'rate': rate, 'trim': trim}
    return load


def review_rules(recipe):
    """1 keeps the original judgment, 2 enables R1–R4; a recipe without the field uses 1."""
    if 'review_rules' not in recipe:
        version = 1
    else:
        version = recipe['review_rules']
        if type(version) is not int or version not in (1, 2):
            raise SystemExit(f'Unsupported review_rules {version!r} in book {recipe["book"]} lesson {recipe["lesson"]}')
    if version == 1:
        print(f'按旧规则判定：book {recipe["book"]} lesson {recipe["lesson"]} 的配方未启用 review_rules 2', flush=True)
    return version


def file_sha256(path):
    import hashlib

    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def final_checks_current(summary, recipe_path):
    """final_checks_pass counts only when the final checks ran on the recipe as it is now."""
    return summary.get('final_checks_pass') is True and summary.get('final_checks_recipe_sha256') == file_sha256(recipe_path)


def book1_recipe_evidence(lesson_name):
    """{recipe_sha256} to store with evidence taken from a published book 1 lesson."""
    return {'recipe_sha256': file_sha256(ROOT / f'voices/uploaded-teacher-20261207/recipes/{lesson_name}.json')}


def check_recipe_evidence(entry, where):
    """Evidence from a book 1 lesson holds only while that lesson keeps the recipe it was taken under and its final checks
    pass on it."""
    if entry.get('reference_set'):
        from fixed_references import check_fixed_reference
        check_fixed_reference(entry, ROOT)
        return
    voice = ROOT / 'voices/uploaded-teacher-20261207'
    recipe = voice / f'recipes/{entry["lesson"]}.json'
    if 'recipe_sha256' not in entry:
        raise SystemExit(f'{where}: {entry["lesson"]} {entry["word"]} has no recipe_sha256')
    if file_sha256(recipe) != entry['recipe_sha256']:
        raise SystemExit(f'{where}: the recipe of {entry["lesson"]} changed since {entry["word"]} was taken as evidence')
    if not final_checks_current(json.loads((voice / f'lessons/{entry["lesson"]}/review-summary.json').read_text()), recipe):
        raise SystemExit(f'{where}: {entry["lesson"]} final checks do not pass on its current recipe')


def final_phoneme_records(book, lesson, public_dir=ROOT / 'public'):
    """{(word, kind): clip} from the archived phonemes-final.json; every clip must describe the published file."""
    report_path = ROOT / f'voices/uploaded-teacher-20261207/lessons/book{book}-{lesson}/raw/phonemes-final.json'
    report = json.loads(report_path.read_text())
    if report.get('book', book) != book or report.get('lesson') != lesson:
        raise SystemExit(f'{report_path} is not the report of book {book} lesson {lesson}')
    records = {}
    for clip in report['clips']:
        path = public_dir / f'audio/book{book}/lesson-{lesson}' / clip['file']
        if file_sha256(path) != clip['sha256']:
            raise SystemExit(f'{report_path} describes {clip["file"]} before its current audio')
        if 'phoneme_pass_by' not in clip:
            raise SystemExit(f'{report_path}: {clip["word"]} {clip["kind"]} has no phoneme_pass_by')
        records[(clip['word'], clip['kind'])] = clip
    return records
