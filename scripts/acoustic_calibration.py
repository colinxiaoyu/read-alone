"""Voice-wide phoneme-contrast calibration and gate A."""

import json
import os
from pathlib import Path
import tempfile

import numpy as np

from phoneme_ctc import MARGIN_NATS, align, judge
from vowel_acoustics import CTC_FRAME_SECONDS, FRAME_SECONDS, voiced_formants

ROOT = Path(__file__).resolve().parents[1]
VOICE = ROOT / 'voices/uploaded-teacher-20261207'
CALIBRATION = VOICE / 'acoustic-calibration.json'
EVALUATION = VOICE / 'calibration/phoneme-model-evaluation.json'
GATE_A_APPROVED = {'u_vowels': {'ʊ'}, 'final_dark_l': {'vowel_l'}}
GATE_A_APPROVED_DIRECTIONS = {'stressed ʊ→oʊ', 'stressed ʊ→ʌ', 'stressed ʊ→uː', 'final vowel dropped, consonants left',
                              'unstressed initial ɪ→eɪ', 'stressed æ→ɛ', 'j after k or ɡ dropped', 'stressed ɔː→ɑː', 'initial d→t',
                              'stressed uː→i(ː) after a coronal or j', 'stressed ɪ→i (short token)'}
MIN_WORDS = 6
MIN_ACCURACY = .95
FEATURE_TOLERANCE = .5
VOICED = {'b', 'd', 'ɡ', 'v', 'ð', 'z', 'ʒ', 'dʒ', 'm', 'n', 'ŋ', 'l', 'ɹ', 'w', 'j', 'əl'}
VOWEL_PHONES = {'iː', 'i', 'ɪ', 'ɛ', 'æ', 'ʌ', 'ɑː', 'ɒ', 'ɔ', 'ɑ', 'ʊ', 'uː', 'ə', 'ɐ', 'ɚ', 'ɜː', 'ɔː', 'aɪ', 'eɪ', 'aʊ',
                'oʊ', 'əʊ', 'ɔɪ', 'iə', 'eə', 'ʊə', 'ɪɹ', 'ɛɹ', 'ʊɹ', 'ɑːɹ', 'ɔːɹ'}
CONTRASTS = [
    {'name': 'u_vowels', 'kind': 'vowel', 'classes': ['ʊ', 'uː', 'ʌ'], 'features': ['f1_hz', 'f2_hz', 'log_duration_ratio'], 'margin': 1.0},
    {'name': 'i_vowels', 'kind': 'vowel', 'classes': ['ɪ', 'iː'], 'features': ['f1_hz', 'f2_hz', 'log_duration_ratio'], 'margin': 1.0},
    {'name': 'ae_e', 'kind': 'vowel', 'classes': ['æ', 'ɛ'], 'features': ['f1_hz', 'f2_hz', 'log_duration_ratio'], 'margin': 1.0},
    {'name': 'final_dark_l', 'kind': 'final_l', 'classes': ['vowel_l', 'open'], 'features': ['f2_drop_hz', 'low_f2_ms', 'tail_ms'], 'margin': 1.0},
]
RAW_FEATURES = {'vowel': ['f1_hz', 'f2_hz', 'duration_ms'], 'final_l': ['f2_drop_hz', 'low_f2_ms', 'tail_ms']}


def _onsets(model, logp, sequence):
    return [frame * CTC_FRAME_SECONDS for _, frame in align(model, logp, sequence)]


