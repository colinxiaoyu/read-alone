#!/usr/bin/env python3
"""Per contrast, how often each phoneme model scores a reference word's own class ≥ MARGIN_NATS above the other classes,
and how often another class that far above it; one clip per word."""

import argparse
import json
from pathlib import Path

import acoustic_calibration as ac
from phoneme_ctc import MARGIN_NATS, PhonemeModel
from voice_prompt import sha256

ROOT = Path(__file__).resolve().parents[1]
EXCLUDED_WORDS = {'good', 'school'}
SPLIT = {'əl': ['ə', 'l'], 'ɑːɹ': ['ɑː', 'ɹ'], 'ɔːɹ': ['ɔː', 'ɹ'], 'ɪɹ': ['ɪ', 'ɹ'], 'ɛɹ': ['ɛ', 'ɹ'], 'ʊɹ': ['ʊ', 'ɹ']}


class TorchPhonemeModel(PhonemeModel):
    def __init__(self, model_dir):
        import torch
        from transformers import Wav2Vec2ForCTC

        self.torch = torch
        self.vocab = json.loads((Path(model_dir) / 'vocab.json').read_text())
        self.tokens = {number: text for text, number in self.vocab.items()}
        self.blank = self.vocab['<pad>']
        self.network = Wav2Vec2ForCTC.from_pretrained(model_dir).eval()

    def log_probs(self, data, rate):
        import numpy as np

        audio = np.interp(np.arange(round(len(data) * 16000 / rate)) / 16000, np.arange(len(data)) / rate, data).astype(np.float32)
        audio = (audio - audio.mean()) / np.sqrt(audio.var() + 1e-7)
        with self.torch.no_grad():
            logits = self.network(self.torch.from_numpy(audio)[None]).logits[0].double()
        return self.torch.log_softmax(logits, -1).numpy()


def spell(model, phones):
    """Phones in the model's own vocabulary; an r-coloured or syllabic token the vocabulary lacks is written as two phones."""
    out = []
    for phone in phones:
        if phone in model.vocab:
            out.append(phone)
        elif phone in SPLIT and all(p in model.vocab for p in SPLIT[phone]):
            out += SPLIT[phone]
        else:
            raise SystemExit(f'Phone {phone!r} is outside the vocabulary of the model')
    return ' '.join(out)


def references():
    """Published clips only, with the exclusions: a book 1 clip that passed by a vowel rule or an acoustic contrast is no
    reference, and one that passed by gate A is no reference for a contrast whose alternative gate A dropped."""
    from build_acoustic_calibration import published_sources
    from lesson_inputs import final_phoneme_records

    tokens, excluded, records, rejected = [], [], {}, []
    sources = published_sources(rejected)
    excluded += rejected
    for source in sources:
        if source['word'].lower() in EXCLUDED_WORDS:
            excluded.append({'lesson': source['lesson'], 'word': source['word'], 'reason': 'listed in EXCLUDED_WORDS'})
            continue
        _, final = ac.token_classes(source['sequence'].split(), source['stressed'])
        token = {**source, **({'final_class': final[0]} if final else {})}
        if source['lesson_review'] == 'final_checks_pass':
            book, lesson = (int(x) for x in source['lesson'].removeprefix('book').split('-'))
            if (book, lesson) not in records:
                records[(book, lesson)] = final_phoneme_records(book, lesson)
            record = records[(book, lesson)][(source['word'], 'normal')]
            passed_by = record['phoneme_pass_by']
            if passed_by is None or not record['passes']:
                raise SystemExit(f'{source["lesson"]} {source["word"]} normal did not pass its final phoneme check')
            if passed_by.startswith(('vowel_rule:', 'acoustic:')):
                excluded.append({'lesson': source['lesson'], 'word': source['word'], 'passed_by': passed_by, 'contrasts': 'all'})
                continue
            if passed_by.startswith('gate_a:'):
                token['excluded_contrasts'] = gate_a_contrasts(record, token)
                excluded.append({'lesson': source['lesson'], 'word': source['word'], 'passed_by': passed_by,
                                 'contrasts': token['excluded_contrasts']})
        tokens.append(token)
    return tokens, excluded


def gate_a_contrasts(record, token):
    dropped = set(record['vowel_rule']['dropped_confusable'])
    found = []
    for contrast in ac.CONTRASTS:
        made = alternatives(contrast, token)
        if made and any(' '.join(seq) in dropped for seq in made[1].values()):
            found.append(contrast['name'])
    return found


