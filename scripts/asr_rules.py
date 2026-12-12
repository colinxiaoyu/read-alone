"""Acceptance rules for ASR results that differ from the target spelling, and pinyin comparison for Chinese."""

import re

from phoneme_ctc import MARGIN_NATS

HOMOPHONE_RECOGNIZED_SLACK_NATS = 1.0
COMPOUND_MAX_WORD_GAP_SECONDS = .05
COMPOUND_SILENCE_DB = -35
COMPOUND_MAX_SILENCE_SECONDS = .08
DIGITS = '零一二三四五六七八九'


def normalize_spelling(text):
    """Lower case, single spaces, no sentence-final punctuation; everything else is kept."""
    return re.sub(r'[.!?…。！？]+$', '', re.sub(r'\s+', ' ', text.strip().lower())).strip()


def spelling_matches(recognized, word):
    """A hyphen or space in the word may be heard as a hyphen, a space or nothing; a separator the word lacks is R2's case."""
    parts = re.split(r'[-\s]+', normalize_spelling(word))
    return re.fullmatch(r'[-\s]?'.join(map(re.escape, parts)), normalize_spelling(recognized)) is not None


def split_compound(recognized, word):
    joined = lambda text: re.sub(r'[-\s]+', '', normalize_spelling(text))
    return re.search(r'[-\s]', normalize_spelling(recognized)) is not None and joined(recognized) == joined(word)


def word_spans(words, target):
    """(first, last) runs of Whisper words whose joined text spells the target by spelling_matches; punctuation at the
    run's two edges belongs to the sentence and is dropped."""
    letters = len(re.sub(r'\W', '', target))
    spans = []
    for first in range(len(words)):
        text = ''
        for last in range(first, len(words)):
            text += words[last]['word']
            if len(re.sub(r'\W', '', text)) > letters:
                break
            if spelling_matches(re.sub(r"^[^\w']+|[^\w']+$", '', text.strip()), target):
                spans.append((first, last))
                break
    return spans


def chinese_number(digits):
    value = int(digits)
    if value >= 10000:
        raise ValueError(f'Number too large for the pinyin comparison: {digits}')
    if value < 10:
        return DIGITS[value]
    parts = []
    for unit, size in [('千', 1000), ('百', 100), ('十', 10)]:
        count, value = divmod(value, size)
        if count:
            parts.append(('' if unit == '十' and count == 1 and not parts else DIGITS[count]) + unit)
        elif parts and value:
            parts.append('零')
    if value:
        parts.append(DIGITS[value])
    return re.sub('零+', '零', ''.join(parts))


def pinyin_syllables(text, heteronym=False):
    """Tone-numbered syllables, each a set of readings; English "be" becomes bi with any tone."""
    from pypinyin import Style, pinyin

    syllables = []
    for piece in re.findall(r'[A-Za-z]+|\d+|[㐀-鿿]+', text):
        if piece.isdigit():
            piece = chinese_number(piece)
        if re.fullmatch(r'[A-Za-z]+', piece):
            if piece.lower() != 'be':
                raise ValueError(f'Latin text in a Chinese meaning: {piece}')
            syllables.append({'bi?'})
            continue
        contextual = pinyin(piece, style=Style.TONE3, neutral_tone_with_five=True)
        if len(contextual) != len(piece):
            raise ValueError(f'pypinyin returned {len(contextual)} syllables for {len(piece)} characters: {piece}')
        if heteronym:
            syllables += [set(phrase) | set(pinyin(char, style=Style.TONE3, neutral_tone_with_five=True, heteronym=True)[0])
                          for char, phrase in zip(piece, contextual)]
        else:
            syllables += [set(c) for c in contextual]
    return syllables


def pinyin_matches(expected, recognized):
    """Expected text uses its contextual reading; a recognized character matches through any of its readings."""
    want = [next(iter(s)) for s in pinyin_syllables(expected)]
    if not want:
        raise SystemExit(f'Expected Chinese text has no syllables: {expected!r}')
    try:
        got = pinyin_syllables(recognized, heteronym=True)
    except ValueError as error:
        return False, want, str(error)
    same = bool(got) and len(want) == len(got) and all(
        any(w[:-1] == g.rstrip('12345?') if w.endswith('?') else w == g for g in readings)
        for w, readings in zip(want, got))
    return same, want, [sorted(r) for r in got]


