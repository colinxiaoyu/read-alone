"""F1 and duration of one vowel, for contrasts the phoneme model scores within its margin."""

import numpy as np

from phoneme_ctc import align

CTC_FRAME_SECONDS = .02
FRAME_SECONDS = .01


def _lpc(frame, order):
    r = np.correlate(frame, frame, 'full')[len(frame) - 1:len(frame) + order]
    if r[0] <= 0:
        return None
    a = np.zeros(order + 1)
    a[0] = 1
    error = r[0]
    for i in range(1, order + 1):
        k = -(r[i] + np.dot(a[1:i], r[i - 1:0:-1])) / error
        a[1:i + 1] = a[1:i + 1] + k * np.concatenate([a[i - 1:0:-1], [1]])
        error *= 1 - k * k
    return a


def voiced_formants(samples, rate):
    """(time, formants above 200 Hz) for each voiced 10 ms frame: within 20 dB of the clip peak and autocorrelation >= 0.45."""
    analysis_rate = 10000
    x = np.interp(np.arange(int(len(samples) * analysis_rate / rate)) / analysis_rate,
                  np.arange(len(samples)) / rate, samples.astype(np.float64))
    emphasized = np.append(x[0], x[1:] - .97 * x[:-1])
    window, hop = int(.03 * analysis_rate), int(FRAME_SECONDS * analysis_rate)
    starts = range(0, len(x) - window, hop)
    peak = max(np.sqrt(np.mean(x[i:i + window] ** 2)) for i in starts)
    result = []
    for i in starts:
        raw = x[i:i + window]
        if np.sqrt(np.mean(raw ** 2)) < peak * .1:
            continue
        centered = raw - raw.mean()
        ac = np.correlate(centered, centered, 'full')[window - 1:]
        low, high = analysis_rate // 400, analysis_rate // 75
        lag = low + int(np.argmax(ac[low:high]))
        if ac[lag] / (ac[0] + 1e-12) < .45:
            continue
        a = _lpc(emphasized[i:i + window] * np.hamming(window), 12)
        if a is None:
            continue
        roots = [r for r in np.roots(a) if np.imag(r) > 0]
        formants = sorted(np.angle(r) * analysis_rate / (2 * np.pi) for r in roots
                          if -np.log(abs(r)) * analysis_rate / np.pi < 400)
        formants = [f for f in formants if f > 200]
        if formants:
            result.append((i / analysis_rate, formants))
    return result


def voiced_f1(samples, rate):
    return [(t, formants[0]) for t, formants in voiced_formants(samples, rate)]


def vowel_span(model, logp, samples, rate, sequence, vowel, from_onset=False, to_clip_end=False):
    """Up to the next phone or the clip end, from the vowel's own CTC onset or from midway after the previous phone."""
    spikes = align(model, logp, sequence)
    index = [phone for phone, _ in spikes].index(vowel)
    onset = spikes[index][1] * CTC_FRAME_SECONDS
    start = onset if from_onset or not index else (spikes[index - 1][1] * CTC_FRAME_SECONDS + onset) / 2
    end = spikes[index + 1][1] * CTC_FRAME_SECONDS if index + 1 < len(spikes) and not to_clip_end else len(samples) / rate
    return start, end


def measure_vowel(model, logp, samples, rate, sequence, vowel, speed):
    """F1 median and voiced duration; duration is at the original tempo (voiced frames times the atempo factor)."""
    start, end = vowel_span(model, logp, samples, rate, sequence, vowel)
    frames = [f1 for t, f1 in voiced_f1(samples, rate) if start <= t < end]
    if not frames:
        raise RuntimeError(f'No voiced frames for {vowel} in "{sequence}"')
    return {'f1_hz': float(np.median(frames)), 'voiced_frames': len(frames),
            'duration_ms': len(frames) * FRAME_SECONDS * 1000 * speed, 'span_seconds': [start, end]}


