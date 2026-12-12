#!/usr/bin/env python3
"""Generate a Read Alone lesson using the saved teacher voice on Apple Silicon."""

import argparse
from contextlib import nullcontext
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

from clip_processing import stop_record, stop_required, write_stop
from voice_prompt import select_profile, prompt_metadata, cached_voice_prompt, verify_model_files

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / 'public'
MODEL = 'mlx-community/Qwen3-TTS-12Hz-1.7B-Base-8bit'
PARTS = {'n.': '名词', 'v.': '动词', 'adj.': '形容词', 'adv.': '副词', 'prep.': '介词',
         'pron.': '代词', 'conj.': '连词', 'num.': '数词', 'int.': '感叹词', 'modal v': '情态动词'}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def default_chinese_text(word):
    return f"{PARTS.get(word['pos'], word['pos'])}，{word['meaning']}。"


def default_english_text(word):
    # Part-of-speech context disambiguates close; extract only the final word.
    part = {'n.': 'noun', 'v.': 'verb', 'adj.': 'adjective', 'adv.': 'adverb',
            'prep.': 'preposition', 'pron.': 'pronoun', 'conj.': 'conjunction',
            'num.': 'numeral', 'modal v': 'modal verb'}.get(word['pos'], 'word')
    return f"The {part}: {word['word']}."


