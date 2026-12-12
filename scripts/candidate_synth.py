#!/usr/bin/env python3
"""Synthesize batch candidates with the saved voice prompt; one model process for the whole job list."""

import argparse
import json
from pathlib import Path

from clip_processing import refuse_existing_takes, stop_record, write_stop
from generate_cloned_audio import PUBLIC, ROOT
from voice_prompt import cached_voice_prompt, prompt_metadata, verify_model_files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jobs', type=Path, required=True, help='JSON list of {id, language, text, seed, file}')
    parser.add_argument('--model', required=True)
    parser.add_argument('--voice-profile', type=Path, default=ROOT / 'voices/uploaded-teacher-20261207/profile.json')
    args = parser.parse_args()
    import mlx.core as mx
    import numpy as np
    import soundfile as sf
    from mlx_audio.tts.utils import load_model

    jobs = json.loads(args.jobs.read_text())
    refuse_existing_takes(job['file'] for job in jobs)
    profile = json.loads(args.voice_profile.read_text())
    synthesis = profile['synthesis']
    conditioning = synthesis['conditioning']
    references = profile['references']
    prompt = prompt_metadata(profile)
    verify_model_files(profile, args.model)
    model = load_model(args.model)
    with cached_voice_prompt(model, profile, prompt) as cached:
        for job in jobs:
            target = Path(job['file'])
            lang = job['language']
            mx.random.seed(job['seed'])
            results = list(model.generate(
                text=job['text'], lang_code='English' if lang == 'en' else 'Chinese',
                ref_audio=cached.get(lang, str(PUBLIC / references[lang]['file'])),
                ref_text=references[lang]['text'] if conditioning[lang] == 'icl' else None,
                temperature=synthesis['temperature'], top_p=synthesis['top_p'], max_tokens=synthesis['max_tokens'], verbose=False,
            ))
            samples = np.concatenate([np.asarray(result.audio) for result in results])
            target.parent.mkdir(parents=True, exist_ok=True)
            write_stop(target, stop_record(results, synthesis['max_tokens']))
            if not np.isfinite(samples).all() or len(samples) < model.sample_rate * .15:
                target.with_suffix('.invalid').write_text(f'{len(samples)} samples, finite={bool(np.isfinite(samples).all())}\n')
                print('Invalid', job['id'], flush=True)
                continue
            temporary = target.with_suffix('.tmp.wav')
            sf.write(temporary, samples, model.sample_rate, subtype='PCM_16')
            temporary.replace(target)
            print('Synthesized', job['id'], round(len(samples) / model.sample_rate, 2), flush=True)
            mx.clear_cache()


if __name__ == '__main__':
    main()