def measure_glide(model, logp, samples, rate, sequence, vowel, to_clip_end=False):
    """First-third minus last-third median F1/F2/F3 from the vowel's CTC onset; F3 must lie between F2 + 300 Hz and 4000 Hz."""
    start, end = vowel_span(model, logp, samples, rate, sequence, vowel, from_onset=True, to_clip_end=to_clip_end)
    frames = [f for t, f in voiced_formants(samples, rate) if start <= t < end and len(f) >= 2]
    if len(frames) < 6:
        raise RuntimeError(f'Too few voiced frames ({len(frames)}) for {vowel} in "{sequence}"')
    third = len(frames) // 3
    result = {'voiced_frames': len(frames), 'span_seconds': [start, end]}
    for name, index in [('f1', 0), ('f2', 1), ('f3', 2)]:
        def values(part):
            if index < 2:
                return [f[index] for f in part]
            return [f[2] for f in part if len(f) > 2 and f[1] + 300 < f[2] < 4000]
        first, last = values(frames[:third]), values(frames[-third:])
        if not first or not last:
            raise RuntimeError(f'No {name.upper()} readings in the first or last third of {vowel} in "{sequence}"')
        result[f'{name}_first_hz'] = float(np.median(first))
        result[f'{name}_last_hz'] = float(np.median(last))
        result[f'{name}_drop_hz'] = result[f'{name}_first_hz'] - result[f'{name}_last_hz']
    return result


def rounded(values):
    """Copy for reports: Hz and ms to 0.1, seconds to 0.001."""
    return {k: [round(x, 3) for x in v] if k == 'span_seconds' else round(v, 1) if isinstance(v, float) else v
            for k, v in values.items()}


def _reference_values(model, rule, root):
    import soundfile as sf

    from voice_prompt import sha256

    reference = rule['reference']
    rows = []
    for clip in reference['clips']:
        path = root / clip['file']
        if sha256(path) != clip['sha256']:
            raise SystemExit(f'Reference clip checksum differs: {clip["file"]}')
        samples, rate = sf.read(path, dtype='float32')
        logp = model.log_probs(samples, rate)
        if rule['kind'] == 'f1_duration':
            rows.append({'f1_hz': measure_vowel(model, logp, samples, rate, clip['sequence'], reference['vowel'], clip['speed'])['f1_hz']})
        else:
            glide = measure_glide(model, logp, samples, rate, clip['sequence'], reference['vowel'])
            rows.append({'f1_drop_hz': glide['f1_drop_hz'], 'f2_drop_hz': glide['f2_drop_hz']})
    return rows


def check_rhotic_references(model, rule, root):
    """Each clip must reproduce its recorded drops within 0.5 Hz; F3 must separate rhotic from plain clips and front rhotic clips must reach the F2 bound."""
    import soundfile as sf

    from voice_prompt import sha256

    for clip in rule['reference']['clips']:
        path = root / clip['file']
        if sha256(path) != clip['sha256']:
            raise SystemExit(f'Reference clip checksum differs: {clip["file"]}')
        samples, rate = sf.read(path, dtype='float32')
        glide = measure_glide(model, model.log_probs(samples, rate), samples, rate, clip['sequence'], clip['vowel'],
                              to_clip_end=clip['to_clip_end'])
        for key in ['f2_drop_hz', 'f3_drop_hz']:
            if abs(glide[key] - clip[key]) > .5:
                raise SystemExit(f'Reference {clip["file"]} {key} {glide[key]:.1f} Hz differs from the recipe value {clip[key]} Hz')
        wrong_f3 = clip['rhotic'] != (glide['f3_drop_hz'] >= rule['min_f3_drop_hz'])
        wrong_f2 = clip['rhotic'] and clip['front_vowel'] and glide['f2_drop_hz'] < rule['min_f2_drop_hz']
        if wrong_f3 or wrong_f2:
            raise SystemExit(f'Reference {clip["file"]} (rhotic={clip["rhotic"]}) falls on the wrong side of the thresholds')
    return {}


def check_reference_sources(rule, root):
    """Each reference clip is the file its source lesson publishes now: the archived copy, the published file and the
    source lesson's generation.json all carry the recorded SHA-256."""
    import json
    import re

    from voice_prompt import sha256

    manifests = {}
    for clip in rule['reference']['clips']:
        if clip.get('reference_set'):
            from fixed_references import check_fixed_reference
            check_fixed_reference(clip, root)
            continue
        match = re.fullmatch(r'audio/(book\d+/lesson-\d+)/[^/]+\.wav', clip.get('source', ''))
        if not match:
            raise SystemExit(f'Reference {clip["file"]} names no published source clip: {clip.get("source")!r}')
        folder = match.group(1)
        if folder not in manifests:
            manifest = json.loads((root / 'public/audio' / folder / 'generation.json').read_text())
            manifests[folder] = {c['file']: c['sha256'] for c in manifest['clips']}
        if manifests[folder].get(clip['source']) != clip['sha256']:
            raise SystemExit(f'Reference {clip["file"]}: {clip["source"]} in its lesson generation.json no longer has the recorded SHA-256')
        for path in [root / 'public' / clip['source'], root / clip['file']]:
            if sha256(path) != clip['sha256']:
                raise SystemExit(f'Reference {clip["file"]}: {path.relative_to(root)} differs from the recorded SHA-256')