def request_texts(word, recipe):
    chinese = {'text': recipe.get('chinese_text', {}).get(word['word'], default_chinese_text(word))}
    if word['word'] in recipe.get('chinese_text', {}):
        chinese.update(chinese_text_override=True, default_text=default_chinese_text(word))
    return {'en': {'text': recipe.get('english_text', {}).get(word['word'], default_english_text(word))}, 'zh': chinese}


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
    temporary.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--book', type=int, choices=[1, 2], default=2)
    parser.add_argument('--lesson', type=int, required=True)
    parser.add_argument('--title', help='Lesson title for the web player')
    parser.add_argument('--voice-profile', type=Path, help='Defaults to voices/selection.json for the requested lesson')
    parser.add_argument('--recipe', type=Path, help='Per-lesson prompts, title and trim settings')
    parser.add_argument('--output-public', type=Path, default=PUBLIC, help='Use a staging public directory for review or reproduction')
    parser.add_argument('--model', default=MODEL)
    parser.add_argument('--raw-dir', type=Path)
    parser.add_argument('--trim-json', type=Path, help='English word time ranges in raw recordings')
    parser.add_argument('--only', nargs='+', help='Synthesize only these vocabulary items')
    parser.add_argument('--language', choices=['en', 'zh', 'all'], default='all', help='Languages to synthesize')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--synthesize-only', action='store_true')
    mode.add_argument('--finalize-only', action='store_true')
    args = parser.parse_args()

    if args.voice_profile is None:
        explicit_recipe = json.loads(args.recipe.read_text()) if args.recipe else {}
        args.voice_profile = (ROOT / explicit_recipe['voice_profile'] if explicit_recipe.get('voice_profile')
                              else select_profile(args.book, args.lesson))
    profile = json.loads(args.voice_profile.read_text())
    processing = profile['processing']
    synthesis = profile['synthesis']
    conditioning = synthesis.get('conditioning', {'en': 'icl', 'zh': 'icl'})
    if set(conditioning) != {'en', 'zh'} or any(value not in {'icl', 'speaker_only'} for value in conditioning.values()):
        raise SystemExit('conditioning must select icl or speaker_only for en and zh')
    recipe_path = args.recipe or ROOT / f"voices/{profile['id']}/recipes/book{args.book}-{args.lesson}.json"
    if not recipe_path.exists():
        raise SystemExit(f'Recipe not found: {recipe_path}')
    recipe = json.loads(recipe_path.read_text())
    if recipe['book'] != args.book or recipe['lesson'] != args.lesson:
        raise SystemExit('Recipe does not match the requested lesson')
    if recipe.get('voice_profile') and (ROOT / recipe['voice_profile']).resolve() != args.voice_profile.resolve():
        raise SystemExit('Recipe voice profile does not match the requested voice')
    model_id = profile['model']['id']
    output_public = args.output_public.resolve()
    seed_base = recipe.get('seed_base', args.lesson * 100)

    import numpy as np
    import soundfile as sf

    raw_dir = args.raw_dir or (ROOT / recipe['raw_archive'] if recipe.get('raw_archive') else None)
    if raw_dir is None:
        raise SystemExit('Provide --raw-dir or a recipe raw_archive')
    raw_dir.mkdir(parents=True, exist_ok=True)
    entries = [w for w in json.loads((ROOT / 'words/nce_words.json').read_text())
               if w['book'] == args.book and w['lesson_seq'] == args.lesson]
    if not entries:
        raise SystemExit('No words for this lesson')
    if args.only and (not args.synthesize_only or set(args.only) - {w['word'] for w in entries}):
        raise SystemExit('--only requires --synthesize-only and exact lesson words')
    if args.language != 'all' and not args.synthesize_only:
        raise SystemExit('--language requires --synthesize-only')
    english_seeds = recipe.get('english_seeds', {})
    if set(english_seeds) - {w['word'] for w in entries} or any(type(s) is not int or s < 0 for s in english_seeds.values()):
        raise SystemExit('english_seeds must map lesson words to nonnegative integers')
    chinese_seeds = recipe.get('chinese_seeds', {})
    if set(chinese_seeds) - {w['word'] for w in entries} or any(type(s) is not int or s < 0 for s in chinese_seeds.values()):
        raise SystemExit('chinese_seeds must map lesson words to nonnegative integers')
    chinese_trims = recipe.get('chinese_trims', {})
    if set(chinese_trims) - {w['word'] for w in entries} or any(
            type(t) is not list or len(t) != 2 or not all(type(x) in (int, float) for x in t) for t in chinese_trims.values()):
        raise SystemExit('chinese_trims must map lesson words to [start, end] in seconds of the Chinese raw take')
    for field in ['english_text', 'chinese_text']:
        texts = recipe.get(field, {})
        if set(texts) - {w['word'] for w in entries} or any(type(t) is not str or not t.strip() for t in texts.values()):
            raise SystemExit(f'{field} must map lesson words to nonempty strings')
    references = {lang: {k: ref[k] for k in ['file', 'text']} for lang, ref in profile['references'].items()}
    prompt = prompt_metadata(profile) if profile['feature_files'].get('prompt_cache') else None
    for lang, ref in references.items():
        ref['sha256'] = profile['references'][lang]['sha256'] if prompt else sha(PUBLIC / ref['file'])
        if ref['sha256'] != profile['references'][lang]['sha256']:
            raise SystemExit(f'Reference audio checksum differs: {ref["file"]}')
    requests = []
    for number, word in enumerate(entries, 1):
        slug = re.sub(r'[^a-z0-9]+', '-', word['word'].lower()).strip('-')
        prefix = f'{number:02d}-{slug}'
        texts = request_texts(word, recipe)
        for lang in ['en', 'zh']:
            request = {'file': f'{prefix}-{lang}-raw.wav', 'word': word['word'], 'language': lang, **texts[lang]}
            seeds = english_seeds if lang == 'en' else chinese_seeds
            if word['word'] in seeds:
                request['seed'] = seeds[word['word']]
            elif prompt:
                request['seed'] = seed_base + len(requests)
            requests.append(request)
    synthesis_requests = [(i, r) for i, r in enumerate(requests)
                          if (not args.only or r['word'] in args.only)
                          and (args.language == 'all' or r['language'] == args.language)]
    job = {'model': model_id, 'references': references,
           'requests': [r for _, r in synthesis_requests] if args.synthesize_only else requests}
    if prompt:
        job.update(voice_id=profile['id'], voice_prompt={'file': prompt['file'], 'sha256': prompt['sha256']},
                   synthesis={**synthesis, 'seed_base': seed_base})
    job_path = raw_dir / 'raw-generation.json'
    previous = json.loads(job_path.read_text()) if job_path.exists() else None
    if previous and previous != job:
        raise SystemExit('Raw cache belongs to different inputs; choose another --raw-dir')
    if not args.finalize_only:
        import mlx.core as mx
        from mlx_audio.tts.utils import load_model
        write_json(job_path, job)
        print('Loading voice clone model', args.model, flush=True)
        if prompt:
            verify_model_files(profile, args.model)
        model = load_model(args.model)
        context = cached_voice_prompt(model, profile, prompt) if prompt else nullcontext({})
        with context as cached_references:
            for number, request in synthesis_requests:
                target = raw_dir / request['file']
                if target.exists():
                    print('Reusing', target.name, flush=True)
                    continue
                ref = references[request['language']]
                mx.random.seed(request.get('seed', seed_base + number))
                results = list(model.generate(
                    text=request['text'], lang_code='English' if request['language'] == 'en' else 'Chinese',
                    ref_audio=cached_references.get(request['language'], str(PUBLIC / ref['file'])),
                    ref_text=ref['text'] if conditioning[request['language']] == 'icl' else None,
                    temperature=synthesis['temperature'], top_p=synthesis['top_p'], max_tokens=synthesis['max_tokens'], verbose=False,
                ))
                samples = np.concatenate([np.asarray(result.audio) for result in results])
                if not np.isfinite(samples).all() or len(samples) < model.sample_rate * .15:
                    raise RuntimeError(f'Invalid synthesized clip: {target.name}')
                if stop_required(recipe):
                    write_stop(target, stop_record(results, synthesis['max_tokens']))
                temporary = target.with_suffix('.tmp.wav')
                sf.write(temporary, samples, model.sample_rate, subtype='PCM_16')
                temporary.replace(target)
                print('Synthesized', target.name, round(len(samples) / model.sample_rate, 3), 'seconds', flush=True)
                mx.clear_cache()
        if args.synthesize_only:
            return
    if not job_path.exists() or json.loads(job_path.read_text()) != job:
        raise SystemExit('Missing matching synthesis manifest')
    trim_path = args.trim_json or (ROOT / recipe['trim_file'] if recipe.get('trim_file') else None)
    trims = json.loads(trim_path.read_text()) if trim_path else {}
    missing = [w['word'] for w in entries if w['word'] not in trims]
    if missing:
        raise SystemExit('Provide --trim-json with target word intervals: ' + ', '.join(missing))
    import imageio_ffmpeg
    from lesson_audio import build_full_audio
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    output = output_public / f'audio/book{args.book}' / f'lesson-{args.lesson}'
    output.mkdir(parents=True, exist_ok=True)
    clips = []
    words = []
    for number, word in enumerate(entries):
        english, chinese = requests[number * 2:number * 2 + 2]
        prefix = english['file'].removesuffix('-en-raw.wav')
        audio = {}
        for kind, request, speed in [('slow', english, processing['english_speeds']['slow']),
                                     ('normal', english, processing['english_speeds']['normal']),
                                     ('meaning', chinese, processing['chinese_speed'])]:
            raw_path = raw_dir / request['file']
            samples, rate = sf.read(raw_path, dtype='float32')
            interval = trims.get(word['word']) if kind != 'meaning' else chinese_trims.get(word['word'])
            if interval:
                start, end = interval
                if not 0 <= start < end <= len(samples) / rate:
                    raise ValueError(f'Invalid trim for {word["word"]}')
                samples = samples[round(start * rate):round(end * rate)]
            # Retain 90 ms around speech and pad the onset to protect initial consonants.
            frame = max(1, round(rate * processing['rms_frame_seconds']))
            rms = np.sqrt(np.mean(samples[:len(samples) // frame * frame].reshape(-1, frame) ** 2, axis=1))
            active = np.flatnonzero(rms > max(float(np.max(rms)) * processing['rms_relative_threshold'], processing['rms_absolute_threshold']))
            if not len(active):
                raise RuntimeError(f'Silent clip: {raw_path.name}')
            start = max(0, int(active[0]) * frame - round(rate * processing['speech_margin_seconds']['before']))
            end = min(len(samples), (int(active[-1]) + 1) * frame + round(rate * processing['speech_margin_seconds']['after']))
            samples = samples[start:end]
            peak = float(np.max(np.abs(samples)))
            samples *= min(processing['peak_target'] / peak, processing['max_gain'])
            fade = min(round(rate * processing['edge_fade_seconds']), len(samples) // 4)
            samples[:fade] *= np.linspace(0, 1, fade)
            samples[-fade:] *= np.linspace(1, 0, fade)
            samples = np.pad(samples, (round(rate * processing['padding_seconds']['before']), round(rate * processing['padding_seconds']['after'])))
            target = output / f'{prefix}-teacher-{kind}.wav'
            with tempfile.TemporaryDirectory(prefix='read-alone-audio-') as processing_dir:
                temporary = Path(processing_dir) / 'processed.wav'
                sf.write(temporary, samples, rate, subtype='PCM_16')
                result = subprocess.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-y', '-i', str(temporary),
                                         '-af', f'atempo={speed}', '-ac', '1', '-ar', '24000', '-c:a', 'pcm_s16le', str(target)],
                                        capture_output=True, text=True)
            if result.returncode:
                raise RuntimeError(result.stderr)
            final, sr = sf.read(target)
            if sr != 24000 or not np.isfinite(final).all() or np.max(np.abs(final)) >= .999:
                raise RuntimeError(f'Invalid final clip: {target.name}')
            relative = target.relative_to(output_public).as_posix()
            audio[kind] = relative
            clips.append({'file': relative, 'text': word['word'] if kind != 'meaning' else request['text'],
                          'voice': profile['id'], 'language': request['language'], 'speed': speed,
                          'duration': round(len(final) / sr, 3), 'sha256': sha(target),
                          'synthesis_text': request['text'], 'raw_sha256': sha(raw_path), 'word_interval': interval,
                          **({k: request[k] for k in ['chinese_text_override', 'default_text']}
                             if kind == 'meaning' and request.get('chinese_text_override') else {})})
        words.append({'id': f'book{args.book}-{args.lesson}-{number + 1:02d}', **{k: word[k] for k in ['word', 'phonetic', 'pos', 'meaning']}, 'audio': audio})
    lesson = {'book': args.book, 'lesson': args.lesson, 'title': args.title or recipe.get('title', '单词跟读'),
              'voices': {'english': profile['id'], 'chinese': profile['id']},
              'voice_labels': profile.get('voice_labels', {'english': '老师音色慢读', 'chinese': '老师音色普通话'}),
              'model': model_id, 'words': words}
    full = build_full_audio(lesson, output_public, processing['gap_seconds'])
    manifest = {**job, 'license': 'Apache-2.0 (model); MIT (MLX Audio)', 'runtime': 'mlx-audio==0.6.3',
                'voice_profile': args.voice_profile.resolve().relative_to(ROOT).as_posix(),
                'synthesis': {**synthesis, 'seed_base': seed_base},
                'processing': {'english_speeds': list(processing['english_speeds'].values()), 'preserve_pitch': True,
                               'gap_seconds': processing['gap_seconds'], 'edge_fade_seconds': processing['edge_fade_seconds']},
                'clips': clips, 'full_audio': {'file': full.relative_to(output_public).as_posix(), 'sha256': sha(full)}}
    write_json(output / 'generation.json', manifest)
    write_json(output_public / f'data/book{args.book}' / f'lesson-{args.lesson}.json', lesson)
    print('Saved', len(clips), 'clips and', full, flush=True)


if __name__ == '__main__':
    main()
