"""Score phoneme sequences against the pinned wav2vec2 espeak CTC model."""

import json
from pathlib import Path

from voice_prompt import sha256

MODEL = {
    'repository': 'Alimehdi973/wav2vec2-espeak-onnx-int8',
    'revision': '6d4ca8853c7218ee12c0707b3ccde16310551bc3',
    'sha256': {
        'phonemes.onnx': 'c489e989db885c2c73cce4fa4fe38c4c78e49d17983fd1873a64f252ef18da10',
        'vocab.json': 'd732ab2456c0c017930001dc9af0b41b3b93d25b2eb9740bf9d925508d7d87d0',
    },
}
MARGIN_NATS = 1.0


class PhonemeModel:
    def __init__(self, model_dir):
        import onnxruntime as ort

        model_dir = Path(model_dir)
        for name, expected in MODEL['sha256'].items():
            if sha256(model_dir / name) != expected:
                raise RuntimeError(f'Phoneme model checksum differs: {name}')
        self.vocab = json.loads((model_dir / 'vocab.json').read_text())
        from batch_recipe import LENGTH
        missing = sorted(set(LENGTH) - set(self.vocab))
        if missing:
            raise RuntimeError(f'Length forms {missing} are not phones of the model')
        self.tokens = {number: text for text, number in self.vocab.items()}
        self.blank = self.vocab['<pad>']
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(model_dir / 'phonemes.onnx'), sess_options=options,
                                            providers=['CPUExecutionProvider'])

    def log_probs(self, data, rate):
        import numpy as np

        if data.ndim != 1:
            raise RuntimeError('Expected mono audio')
        audio = np.interp(np.arange(round(len(data) * 16000 / rate)) / 16000,
                          np.arange(len(data)) / rate, data).astype(np.float32)
        audio = (audio - audio.mean()) / np.sqrt(audio.var() + 1e-7)
        scores = self.session.run(None, {'input_values': audio[None, :]})[0][0].astype(np.float64)
        top = scores.max(-1, keepdims=True)
        return scores - top - np.log(np.exp(scores - top).sum(-1, keepdims=True))

    def greedy(self, logp):
        best = logp.argmax(-1)
        return [{'phone': self.tokens[int(index)], 'time_seconds': round(i * .02, 3)}
                for i, index in enumerate(best) if index != self.blank and (i == 0 or index != best[i - 1])]

    def ids(self, sequence):
        phones = sequence.split()
        unknown = [p for p in phones if p not in self.vocab]
        if unknown:
            raise ValueError(f'Phones outside the model vocabulary in "{sequence}": {unknown}')
        return [self.vocab[p] for p in phones]

    def score(self, logp, sequence):
        """CTC log-likelihood of one space-separated phone sequence, in nats."""
        import numpy as np

        labels = self.ids(sequence)
        extended = [self.blank]
        for label in labels:
            extended += [label, self.blank]
        size = len(extended)
        alpha = np.full(size, -np.inf)
        alpha[0] = logp[0, extended[0]]
        if size > 1:
            alpha[1] = logp[0, extended[1]]
        skip = np.array([s >= 2 and extended[s] != self.blank and extended[s] != extended[s - 2] for s in range(size)])
        for frame in logp[1:]:
            shifted1 = np.concatenate([[-np.inf], alpha[:-1]])
            shifted2 = np.where(skip, np.concatenate([[-np.inf, -np.inf], alpha[:-2]]), -np.inf)
            alpha = np.logaddexp(np.logaddexp(alpha, shifted1), shifted2) + frame[extended]
        return float(np.logaddexp(alpha[-1], alpha[-2]) if size > 1 else alpha[-1])

    def best(self, logp, sequences):
        scored = {sequence: self.score(logp, sequence) for sequence in sequences}
        sequence = max(scored, key=scored.get)
        return sequence, scored[sequence], scored


SPECIAL_TOKENS = {'<s>', '<pad>', '</s>', '<unk>', '??'}


def _sequences(word, field, value):
    if type(value) is not list or not value:
        raise SystemExit(f'phoneme_targets {field} for {word} must be a nonempty list of phone strings')
    for sequence in value:
        if type(sequence) is not str or not sequence.split():
            raise SystemExit(f'phoneme_targets {field} for {word} has an empty or non-string sequence: {sequence!r}')
        special = SPECIAL_TOKENS & set(sequence.split())
        if special:
            raise SystemExit(f'phoneme_targets {field} for {word} uses special tokens {sorted(special)}')
    return list(value)


def _with_equivalents(sequences, equivalents):
    expanded = list(sequences)
    for english, mandarin in equivalents.items():
        expanded += [' '.join(mandarin if p == english else p for p in sequence.split())
                     for sequence in list(expanded) if english in sequence.split()]
    return list(dict.fromkeys(expanded))


def word_targets(recipe, word, same_raw):
    """Expected and confusable phone sequences, both expanded with the word's declared Mandarin-token equivalents."""
    targets = recipe.get('phoneme_targets', {}).get(word)
    if targets is None:
        raise SystemExit(f'Recipe has no phoneme_targets for {word}')
    expected = _sequences(word, 'expected', targets.get('expected'))
    confusable = _sequences(word, 'confusable', targets.get('confusable'))
    equivalents = targets.get('mandarin_equivalents', {})
    if equivalents and not same_raw:
        raise SystemExit(f'Mandarin-token equivalents for {word} require both speeds from one raw take')
    expected, confusable = _with_equivalents(expected, equivalents), _with_equivalents(confusable, equivalents)
    overlap = set(expected) & set(confusable)
    if overlap:
        raise SystemExit(f'phoneme_targets for {word} lists {sorted(overlap)} as both expected and confusable')
    return expected, confusable


def judge(model, logp, expected, confusable):
    best_expected, expected_score, expected_scores = model.best(logp, expected)
    best_confusable, confusable_score, confusable_scores = model.best(logp, confusable)
    margin = expected_score - confusable_score
    return {'best_expected': best_expected, 'expected_score': round(expected_score, 3),
            'best_confusable': best_confusable, 'confusable_score': round(confusable_score, 3),
            'margin_nats': round(margin, 3), 'passes': bool(margin >= MARGIN_NATS),
            'scores': {k: round(v, 3) for k, v in {**expected_scores, **confusable_scores}.items()}}


def align(model, logp, sequence):
    """Viterbi CTC alignment: the first frame at which each phone of the sequence is emitted."""
    import numpy as np

    labels = model.ids(sequence)
    extended = [model.blank]
    for label in labels:
        extended += [label, model.blank]
    size, frames = len(extended), len(logp)
    score = np.full(size, -np.inf)
    score[0] = logp[0, extended[0]]
    score[1] = logp[0, extended[1]]
    back = np.zeros((frames, size), dtype=int)
    for t in range(1, frames):
        candidates = np.stack([score, np.concatenate([[-np.inf], score[:-1]]),
                               np.concatenate([[-np.inf, -np.inf], score[:-2]])])
        for s in range(size):
            if not (s >= 2 and extended[s] != model.blank and extended[s] != extended[s - 2]):
                candidates[2, s] = -np.inf
        back[t] = candidates.argmax(0)
        score = candidates.max(0) + logp[t, extended]
    state = size - 1 if score[size - 1] >= score[size - 2] else size - 2
    path = [state]
    for t in range(frames - 1, 0, -1):
        state -= back[t, state]
        path.append(state)
    path.reverse()
    starts = {}
    for t, state in enumerate(path):
        if state % 2 and state // 2 not in starts:
            starts[state // 2] = t
    return [(phone, starts[i]) for i, phone in enumerate(sequence.split())]