def reference_means(model, rule, root):
    """Means over the archived reference clips; each mean must be within 0.5 Hz of the recipe's recorded mean."""
    check_reference_sources(rule, root)
    if rule['kind'] == 'rhotic_ending':
        return check_rhotic_references(model, rule, root)
    rows = _reference_values(model, rule, root)
    means = {}
    for key in rows[0]:
        mean = float(np.mean([row[key] for row in rows]))
        recorded = rule['reference'][f'{key.removesuffix("_hz")}_mean_hz']
        if abs(mean - recorded) > .5:
            raise SystemExit(f'Reference {key} mean {mean:.1f} Hz differs from the recipe value {recorded} Hz')
        means[key] = mean
    return means


R_VOWELS = {'ɪɹ': 'ɪ', 'ɛɹ': 'ɛ', 'ʊɹ': 'ʊ', 'ɑːɹ': 'ɑː', 'ɔːɹ': 'ɔː', 'iə': 'ɪ', 'eə': 'ɛ', 'uə': 'ʊ'}
NEAR = {'ɪ': 'iː', 'iː': 'ɪ'}


def without_final_r(expected, equivalents, final_r):
    """Expected sequences with the final r sound (ɚ, ɹ, r-coloured vowel, or a spelled-r ə) removed, the vowel before
    it also in its NEAR form (ɪ/iː), then expanded with the word's Mandarin equivalents."""
    from phoneme_ctc import _with_equivalents

    plain = {english: mandarin for english, mandarin in equivalents.items()}
    back = {mandarin: english for english, mandarin in plain.items()}
    found = []
    for sequence in expected:
        phones = [back.get(p, p) for p in sequence.split()]
        if phones[-1] in R_VOWELS:
            stem = phones[:-1] + [R_VOWELS[phones[-1]]]
        elif phones[-1] in ('ɚ', 'ɹ') or (phones[-1] == 'ə' and final_r):
            stem = phones[:-1]
        else:
            continue
        if not stem:
            continue
        forms = [stem] + ([stem[:-1] + [NEAR[stem[-1]]]] if stem[-1] in NEAR else [])
        found += [' '.join(f) for f in forms]
    return [c for c in _with_equivalents(list(dict.fromkeys(found)), plain) if c not in expected]


def vowel_rule_check(model, logp, samples, rate, speed, rule, means, judgment, expected, confusable, replaced=None):
    """The rule replaces its confusables in every length form (batch_recipe.length_key)."""
    from phoneme_ctc import judge

    from batch_recipe import length_key

    replaced = rule['replaces_confusable'] if replaced is None else replaced
    keys = {length_key(c) for c in replaced}
    replaced = list(replaced) + [c for c in confusable if c not in replaced and length_key(c) in keys]
    result = {'rule': f'R3_vowel_{rule["kind"]}', 'applies': judgment['best_confusable'] in replaced, 'replaced': replaced}
    if not result['applies']:
        result['passes'] = False
        return result
    remaining = [c for c in confusable if c not in replaced]
    result['ctc_without_replaced'] = judge(model, logp, expected, remaining)
    checks = ['ctc_without_replaced']
    if rule['kind'] == 'f1_duration':
        measured = measure_vowel(model, logp, samples, rate, rule['sequence'], rule['vowel'], speed)
        above = measured['f1_hz'] - means['f1_hz']
        result['reference_f1_mean_hz'] = round(means['f1_hz'], 1)
        result['f1_above_reference_hz'] = round(above, 1)
        result['f1_ok'] = bool(above >= rule['min_f1_above_reference_hz'])
        result['duration_ok'] = bool(measured['duration_ms'] < rule['max_duration_ms'])
        checks += ['f1_ok', 'duration_ok']
    elif rule['kind'] == 'rhotic_offglide':
        measured = measure_glide(model, logp, samples, rate, rule['sequence'], rule['vowel'])
        limit = rule['max_drop_fraction_of_reference']
        result['reference_drop_mean_hz'] = {'f1': round(means['f1_drop_hz'], 1), 'f2': round(means['f2_drop_hz'], 1)}
        result['f3_drop_ok'] = bool(measured['f3_drop_hz'] >= rule['min_f3_drop_hz'])
        result['f1_glide_ok'] = bool(measured['f1_drop_hz'] < limit * means['f1_drop_hz'])
        result['f2_glide_ok'] = bool(measured['f2_drop_hz'] < limit * means['f2_drop_hz'])
        checks += ['f3_drop_ok', 'f1_glide_ok', 'f2_glide_ok']
    elif rule['kind'] == 'rhotic_ending':
        try:
            measured = measure_glide(model, logp, samples, rate, rule['sequence'], rule['vowel'], to_clip_end=True)
        except RuntimeError as error:
            result.update(passes=False, unmeasurable=str(error))
            return result
        result['f3_drop_ok'] = bool(measured['f3_drop_hz'] >= rule['min_f3_drop_hz'])
        result['f2_drop_ok'] = bool(measured['f2_drop_hz'] >= rule['min_f2_drop_hz'])
        checks += ['f3_drop_ok', 'f2_drop_ok']
    else:
        raise SystemExit(f'Unknown vowel rule kind {rule["kind"]!r}')
    result['measured'] = rounded(measured)
    result['passes'] = bool(result['ctc_without_replaced']['passes'] and all(result[k] for k in checks[1:]))
    return result


