"""Load the pinned Qwen3 voice prompt without re-encoding reference audio."""

from contextlib import contextmanager
import hashlib
import importlib.metadata
import inspect
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as source:
        for block in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def select_profile(book, lesson):
    policy = json.loads((ROOT / 'voices/selection.json').read_text())
    for rule in policy['lesson_overrides']:
        if rule['book'] == book and rule['first_lesson'] <= lesson <= rule['last_lesson']:
            return ROOT / rule['profile']
    return ROOT / policy['default_profile']


def prompt_metadata(profile):
    paths = profile['feature_files']
    metadata = json.loads((ROOT / paths['prompt_metadata']).read_text())
    if metadata['voice_id'] != profile['id'] or metadata['model'] != profile['model']:
        raise RuntimeError('Voice prompt belongs to a different voice or model')
    if metadata['references'] != profile['references']:
        raise RuntimeError('Voice prompt reference metadata differs')
    if metadata['file'] != paths['prompt_cache'] or sha256(ROOT / metadata['file']) != metadata['sha256']:
        raise RuntimeError('Voice prompt checksum differs')
    return metadata


def verify_model_files(profile, model_dir):
    for name, expected in profile['model']['weights_sha256'].items():
        if sha256(Path(model_dir) / name) != expected:
            raise RuntimeError(f'Model checksum differs: {name}')


@contextmanager
def cached_voice_prompt(model, profile, metadata=None):
    """Prime MLX Audio 0.6.3's ICL cache and serve saved speaker vectors.

    The retained waveform only supplies the runtime's cache key. Both encoding
    operations are disabled, so cache misses fail instead of extracting again.
    """
    import mlx.core as mx
    import numpy as np

    metadata = metadata or prompt_metadata(profile)
    if importlib.metadata.version('mlx-audio') != metadata['mlx_audio_version']:
        raise RuntimeError('Voice prompt requires its recorded MLX Audio version')
    if sha256(inspect.getfile(type(model))) != metadata['adapter_source_sha256']:
        raise RuntimeError('Qwen3 prompt implementation changed; review the cache adapter')
    arrays = {}
    embeddings = {}
    previous_cache = model._icl_cache.copy()
    with np.load(ROOT / metadata['file'], allow_pickle=False) as archive:
        for lang, reference in profile['references'].items():
            waveform = mx.array(archive[f'{lang}_audio'])
            fingerprint = (waveform.size, float(waveform.sum()))
            arrays[lang] = waveform
            embeddings[fingerprint] = mx.array(archive[f'{lang}_speaker'])
            model._icl_cache[(reference['text'], fingerprint)] = (
                mx.array(archive[f'{lang}_codes']), mx.array(archive[f'{lang}_text_ids']))

    original_embedding = model.extract_speaker_embedding
    original_encode = model.speech_tokenizer.encode

    def saved_embedding(audio, sr=24000):
        key = (audio.size, float(audio.sum()))
        if sr != 24000 or key not in embeddings:
            raise RuntimeError('Uncached reference: refusing to extract a new speaker vector')
        return embeddings[key]

    def no_encode(*args, **kwargs):
        raise RuntimeError('Uncached reference: refusing to encode reference audio again')

    model.extract_speaker_embedding = saved_embedding
    model.speech_tokenizer.encode = no_encode
    try:
        yield arrays
    finally:
        model.extract_speaker_embedding = original_embedding
        model.speech_tokenizer.encode = original_encode
        model._icl_cache = previous_cache