class WhisperScorer:
    """Sum of text-token log-probabilities from Whisper's alignment pass, without end-of-text; see environment.md."""

    def __init__(self, whisper):
        from faster_whisper.tokenizer import Tokenizer

        self.whisper = whisper
        self.tokenizer = Tokenizer(whisper.hf_tokenizer, whisper.model.is_multilingual, task='transcribe', language='en')

    def encode_audio(self, audio16k):
        from faster_whisper.audio import pad_or_trim
        from faster_whisper.transcribe import get_ctranslate2_storage

        features = self.whisper.feature_extractor(audio16k)
        frames = features.shape[-1] - 1
        encoded = self.whisper.model.encode(get_ctranslate2_storage(pad_or_trim(features)[None]), to_cpu=False)
        return encoded, frames

    def score(self, encoded, text):
        import numpy as np

        output, frames = encoded
        tokens = self.tokenizer.encode(' ' + text.strip())
        result = self.whisper.model.align(output, self.tokenizer.sot_sequence, [tokens], frames, median_filter_width=7)[0]
        probs = np.asarray(result.text_token_probs, dtype=np.float64)
        if len(probs) != len(tokens) or not np.isfinite(probs).all() or (probs <= 0).any():
            raise RuntimeError(f'Whisper alignment returned unusable token probabilities for {text!r}: {probs.tolist()}')
        return float(np.log(probs).sum())

    def best_spelling(self, encoded, word):
        forms = {word, word.capitalize(), f'{word}.', f'{word.capitalize()}.'}
        scores = {form: self.score(encoded, form) for form in forms}
        form = max(scores, key=scores.get)
        return form, scores[form]


ONES = ['zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', 'eleven', 'twelve',
        'thirteen', 'fourteen', 'fifteen', 'sixteen', 'seventeen', 'eighteen', 'nineteen']
TENS = ['', '', 'twenty', 'thirty', 'forty', 'fifty', 'sixty', 'seventy', 'eighty', 'ninety']