def vowel_features(model, logp, samples, rate, sequence, index, speed):
    """F1/F2 medians over the middle half of the vowel's span and its voiced duration at the original tempo."""
    onsets = _onsets(model, logp, sequence)
    start = onsets[index] if not index else (onsets[index - 1] + onsets[index]) / 2
    end = onsets[index + 1] if index + 1 < len(onsets) else len(samples) / rate
    frames = [(t, f) for t, f in voiced_formants(samples, rate) if start <= t < end and len(f) >= 2]
    middle = [f for t, f in frames if start + (end - start) / 4 <= t < end - (end - start) / 4]
    if len(middle) < 2:
        raise RuntimeError(f'Too few voiced frames in the middle of phone {index} of "{sequence}"')
    return {'f1_hz': float(np.median([f[0] for f in middle])), 'f2_hz': float(np.median([f[1] for f in middle])),
            'duration_ms': len(frames) * FRAME_SECONDS * 1000 * speed}


def final_l_features(model, logp, samples, rate, sequence, index, speed):
    """From the vowel's CTC onset to the clip end: F2 fall, low-F2 time, and the tail between −6 and −35 dB."""
    onset = _onsets(model, logp, sequence)[index]
    frames = [(t, f) for t, f in voiced_formants(samples, rate) if t >= onset and len(f) >= 2]
    if len(frames) < 6:
        raise RuntimeError(f'Too few voiced frames after phone {index} of "{sequence}"')
    third = len(frames) // 3
    opening = float(np.median([f[1] for _, f in frames[:third]]))
    closing = float(np.median([f[1] for _, f in frames[-third:]]))
    hop = round(rate * FRAME_SECONDS)
    span = samples[round(onset * rate):]
    rms = np.sqrt(np.mean(span[:len(span) // hop * hop].reshape(-1, hop) ** 2, axis=1))
    peak = rms.max()
    loud = np.flatnonzero(rms >= peak * 10 ** (-6 / 20))[-1]
    audible = np.flatnonzero(rms >= peak * 10 ** (-35 / 20))[-1]
    return {'f2_drop_hz': opening - closing,
            'low_f2_ms': sum(1 for _, f in frames if f[1] < opening - 200) * FRAME_SECONDS * 1000 * speed,
            'tail_ms': (audible - loud) * FRAME_SECONDS * 1000 * speed}


def context(phones, index):
    following = phones[index + 1] if index + 1 < len(phones) else None
    if following is None:
        return 'final'
    if following in ('l', 'əl', 'ɹ') or phones[index] in ('ɪɹ', 'ɛɹ', 'ʊɹ', 'ɑːɹ', 'ɔːɹ', 'ɚ'):
        return 'pre_liquid'
    if following in VOWEL_PHONES:
        return 'other'
    return 'voiced' if following in VOICED else 'voiceless'


def token_classes(phones, stressed):
    """(vowel class with context, final-l class) for a primary phone sequence."""
    vowel = (phones[stressed], context(phones, stressed))
    if len(phones) >= 2 and phones[-1] == 'l' and phones[-2] in VOWEL_PHONES:
        final = ('vowel_l', len(phones) - 2)
    elif phones[-1] == 'əl':
        final = ('vowel_l', len(phones) - 1)
    elif phones[-1] in ('uː', 'iː'):
        final = ('open', len(phones) - 1)
    else:
        final = None
    return vowel, final


def measure_token(model, path, speed, sequence, stressed):
    import soundfile as sf

    samples, rate = sf.read(path, dtype='float32')
    logp = model.log_probs(samples, rate)
    phones = sequence.split()
    (phone, ctx), final = token_classes(phones, stressed)
    token = {'phone': phone, 'context': ctx, 'vowel': vowel_features(model, logp, samples, rate, sequence, stressed, speed)}
    if final:
        token['final_class'] = final[0]
        token['final_l'] = final_l_features(model, logp, samples, rate, sequence, final[1], speed)
    return token


def _members(calibration, contrast, exclude_word):
    rows = []
    for token in calibration['tokens']:
        if token['word'].lower() == (exclude_word or '').lower():
            continue
        if contrast['kind'] == 'vowel' and token['phone'] in contrast['classes'] and token['context'] not in ('pre_liquid', 'other'):
            rows.append((token, token['phone']))
        if contrast['kind'] == 'final_l' and token.get('final_class') in contrast['classes']:
            rows.append((token, token['final_class']))
    return rows


def _vector(token, contrast, group_means):
    if contrast['kind'] == 'vowel':
        v = token['vowel']
        return np.array([v['f1_hz'], v['f2_hz'], np.log(v['duration_ms'] / group_means[token['context']])])
    f = token['final_l']
    return np.array([f['f2_drop_hz'], f['low_f2_ms'], f['tail_ms']])


def _model(calibration, contrast, exclude_word):
    rows = _members(calibration, contrast, exclude_word)
    groups = {}
    for token, _ in rows:
        groups.setdefault(token['context'], []).append(token['vowel']['duration_ms'])
    group_means = {k: float(np.mean(v)) for k, v in groups.items()}
    by_class = {c: np.array([_vector(t, contrast, group_means) for t, k in rows if k == c]) for c in contrast['classes']}
    if any(len(x) < 2 for x in by_class.values()):
        raise SystemExit(f'Contrast {contrast["name"]} has a class with fewer than two tokens')
    pooled = np.sqrt(sum(((x - x.mean(0)) ** 2).sum(0) for x in by_class.values()) /
                     (sum(len(x) for x in by_class.values()) - len(by_class)))
    return {c: x.mean(0) for c, x in by_class.items()}, pooled, group_means


def classify(calibration, contrast, token, exclude_word):
    """Standardized distance to every class, using pooled within-class spread; tokens of exclude_word are left out."""
    means, pooled, group_means = _model(calibration, contrast, exclude_word)
    if contrast['kind'] == 'vowel' and token['context'] not in group_means:
        raise SystemExit(f'No reference tokens in duration context {token["context"]!r} for {contrast["name"]}')
    x = _vector(token, contrast, group_means)
    distances = {c: float(np.sqrt((((x - m) / pooled) ** 2).sum())) for c, m in means.items()}
    order = sorted(distances, key=distances.get)
    return {'distances': {c: round(d, 3) for c, d in distances.items()}, 'nearest': order[0],
            'margin': distances[order[1]] - distances[order[0]]}


def leave_one_word_out(calibration, contrast):
    rows = _members(calibration, contrast, None)
    words = sorted({t['word'].lower() for t, _ in rows})
    result = {c: {'words': sorted({t['word'] for t, k in rows if k == c}), 'clips': 0, 'correct': 0,
                  'origins': {}} for c in contrast['classes']}
    for t, k in rows:
        result[k]['origins'][t['origin']] = result[k]['origins'].get(t['origin'], 0) + 1
    for r in result.values():
        r['word_count'] = len(r['words'])
    if any(r['word_count'] < MIN_WORDS for r in result.values()):
        for r in result.values():
            r['accuracy'] = None
        return result, False
    for word in words:
        for token, label in [(t, k) for t, k in rows if t['word'].lower() == word]:
            result[label]['clips'] += 1
            others = [t for t, _ in rows if t['word'].lower() != word]
            if contrast['kind'] == 'vowel' and token['context'] not in {t['context'] for t in others}:
                result[label].setdefault('no_context_reference', []).append(token['word'])
                continue
            result[label]['correct'] += classify(calibration, contrast, token, word)['nearest'] == label
    for r in result.values():
        r['accuracy'] = r['correct'] / r['clips']
    enabled = all(r['word_count'] >= MIN_WORDS and r['accuracy'] >= MIN_ACCURACY for r in result.values())
    return result, enabled


_LOADED = {}


def load(model):
    """Calibration with every token recomputed from its file; a checksum or feature mismatch stops the review."""
    from voice_prompt import sha256

    if id(model) in _LOADED:
        return _LOADED[id(model)]
    from lesson_inputs import check_recipe_evidence

    calibration = json.loads(CALIBRATION.read_text())
    for token in calibration['tokens']:
        if token.get('reference_set') or token.get('lesson_review') == 'final_checks_pass':
            check_recipe_evidence(token, CALIBRATION.relative_to(ROOT))
        path = ROOT / token['file']
        if sha256(path) != token['sha256']:
            raise SystemExit(f'Calibration clip checksum differs: {token["file"]}')
        fresh = measure_token(model, path, token['speed'], token['sequence'], token['stressed'])
        for group, keys in [('vowel', RAW_FEATURES['vowel']), ('final_l', RAW_FEATURES['final_l'])]:
            if group not in token:
                continue
            for key in keys:
                if abs(fresh[group][key] - token[group][key]) > FEATURE_TOLERANCE:
                    raise SystemExit(f'Calibration {token["file"]} {group}.{key} reads {fresh[group][key]:.2f}, recorded {token[group][key]}')
    for contrast in calibration['contrasts']:
        _, enabled = leave_one_word_out(calibration, contrast)
        if enabled != contrast['enabled']:
            raise SystemExit(f'Contrast {contrast["name"]} enabled={contrast["enabled"]} no longer matches its leave-one-out result')
        if ctc_validity(contrast) != contrast['ctc']:
            raise SystemExit(f'Contrast {contrast["name"]} CTC status no longer matches {EVALUATION.relative_to(ROOT)}')
    _LOADED[id(model)] = calibration
    return calibration


def ctc_validity(contrast):
    """CTC is invalid in a target direction whose evaluated accuracy is below MIN_ACCURACY; gate A takes only approved directions."""
    from phoneme_ctc import MODEL

    evaluation = json.loads(EVALUATION.read_text())
    check_margin(evaluation, EVALUATION)
    check_references(evaluation, EVALUATION)
    pinned = [name for name, m in evaluation['models'].items() if m['files_sha256'] == MODEL['sha256']]
    if len(pinned) != 1:
        raise SystemExit(f'{EVALUATION.relative_to(ROOT)} has {len(pinned)} entries for the pinned phoneme model')
    classes = evaluation['models'][pinned[0]]['contrasts'][contrast['name']]['classes']
    unmeasured = [c for c, stats in classes.items()
                  if not isinstance(stats['accuracy'], (int, float)) or not 0 <= stats['accuracy'] <= 1]
    if unmeasured:
        raise SystemExit(f'{EVALUATION.relative_to(ROOT)} has no valid accuracy for {contrast["name"]} {unmeasured}')
    invalid = sorted(c for c, stats in classes.items() if stats['accuracy'] < MIN_ACCURACY)
    gate = sorted(GATE_A_APPROVED.get(contrast['name'], set()) & set(invalid))
    return {'status': 'ctc_invalid' if invalid else 'ctc_valid', 'invalid_targets': invalid, 'gate_a_targets': gate,
            'evaluation': str(EVALUATION.relative_to(ROOT)), 'model': pinned[0], 'margin_nats': evaluation['margin_nats'],
            'accuracy': {c: stats['accuracy'] for c, stats in classes.items()},
            'false_accept_rate': {c: stats['false_accept_rate'] for c, stats in classes.items()},
            'reference_origins': evaluation.get('reference_origins'), 'gate_a': bool(gate)}


def check_references(evaluation, path):
    from voice_prompt import sha256

    if type(evaluation.get('references_used')) is not list or not evaluation['references_used']:
        raise SystemExit(f'{path} lists no references_used')
    from lesson_inputs import check_recipe_evidence

    changed = [r['file'] for r in evaluation['references_used'] if sha256(ROOT / r['file']) != r['sha256']]
    if changed:
        raise SystemExit(f'{path} references changed since the evaluation: {changed}')
    for r in evaluation['references_used']:
        if r.get('reference_set') or r.get('source') == 'book1_final' or r.get('lesson_review') == 'final_checks_pass':
            check_recipe_evidence(r, path)


def check_margin(evaluation, path):
    margin = evaluation.get('margin_nats')
    if type(margin) not in (int, float) or margin != MARGIN_NATS:
        raise SystemExit(f'{path} margin_nats is {margin!r}; the review requires {MARGIN_NATS}')


def gate_a_dropped(contrast, expected, confusable, targets):
    """Confusables that differ from an expected sequence only inside the contrast, when the expected side is in targets."""
    dropped = []
    for sequence in expected:
        phones = sequence.split()
        for candidate in confusable:
            other = candidate.split()
            if contrast['kind'] == 'vowel' and len(other) == len(phones):
                diff = [i for i, (a, b) in enumerate(zip(phones, other)) if a != b]
                if len(diff) == 1 and phones[diff[0]] in targets and other[diff[0]] in contrast['classes']:
                    dropped.append(candidate)
            if contrast['kind'] == 'final_l' and 'vowel_l' in targets:
                vowel_l = len(phones) >= 2 and phones[-1] == 'l' and phones[-2] in VOWEL_PHONES and other == phones[:-1]
                syllabic = phones[-1] == 'əl' and other in (phones[:-1], phones[:-1] + ['ə'])
                if vowel_l or syllabic:
                    dropped.append(candidate)
    return sorted(set(dropped))


_DIRECTIONS = {}


def direction_validity():
    """Directions of the CTC direction evaluation that gate A takes: approved, at least MIN_SAMPLES references, and
    accuracy below MIN_ACCURACY there."""
    import ctc_directions as cd
    from phoneme_ctc import MODEL

    if 'gate' not in _DIRECTIONS:
        evaluation = json.loads(cd.EVALUATION.read_text())
        check_margin(evaluation, cd.EVALUATION)
        if evaluation['model'] != MODEL or evaluation['min_samples'] != cd.MIN_SAMPLES or evaluation['min_accuracy'] != cd.MIN_ACCURACY:
            raise SystemExit(f'{cd.EVALUATION.relative_to(ROOT)} was made for another model or other thresholds')
        for name, entry in evaluation['directions'].items():
            if name not in cd.DIRECTIONS or entry != {**entry, **cd.accuracy([(w, lead) for _, w, lead in entry['words']])}:
                raise SystemExit(f'{cd.EVALUATION.relative_to(ROOT)} direction {name!r} does not match its own samples')
        check_references(evaluation, cd.EVALUATION.relative_to(ROOT))
        gate = sorted(n for n, e in evaluation['directions'].items() if n in GATE_A_APPROVED_DIRECTIONS and e['conclusion'] == 'ctc_invalid')
        _DIRECTIONS['gate'] = gate
        _DIRECTIONS['evidence'] = {'evaluation': str(cd.EVALUATION.relative_to(ROOT)),
                                   'directions': {n: {k: evaluation['directions'][n][k] for k in ['samples', 'accuracy', 'origins']}
                                                  for n in gate}}
    return _DIRECTIONS['gate'], _DIRECTIONS['evidence']


def gate_a_direction_dropped(expected, confusable, stress, final_r, directions):
    """{confusable: [direction, ...]} for confusables that the given directions make of a declared expected sequence,
    alone or two together; a combination counts only when both of its directions are given."""
    import ctc_directions as cd

    declared = [e for e in expected if e in stress]
    made = {}
    for name in directions:
        for c in cd.direction_confusables(name, declared, stress, final_r):
            made.setdefault(c, [name])
    for c, pairs in cd.direction_combinations(declared, stress, final_r).items():
        exempt = [list(pair) for pair in pairs if set(pair) <= set(directions)]
        if exempt:
            made.setdefault(c, exempt[0])
    return {c: made[c] for c in confusable if c in made}


def gate_a_drops(expected, confusable, stress, final_r, contrast_targets, directions):
    """(names, {confusable: record}) of what gate A drops: confusables inside a contrast's gate targets, confusables of
    the given directions, and every other length form (batch_recipe.length_key) of a dropped confusable unless a direction
    of ctc_directions.NO_LENGTH_FORMS dropped it."""
    import ctc_directions as cd
    from batch_recipe import length_key

    names, records = [], {}
    for contrast, targets in contrast_targets:
        found = gate_a_dropped(contrast, expected, confusable, targets)
        if found:
            names.append(contrast['name'])
            for c in found:
                records.setdefault(c, {'by': f'contrast:{contrast["name"]}'})
    found = gate_a_direction_dropped(expected, confusable, stress, final_r, directions)
    if found:
        names.append('directions')
        for c, used in found.items():
            records.setdefault(c, {'by': 'directions', 'directions': used})
    keys = {length_key(c): c for c, r in records.items() if not set(r.get('directions', [])) & cd.NO_LENGTH_FORMS}
    for c in confusable:
        if c not in records and length_key(c) in keys:
            records[c] = {**records[keys[length_key(c)]], 'length_form_of': keys[length_key(c)]}
    return names, records


def edge_confusables(expected, confusable):
    """Confusables that are an expected sequence without its first or its last phone."""
    edges = set()
    for sequence in expected:
        phones = sequence.split()
        edges.update(c for c in confusable if c.split() in (phones[1:], phones[:-1]))
    return sorted(edges)


def integrity_check(model, source, sequence, dropped, expected):
    """Edge confusables that gate A drops are not judged by CTC, so the trim edges of the raw take must be silent instead.
    source() returns {'samples', 'rate', 'trim'} of the raw take the clip was exported from."""
    from clip_quality import energy_boundary

    edges = edge_confusables(expected, dropped)
    if not edges:
        return {'path': 'ctc'}
    if source is None:
        raise SystemExit(f'Gate A drops edge confusables {edges}; the energy-boundary check needs the raw take and its trim')
    raw = source()
    processing = json.loads((VOICE / 'profile.json').read_text())['processing']
    return {'path': 'energy_boundary', 'edge_confusable': edges,
            **energy_boundary(model, raw['samples'], raw['rate'], raw['trim'], sequence, processing)}


def gate_a_check(model, logp, source, expected, confusable, calibration, stress, final_r):
    """The caller must also require Whisper's exact spelling at both speeds."""
    contrasts = [c for c in calibration['contrasts'] if c['ctc']['gate_a']]
    directions, direction_evidence = direction_validity()
    names, records = gate_a_drops(expected, confusable, stress, final_r,
                                  [(c, c['ctc']['gate_a_targets']) for c in contrasts], directions)
    if not records:
        return None
    evidence = {c['name']: {k: c['ctc'][k] for k in ['evaluation', 'model', 'gate_a_targets', 'accuracy', 'false_accept_rate',
                                                     'reference_origins']}
                for c in contrasts if c['name'] in names}
    if 'directions' in names:
        evidence['directions'] = direction_evidence
    dropped = sorted(records)
    remaining = [c for c in confusable if c not in records]
    if not remaining:
        raise SystemExit(f'Gate A ({", ".join(names)}) would drop every confusable of {expected}; declare more confusables')
    ctc = judge(model, logp, expected, remaining)
    integrity = integrity_check(model, source, ctc['best_expected'], dropped, expected)
    passes = ctc['passes'] and (integrity['passes'] if integrity['path'] == 'energy_boundary' else True)
    return {'rule': 'gate_a:' + '+'.join(names), 'dropped_confusable': dropped,
            'dropped_by': {c: records[c] for c in dropped}, 'ctc_without_replaced': ctc,
            'integrity': integrity, 'requires_exact_spelling': True, 'passes': bool(passes), 'evidence': evidence}


def acoustic_check(model, logp, samples, rate, speed, word, judgment, expected, confusable, calibration):
    """Classifies the clip's own token against an enabled contrast when CTC loses only inside it."""
    best = judgment['best_confusable'].split()
    enabled = [c for c in calibration['contrasts'] if c['enabled']]
    losing = [c for c in confusable if judgment['expected_score'] - judgment['scores'][c] < MARGIN_NATS]
    for target in sorted(expected, key=lambda s: -judgment['scores'][s]):
        phones = target.split()
        for contrast in enabled:
            if contrast['kind'] == 'vowel' and len(phones) == len(best):
                diff = [i for i, (a, b) in enumerate(zip(phones, best)) if a != b]
                if len(diff) != 1 or phones[diff[0]] not in contrast['classes'] or best[diff[0]] not in contrast['classes']:
                    continue
                index = diff[0]
                swapped = {c: c.split()[index] for c in losing if len(c.split()) == len(phones)
                           and [i for i, (a, b) in enumerate(zip(phones, c.split())) if a != b] == [index]}
                replaced = {c: k for c, k in swapped.items() if k in contrast['classes']}
                features = vowel_features(model, logp, samples, rate, target, index, speed)
                token = {'phone': phones[index], 'context': context(phones, index), 'vowel': features}
                label = phones[index]
            elif (contrast['kind'] == 'final_l' and len(phones) >= 2 and phones[-1] == 'l'
                  and phones[-2] in VOWEL_PHONES and phones[:-1] == best):
                replaced = {c: 'open' for c in losing if c.split() == phones[:-1]}
                features = final_l_features(model, logp, samples, rate, target, len(phones) - 2, speed)
                token = {'final_l': features}
                label = 'vowel_l'
            else:
                continue
            verdict = classify(calibration, contrast, token, word)
            rivals = sorted(set(replaced.values()))
            margin = min(verdict['distances'][k] for k in rivals) - verdict['distances'][label]
            remaining = [c for c in confusable if c not in replaced]
            result = {'rule': f'acoustic:{contrast["name"]}', 'target': target, 'target_class': label,
                      'replaced_confusable': sorted(replaced), 'measured': {k: round(v, 1) for k, v in features.items()},
                      'distances': verdict['distances'], 'nearest': verdict['nearest'],
                      'margin': round(margin, 3), 'margin_required': contrast['margin']}
            result['class_ok'] = bool(verdict['nearest'] == label and margin >= contrast['margin'])
            if not remaining:
                raise SystemExit(f'{word}: every confusable would be replaced by acoustic:{contrast["name"]}; declare more confusables')
            result['ctc_without_replaced'] = judge(model, logp, expected, remaining)
            result['passes'] = bool(result['class_ok'] and result['ctc_without_replaced']['passes'])
            return result
    return None


def build(model, sources):
    """sources: [{word, origin, file, sha256, speed, sequence, stressed, ...}]"""
    tokens, unmeasured = [], []
    for source in sources:
        try:
            token = measure_token(model, ROOT / source['file'], source['speed'], source['sequence'], source['stressed'])
        except RuntimeError as error:
            unmeasured.append({'word': source['word'], 'file': source['file'], 'error': str(error)})
            continue
        tokens.append({**source, **token})
    calibration = {'voice': VOICE.name, 'min_words_per_class': MIN_WORDS, 'min_leave_one_word_out_accuracy': MIN_ACCURACY,
                   'distance': 'Euclidean distance after dividing each feature by its pooled within-class standard deviation; '
                               'vowel duration is log(duration / mean duration of all contrast tokens in the same following-consonant context)',
                   'tokens': tokens, 'unmeasured': unmeasured, 'contrasts': []}
    for contrast in CONTRASTS:
        loo, enabled = leave_one_word_out(calibration, contrast)
        calibration['contrasts'].append({**contrast, 'enabled': enabled, 'leave_one_word_out': loo,
                                         'ctc': ctc_validity(contrast)})
    return calibration


def atomic_write_json(path, data):
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=f'.{path.name}.')
    with os.fdopen(fd, 'w') as out:
        out.write(json.dumps(data, ensure_ascii=False, indent=1) + '\n')
    os.replace(temporary, path)


def write(calibration):
    atomic_write_json(CALIBRATION, calibration)
