#!/usr/bin/env python3
"""Validate a lesson's WAVs, hashes, references and full playback sequence."""

import argparse
import hashlib
import json
from pathlib import Path
import wave

from generate_cloned_audio import request_texts
from voice_prompt import prompt_metadata

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--book', type=int, choices=[1, 2], default=2)
    parser.add_argument('--lesson', type=int, required=True)
    parser.add_argument('--public-dir', type=Path, default=ROOT / 'public')
    parser.add_argument('--recipe', type=Path, help='Per-lesson recipe; defaults to the voice profile recipe for this lesson')
    parser.add_argument('--compare-approved', type=Path, help='Compare every recording to an approved generation.json')
    args = parser.parse_args()
    public = args.public_dir
    lesson = json.loads((public / f'data/book{args.book}/lesson-{args.lesson}.json').read_text())
    manifest = json.loads((public / f'audio/book{args.book}/lesson-{args.lesson}/generation.json').read_text())
    entries = [w for w in json.loads((ROOT / 'words/nce_words.json').read_text())
               if w['book'] == args.book and w['lesson_seq'] == args.lesson]
    assert entries and len(lesson['words']) == len(entries), 'Lesson word count differs'
    recipe_path = args.recipe or ROOT / f"voices/{lesson['voices']['chinese']}/recipes/book{args.book}-{args.lesson}.json"
    recipe = json.loads(recipe_path.read_text())
    assert lesson['book'] == recipe['book'] == args.book, 'Book differs between lesson, recipe and arguments'
    assert lesson['lesson'] == recipe['lesson'] == args.lesson, 'Lesson differs between lesson, recipe and arguments'
    profile = json.loads((ROOT / manifest['voice_profile']).read_text())
    assert set(lesson['voices'].values()) == {profile['id']}, 'Lesson voice differs from profile'
    if recipe.get('voice_profile'):
        assert recipe['voice_profile'] == manifest['voice_profile'], 'Recipe voice differs from manifest'
    prompt = prompt_metadata(profile) if profile['feature_files'].get('prompt_cache') else None
    if prompt:
        assert manifest['voice_prompt'] == {'file': prompt['file'], 'sha256': prompt['sha256']}, 'Voice cache differs'
        assert manifest['references'] == profile['references'], 'Cached reference identity differs'
        assert manifest['synthesis'] == {**profile['synthesis'], 'seed_base': recipe.get('seed_base', args.lesson * 100)}, 'Synthesis settings differ'
    for field in ['english_text', 'chinese_text']:
        assert not set(recipe.get(field, {})) - {w['word'] for w in entries}, f'{field} names words outside the lesson'
    requests = {(r['word'], r['language']): r for r in manifest['requests']}
    assert len(manifest['requests']) == len(requests) == len(entries) * 2, 'Request count differs'
    clips = {clip['file']: clip for clip in manifest['clips']}
    assert len(clips) == len(entries) * 3, 'Clip count differs'
    if not prompt:
        for ref in manifest['references'].values():
            assert digest(ROOT / 'public' / ref['file']) == ref['sha256'], 'Reference differs'
    audio = {}
    lesson_dir = (public / f'audio/book{args.book}/lesson-{args.lesson}').resolve()
    for number, (word, source) in enumerate(zip(lesson['words'], entries)):
        for field in ['word', 'phonetic', 'pos', 'meaning']:
            assert word[field] == source[field], f'Word data differs: {field}'
        assert set(word['audio']) == {'slow', 'normal', 'meaning'}
        texts = request_texts(source, recipe)
        text_fields = ['text', 'chinese_text_override', 'default_text']
        for lang in ['en', 'zh']:
            request = requests[(source['word'], lang)]
            assert {k: request[k] for k in text_fields if k in request} == texts[lang], f'Request text differs: {source["word"]} {lang}'
            if prompt:
                seed_field = 'english_seeds' if lang == 'en' else 'chinese_seeds'
                seed = recipe.get(seed_field, {}).get(source['word'], recipe.get('seed_base', args.lesson * 100) + number * 2 + (lang == 'zh'))
                assert request['seed'] == seed, f'Request seed differs: {source["word"]} {lang}'
        for kind in ['slow', 'normal']:
            assert clips[word['audio'][kind]]['synthesis_text'] == texts['en']['text'], f'English text differs: {source["word"]}'
        meaning = clips[word['audio']['meaning']]
        assert meaning['text'] == meaning['synthesis_text'], f'Chinese text differs: {source["word"]}'
        assert {k: meaning[k] for k in text_fields if k in meaning} == texts['zh'], f'Chinese text differs: {source["word"]}'
        for path in word['audio'].values():
            assert path.startswith(f'audio/book{args.book}/lesson-{args.lesson}/'), f'Audio path outside the lesson: {path}'
            file = public / path
            assert file.resolve().is_relative_to(lesson_dir), f'Audio path resolves outside the lesson: {path}'
            assert clips[path]['voice'] == profile['id'], f'Clip voice differs: {path}'
            assert digest(file) == clips[path]['sha256'], f'Checksum differs: {path}'
            with wave.open(str(file), 'rb') as wav:
                assert (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) == (1, 2, 24000)
                assert wav.getnframes() >= 2400, f'Clip too short: {path}'
                assert abs(wav.getnframes() / 24000 - clips[path]['duration']) <= .001
                audio[path] = wav.readframes(wav.getnframes())
        assert len(audio[word['audio']['slow']]) > len(audio[word['audio']['normal']])
    gap = b'\0\0' * int(24000 * manifest['processing']['gap_seconds'])
    expected = b''.join(piece for w in lesson['words'] for piece in
                        [audio[w['audio']['slow']], audio[w['audio']['meaning']], gap,
                         audio[w['audio']['normal']], gap])
    full_record = manifest['full_audio']
    assert full_record['file'].startswith(f'audio/book{args.book}/lesson-{args.lesson}/'), 'Full recording outside the lesson'
    full = public / full_record['file']
    assert full.resolve().is_relative_to(lesson_dir), 'Full recording resolves outside the lesson'
    assert digest(full) == full_record['sha256'], 'Full recording checksum differs'
    with wave.open(str(full), 'rb') as wav:
        assert (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) == (1, 2, 24000)
        assert wav.readframes(wav.getnframes()) == expected, 'Playback order or gaps differ'
        duration = wav.getnframes() / 24000
    if args.compare_approved:
        approved = json.loads(args.compare_approved.read_text())
        assert {c['file']: c['sha256'] for c in approved['clips']} == {k: v['sha256'] for k, v in clips.items()}, 'Approved clips differ'
        assert approved['full_audio']['sha256'] == full_record['sha256'], 'Approved full recording differs'
    print(json.dumps({'book': args.book, 'lesson': args.lesson, 'words': len(entries), 'clips': len(clips),
                      'duration_seconds': duration, 'format': '24 kHz mono PCM16',
                      'hashes_and_playback_sequence': 'verified', 'approved_audio_identical': bool(args.compare_approved)}))


if __name__ == '__main__':
    main()