def alternatives(contrast, token):
    """(own class, {other class: sequence}) for a token of the contrast, or None."""
    phones = token['sequence'].split()
    if contrast['kind'] == 'vowel':
        own = phones[token['stressed']]
        if own not in contrast['classes']:
            return None
        return own, {c: phones[:token['stressed']] + [c] + phones[token['stressed'] + 1:]
                     for c in contrast['classes'] if c != own}
    if token.get('final_class') == 'vowel_l':
        return 'vowel_l', {'open': phones[:-1] + ['ə'] if phones[-1] == 'əl' else phones[:-1]}
    if token.get('final_class') == 'open':
        return 'open', {'vowel_l': phones + ['l']}
    return None


def evaluate(model, tokens, contrasts):
    import soundfile as sf

    logps = {}
    result = {}
    for contrast in contrasts:
        stats = {c: {'words': [], 'correct': 0, 'false_accepts': 0, 'misses': [], 'accepted_as_other': []}
                 for c in contrast['classes']}
        for token in tokens:
            found = alternatives(contrast, token)
            if not found or contrast['name'] in token.get('excluded_contrasts', []):
                continue
            own, others = found
            if token['file'] not in logps:
                samples, rate = sf.read(ROOT / token['file'], dtype='float32')
                logps[token['file']] = model.log_probs(samples, rate)
            logp = logps[token['file']]
            own_score = model.score(logp, spell(model, token['sequence'].split()))
            other_scores = {c: model.score(logp, spell(model, seq)) for c, seq in others.items()}
            entry = stats[own]
            entry['words'].append(token['word'])
            lead = own_score - max(other_scores.values())
            if lead >= MARGIN_NATS:
                entry['correct'] += 1
            else:
                entry['misses'].append([token['word'], round(lead, 2)])
            wrong = {c: round(s - own_score, 2) for c, s in other_scores.items() if s - own_score >= MARGIN_NATS}
            if wrong:
                entry['false_accepts'] += 1
                entry['accepted_as_other'].append([token['word'], wrong])
        for entry in stats.values():
            n = len(entry['words'])
            entry['word_count'] = n
            entry['accuracy'] = entry['correct'] / n if n else None
            entry['false_accept_rate'] = entry['false_accepts'] / n if n else None
        counted = [e for e in stats.values() if e['word_count']]
        result[contrast['name']] = {
            'classes': stats,
            'qualifies': bool(len(counted) == len(contrast['classes'])
                              and all(e['word_count'] >= ac.MIN_WORDS and e['accuracy'] >= .95 and e['false_accept_rate'] <= .05
                                      for e in counted))}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--onnx', type=Path, help='the pinned ONNX phoneme model directory')
    parser.add_argument('--torch', type=Path, nargs='*', default=[], help='Hugging Face wav2vec2 CTC model directories')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--work-root', type=Path, default=Path('/Volumes/SSD/Developer/tmp/read-alone-batch'))
    args = parser.parse_args()
    from batch_lesson_audio import calibration_lock, check_work_root

    calibration_lock(check_work_root(args.work_root), 'evaluate_phoneme_models')
    tokens, excluded = references()
    models = []
    if args.onnx:
        models.append(('onnx:' + args.onnx.name, PhonemeModel(args.onnx), {n: sha256(args.onnx / n) for n in ['phonemes.onnx', 'vocab.json']}))
    for folder in args.torch:
        files = sorted(p.name for p in folder.iterdir() if p.suffix in ('.bin', '.safetensors', '.json'))
        models.append(('torch:' + folder.name, TorchPhonemeModel(folder), {n: sha256(folder / n) for n in files}))
    composition = {}
    for t in tokens:
        key = f'{t["origin"]}:{t.get("lesson_review", "-")}'
        composition[key] = composition.get(key, 0) + 1
    report = {'margin_nats': MARGIN_NATS, 'references': 'published clips of lessons whose review passed', 'excluded_words': sorted(EXCLUDED_WORDS),
              'excluded': excluded, 'reference_words': len(tokens),
              'reference_origins': composition, 'reference_lessons': sorted({t.get('lesson', '-') for t in tokens}),
              'references_used': [{k: t[k] for k in ['lesson', 'word', 'origin', 'lesson_review', 'file', 'sha256', 'recipe_sha256'] if k in t}
                                  | ({'excluded_contrasts': t['excluded_contrasts']} if 'excluded_contrasts' in t else {})
                                  for t in tokens],
              'models': {}}
    for name, model, files in models:
        report['models'][name] = {'files_sha256': files, 'contrasts': evaluate(model, tokens, ac.CONTRASTS)}
        ac.atomic_write_json(args.output, report)
        summary = {c: {k: (v['word_count'], v['accuracy'] and round(v['accuracy'], 3),
                           v['false_accept_rate'] and round(v['false_accept_rate'], 3)) for k, v in r['classes'].items()}
                   | {'qualifies': r['qualifies']} for c, r in report['models'][name]['contrasts'].items()}
        print(name, json.dumps(summary, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
