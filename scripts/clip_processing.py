"""Candidate export: the same crop, gain, fade, padding and atempo steps as generate_cloned_audio.py finalize."""

import json
from pathlib import Path
import subprocess
import tempfile

STOP_REASONS = ('eos', 'max_tokens')


def stop_record(results, max_tokens):
    """How the TTS generation of one take ended; mlx_audio Qwen3-TTS leaves its token loop early only on EOS."""
    if len(results) != 1:
        raise RuntimeError(f'Expected one generated segment, got {len(results)}')
    count = int(results[0].token_count)
    return {'stop_reason': 'eos' if count < max_tokens else 'max_tokens', 'token_count': count, 'max_tokens': max_tokens}


def stop_path(wav):
    return Path(wav).with_suffix('.stop.json')


def refuse_existing_takes(wavs):
    existing = [str(path) for wav in map(Path, wavs) for path in [wav, wav.with_suffix('.invalid'), stop_path(wav)] if path.exists()]
    if existing:
        raise SystemExit('Candidate files already exist; their text and seed cannot be checked, so they are neither reused nor overwritten:\n'
                         + '\n'.join(existing))


def write_stop(wav, record):
    stop_path(wav).write_text(json.dumps(record) + '\n')


def read_stop(wav):
    path = stop_path(wav)
    if not path.exists():
        raise SystemExit(f'{path} not found: the take has no generation stop record')
    record = json.loads(path.read_text())
    fields = {'stop_reason', 'token_count', 'max_tokens'}
    if type(record) is not dict or set(record) != fields:
        raise SystemExit(f'{path}: a stop record has exactly {sorted(fields)}, got {record}')
    count, limit, reason = record['token_count'], record['max_tokens'], record['stop_reason']
    if type(count) is not int or type(limit) is not int or not 0 < count <= limit or reason not in STOP_REASONS:
        raise SystemExit(f'{path}: needs 0 < token_count <= max_tokens and stop_reason in {STOP_REASONS}, got {record}')
    if reason != ('eos' if count < limit else 'max_tokens'):
        raise SystemExit(f'{path}: stop_reason {reason} contradicts token_count {count} of max_tokens {limit}')
    return record


def stop_required(recipe):
    """Book 1 lessons and the calibration pseudo-lessons (book 0) under review_rules 2 keep a stop record per take; book 2 does not."""
    return recipe.get('review_rules') == 2 and recipe['book'] != 2


def crop_gain(samples, rate, processing, name):
    """Sample range kept around the speech of a trimmed take and the gain applied to it on export."""
    import numpy as np

    frame = max(1, round(rate * processing['rms_frame_seconds']))
    rms = np.sqrt(np.mean(samples[:len(samples) // frame * frame].reshape(-1, frame) ** 2, axis=1))
    active = np.flatnonzero(rms > max(float(np.max(rms)) * processing['rms_relative_threshold'], processing['rms_absolute_threshold']))
    if not len(active):
        raise RuntimeError(f'Silent clip for {name}')
    start = max(0, int(active[0]) * frame - round(rate * processing['speech_margin_seconds']['before']))
    end = min(len(samples), (int(active[-1]) + 1) * frame + round(rate * processing['speech_margin_seconds']['after']))
    peak = float(np.max(np.abs(samples[start:end])))
    return start, end, min(processing['peak_target'] / peak, processing['max_gain'])


def export_clip(samples, rate, processing, speed, target, ffmpeg):
    import numpy as np
    import soundfile as sf

    start, end, gain = crop_gain(samples, rate, processing, target.name)
    samples = samples[start:end]
    samples *= gain
    fade = min(round(rate * processing['edge_fade_seconds']), len(samples) // 4)
    samples[:fade] *= np.linspace(0, 1, fade)
    samples[-fade:] *= np.linspace(1, 0, fade)
    samples = np.pad(samples, (round(rate * processing['padding_seconds']['before']), round(rate * processing['padding_seconds']['after'])))
    with tempfile.TemporaryDirectory(prefix='read-alone-audio-') as processing_dir:
        temporary = Path(processing_dir) / 'processed.wav'
        sf.write(temporary, samples, rate, subtype='PCM_16')
        result = subprocess.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-y', '-i', str(temporary),
                                 '-af', f'atempo={speed}', '-ac', '1', '-ar', '24000', '-c:a', 'pcm_s16le', str(target)],
                                capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(result.stderr)


def trim(samples, rate, interval):
    start, end = interval
    if not 0 <= start < end <= len(samples) / rate:
        raise ValueError(f'Invalid trim {interval}')
    return samples[round(start * rate):round(end * rate)]