class VowelJudge:
    """CTC judgment for one word; when a declared confusable wins, the recipe's vowel rule for the word decides,
    or, for a word without one, an enabled contrast of the voice's acoustic calibration."""

    def __init__(self, model, recipe, root):
        self.model, self.rules, self.root, self.means = model, recipe.get('vowel_rules', {}), root, {}
        self.targets = recipe.get('phoneme_targets', {})
        for word, rule in self.rules.items():
            if rule['kind'] == 'rhotic_ending' and 'replaces_confusable' in rule:
                raise SystemExit(f'vowel_rules.{word}: rhotic_ending derives what it replaces; remove replaces_confusable')
            check_reference_sources(rule, root)
        self.use_calibration, self.calibration = recipe.get('acoustic_calibration', True), None

    def acoustic(self, word, logp, samples, rate, speed, judgment, expected, confusable):
        import acoustic_calibration

        if self.calibration is None:
            self.calibration = acoustic_calibration.load(self.model)
        return acoustic_calibration.acoustic_check(self.model, logp, samples, rate, speed, word, judgment, expected,
                                                   confusable, self.calibration)

    def __call__(self, word, logp, samples, rate, speed, expected, confusable, source=None):
        from phoneme_ctc import judge

        judgment = judge(self.model, logp, expected, confusable)
        result = {'judgment': judgment, 'passes': judgment['passes']}
        rule = self.rules.get(word)
        if not judgment['passes'] and rule:
            if word not in self.means:
                self.means[word] = reference_means(self.model, rule, self.root)
            replaced = None
            if rule['kind'] == 'rhotic_ending':
                import batch_recipe
                replaced = without_final_r(expected, self.targets.get(word, {}).get('mandarin_equivalents', {}),
                                           batch_recipe._final_r(word))
            result['vowel_rule'] = vowel_rule_check(self.model, logp, samples, rate, speed, rule, self.means[word],
                                                    judgment, expected, confusable, replaced)
            result['passes'] = result['vowel_rule']['passes']
        elif not judgment['passes'] and self.use_calibration:
            import acoustic_calibration

            check = self.acoustic(word, logp, samples, rate, speed, judgment, expected, confusable)
            if not (check and check['passes']):
                import batch_recipe

                check = acoustic_calibration.gate_a_check(self.model, logp, source, expected, confusable,
                                                          self.calibration,
                                                          self.targets.get(word, {}).get('expected_stress', {}),
                                                          batch_recipe._final_r(word)) or check
            if check:
                result['vowel_rule'] = check
                result['passes'] = check['passes']
        applied = result.get('vowel_rule')
        result['integrity'] = applied['integrity'] if applied and 'integrity' in applied else {'path': 'ctc'}
        if judgment['passes']:
            result['phoneme_pass_by'] = 'ctc'
        elif result['passes']:
            name = result['vowel_rule']['rule']
            result['phoneme_pass_by'] = name if name.startswith(('acoustic:', 'gate_a:')) else 'vowel_rule:' + name.removeprefix('R3_vowel_')
        else:
            result['phoneme_pass_by'] = None
        return result