def english_number(value):
    if value >= 10000:
        raise ValueError(f'Number too large for the homophone comparison: {value}')
    if value < 20:
        return ONES[value]
    if value < 100:
        return TENS[value // 10] + ('-' + ONES[value % 10] if value % 10 else '')
    if value < 1000:
        return ONES[value // 100] + ' hundred' + (' ' + english_number(value % 100) if value % 100 else '')
    return english_number(value // 1000) + ' thousand' + (' ' + english_number(value % 1000) if value % 1000 else '')


def spoken_form(text):
    """normalize_spelling with every digit run written out in English words."""
    return re.sub(r'\d+', lambda m: english_number(int(m.group())), normalize_spelling(text))


def normalize_ipa(text):
    return re.sub(r"[\s\[\]'ˈˌ]", '', text).replace(':', 'ː').replace('g', 'ɡ')


def exact_homophone_ipa(rule, word, entries):
    """Checks an exact declaration: IPA for the target and every homophone, identical after normalization;
    a word that is in the word list must use one of its word-list readings."""
    homophones = sorted({spoken_form(h) for h in rule['homophones']} - {spoken_form(word)})
    declared = {spoken_form(k): v for k, v in rule.get('ipa', {}).items()}
    missing = [w for w in [spoken_form(word), *homophones] if w not in declared]
    if missing:
        raise SystemExit(f'Exact homophones of {word} need ipa and source for {missing}')
    readings = {}
    for name, item in declared.items():
        if type(item) is not dict or not str(item.get('ipa', '')).strip() or not str(item.get('source', '')).strip():
            raise SystemExit(f'Exact homophone ipa for {name!r} needs nonempty "ipa" and "source"')
        listed = [normalize_ipa(v) for e in entries if spoken_form(e['word']) == name
                  for v in e['phonetic'].strip().strip('[]').split(',') if v.strip()]
        if listed and normalize_ipa(item['ipa']) not in listed:
            raise SystemExit(f'IPA {item["ipa"]!r} for {name!r} is not one of its word-list readings {listed}')
        readings[name] = normalize_ipa(item['ipa'])
    if len(set(readings.values())) != 1:
        raise SystemExit(f'Homophones of {word} declared exact have different IPA: {readings}')
    return next(iter(readings.values()))


def homophone_check(rule, word, recognized, scorer, encoded, ctc, entries):
    """ctc is the word's phoneme judgment from vowel_acoustics.VowelJudge; entries is words/nce_words.json."""
    heard = spoken_form(recognized)
    result = {'rule': 'R1_homophone', 'heard': heard, 'accepted_homophones': rule['homophones'],
              'homophone_kind': 'exact' if rule.get('exact') else 'near'}
    result['heard_is_declared_homophone'] = heard in [spoken_form(h) for h in rule['homophones']]
    if rule.get('exact'):
        result['ipa'] = exact_homophone_ipa(rule, word, entries)
        result['ctc'] = ctc
        result['phoneme_pass_by'] = 'ctc' if ctc['judgment']['passes'] else None
        result['passes'] = bool(result['heard_is_declared_homophone'] and ctc['judgment']['passes'])
        return result
    recognized_score = scorer.score(encoded, recognized)
    target_form, target_score = scorer.best_spelling(encoded, word)
    result['whisper'] = {'recognized_score': round(recognized_score, 3), 'target_form': target_form,
                         'target_score': round(target_score, 3)}
    result['target_near_recognized'] = bool(target_score >= recognized_score - HOMOPHONE_RECOGNIZED_SLACK_NATS)
    result['ctc'] = ctc
    if ctc['judgment']['passes']:
        result['phoneme_pass_by'] = 'ctc'
    elif ctc['passes']:
        name = ctc['vowel_rule']['rule']
        result['phoneme_pass_by'] = name if name.startswith(('acoustic:', 'gate_a:')) else 'vowel_rule:' + name.removeprefix('R3_vowel_')
    else:
        result['phoneme_pass_by'] = None
    result['passes'] = bool(result['heard_is_declared_homophone'] and result['target_near_recognized'] and ctc['passes'])
    if str(result['phoneme_pass_by']).startswith('gate_a:'):
        result['passes'] = False
        result['reason'] = 'gate A requires Whisper to spell the word exactly'
    return result


def compound_check(word, recognized, asr_words, audio, rate, phonemes, logp, expected):
    import numpy as np

    result = {'rule': 'R2_split_compound'}
    result['joined_equals_target'] = split_compound(recognized, word)
    gaps = [float(b['start'] - a['end']) for a, b in zip(asr_words, asr_words[1:])]
    result['asr_word_gaps_seconds'] = [round(g, 3) for g in gaps]
    result['asr_words_adjacent'] = bool(gaps) and bool(max(gaps) < COMPOUND_MAX_WORD_GAP_SECONDS)
    frame = max(1, round(rate * .01))
    rms = np.sqrt(np.mean(audio[:len(audio) // frame * frame].reshape(-1, frame) ** 2, axis=1))
    loud = np.flatnonzero(rms > rms.max() * 10 ** (COMPOUND_SILENCE_DB / 20))
    longest = run = 0
    for quiet in rms[loud[0]:loud[-1] + 1] <= rms.max() * 10 ** (COMPOUND_SILENCE_DB / 20):
        run = run + 1 if quiet else 0
        longest = max(longest, run)
    result['longest_internal_silence_seconds'] = round(longest * .01, 3)
    result['no_internal_silence'] = bool(longest * .01 <= COMPOUND_MAX_SILENCE_SECONDS)
    full, full_score, _ = phonemes.best(logp, expected)
    phones = full.split()
    deletions = {' '.join(phones[:i] + phones[i + 1:]): None for i in range(len(phones))}
    deletion_scores = {seq: phonemes.score(logp, seq) for seq in deletions}
    weakest = max(deletion_scores, key=deletion_scores.get)
    result['ctc'] = {'full': full, 'full_score': round(full_score, 3), 'best_deletion': weakest,
                     'best_deletion_score': round(deletion_scores[weakest], 3)}
    result['full_beats_deletions'] = bool(full_score >= deletion_scores[weakest] + MARGIN_NATS)
    result['passes'] = all(result[k] for k in ['joined_equals_target', 'asr_words_adjacent', 'no_internal_silence', 'full_beats_deletions'])
    return result
