"""Recipe drafts for batch lessons: sentence contexts, Chinese prompts and phoneme targets derived from the word list."""

from itertools import product
import json
import re
from pathlib import Path

from generate_cloned_audio import PARTS, default_chinese_text

ROOT = Path(__file__).resolve().parents[1]
VOICE_ID = 'uploaded-teacher-20261207'
EXTRA_PARTS = {'det.': '限定词', 'det..': '限定词', 'phr.': '短语', 'phr': '短语', 'modal v.': '情态动词',
               'a.& n.': '形容词，名词', 'a.& pron.': '形容词，代词', 'n.& a.': '名词，形容词',
               'n. ad.': '名词，副词', 'v.& n.': '动词，名词'}

MULTI = {'i:': 'iː', 'u:': 'uː', 'ɔ:': 'ɔː', 'ə:': 'ɜː', 'ɜ:': 'ɜː', 'a:': 'ɑː', 'ɑ:': 'ɑː',
         'ai': 'aɪ', 'ei': 'eɪ', 'au': 'aʊ', 'əu': 'oʊ', 'ɔi': 'ɔɪ', 'iə': 'iə', 'eə': 'eə', 'uə': 'uə',
         'tʃ': 'tʃ', 'dʒ': 'dʒ', 'əʊ': 'oʊ', 'eɪ': 'eɪ', 'aɪ': 'aɪ', 'aʊ': 'aʊ', 'ɔɪ': 'ɔɪ', 'ʊə': 'uə', 'ɪə': 'iə'}
SINGLE = {'i': 'ɪ', 'ɪ': 'ɪ', 'ʊ': 'ʊ', 'ɛ': 'ɛ', 'e': 'ɛ', 'æ': 'æ', 'ʌ': 'ʌ', 'ɔ': 'ɒ', 'ɒ': 'ɒ', 'u': 'ʊ', 'ə': 'ə',
          'p': 'p', 'b': 'b', 't': 't', 'd': 'd', 'k': 'k', 'g': 'ɡ', 'ɡ': 'ɡ', 'f': 'f', 'v': 'v',
          'θ': 'θ', 'ð': 'ð', 's': 's', 'z': 'z', 'ʃ': 'ʃ', 'ʒ': 'ʒ', 'h': 'h', 'm': 'm', 'n': 'n',
          'ŋ': 'ŋ', 'l': 'l', 'r': 'ɹ', 'w': 'w', 'j': 'j'}
VOWELS = {'iː', 'ɪ', 'ɛ', 'æ', 'ʌ', 'ɒ', 'ʊ', 'uː', 'ə', 'ɜː', 'ɑː', 'ɔː', 'aɪ', 'eɪ', 'aʊ', 'oʊ', 'ɔɪ', 'iə', 'eə', 'uə'}
REDUCED = {'ə', 'ɪ'}
NEIGHBORS = {'iː': ['ɪ', 'eɪ', 'ɛ'], 'ɪ': ['iː', 'eɪ', 'ɛ'], 'i': ['eɪ', 'ɛ'], 'eɪ': ['iː', 'ɪ', 'ɛ', 'aɪ'],
             'ɛ': ['æ', 'ɪ', 'eɪ'], 'æ': ['ɛ', 'ʌ', 'ɑː', 'ə'],
             'uː': ['ʊ', 'oʊ', 'ʌ', 'iː'], 'ʊ': ['uː', 'oʊ', 'ʌ'], 'oʊ': ['uː', 'ʊ', 'ʌ', 'ɔː'], 'əʊ': ['uː', 'ʊ', 'ʌ', 'ɔː'],
             'ʌ': ['ʊ', 'oʊ', 'ɑː', 'æ', 'ə'], 'ə': ['ʌ', 'ɔ', 'ɔː', 'ɑ', 'æ', 'oʊ'], 'ɐ': ['ʌ', 'ɑ', 'æ'],
             'ɑː': ['ʌ', 'æ', 'ɔː'], 'ɑ': ['ʌ', 'æ', 'ɔː'], 'ɒ': ['ʌ', 'oʊ', 'ɔː'], 'ɔ': ['ʌ', 'oʊ', 'ɑ'],
             'ɔː': ['oʊ', 'ɑː', 'ɔ'], 'ɜː': ['ɑː', 'ɔː', 'ɛ'], 'ɚ': ['ɑː', 'ɔː', 'ɛ'],
             'aɪ': ['eɪ', 'ɔɪ', 'ɑː'], 'aʊ': ['oʊ', 'ɔː', 'ɑː'], 'ɔɪ': ['oʊ', 'aɪ', 'ɔː'],
             'iə': ['iː', 'ɛɹ', 'ɪ'], 'ɪɹ': ['iː', 'ɛɹ', 'ɪ'], 'eə': ['ɪɹ', 'æ', 'ɛ'], 'ɛɹ': ['ɪɹ', 'æ', 'ɛ'],
             'uə': ['ɔː', 'uː'], 'ʊə': ['ɔː', 'uː'], 'ʊɹ': ['ɔː', 'uː'], 'ɑːɹ': ['ʌ', 'ɔː'], 'ɔːɹ': ['oʊ', 'ɑː'],
             'əl': ['ʊ', 'oʊ']}
STRONG = {'ə': ['ʌ', 'eɪ', 'æ'], 'ɪ': ['iː', 'ɛ'], 'ɐ': ['ʌ', 'eɪ']}
YOD_DROPPING = {'t', 'd', 'n', 's', 'z', 'l', 'θ'}
WEAK_GROUPS = [{'ɪ', 'ə', 'ɛ', 'i', 'ʌ'}, {'ʊ', 'ə'}]
YOD_BASIS = 'rule: yod dropping after t d n s z l θ (accepted American reading)'
DERIVED_BASES = ('word list', 'IPA override', 'composed from the word-list entries of ')
OLD = "Oxford Learner's Dictionaries"
FINAL_SWAP = {'s': 'z', 'z': 's', 't': 'd', 'd': 't', 'k': 'ɡ', 'ɡ': 'k', 'p': 'b', 'b': 'p', 'f': 'v', 'v': 'f',
              'θ': 's', 'ð': 'd', 'dʒ': 'tʃ', 'tʃ': 'ʃ', 'ʒ': 'ʃ', 'n': 'ŋ', 'ŋ': 'n', 'm': 'n', 'l': 'n'}
LENGTH_GROUPS = [('iː', 'i'), ('uː', 'u', 'ʉ'), ('ɑː', 'ɑ'), ('ɔː', 'ɔ'), ('ɜː', 'ɜ'), ('ɪ', 'ɪː'), ('ʊ', 'ʊː'), ('ɛ', 'ɛː'),
                 ('æ', 'æː')]
LENGTH = {phone: group for group in LENGTH_GROUPS for phone in group}
INITIAL_SWAP = {'m': 'n', 'θ': 's', 'ð': 'd', 'v': 'w', 'w': 'v', 'n': 'l', 'l': 'n', 'ɹ': 'l', 'ʃ': 's', 's': 'ʃ',
                'tʃ': 'ʃ', 'dʒ': 'ʒ', 'p': 'b', 'b': 'p', 't': 'd', 'd': 't', 'k': 'ɡ', 'ɡ': 'k'}


class Unconvertible(ValueError):
    pass


def chinese_text(entry):
    """(text, generated): generated is True when the part of speech is outside the generator's mapping."""
    if entry['pos'] in PARTS:
        return default_chinese_text(entry), False
    if entry['pos'] not in EXTRA_PARTS:
        raise Unconvertible(f'part of speech {entry["pos"]!r} has no Chinese name')
    return f'{EXTRA_PARTS[entry["pos"]]}，{entry["meaning"]}。', True


def contexts(word, is_phrase):
    """Candidate sentences in order; take says which occurrence of the word the clip keeps."""
    capital = word[0].upper() + word[1:]
    end = '' if word.endswith('.') else '.'
    lead = 'The phrase.' if is_phrase or ' ' in word else 'The word.'
    return [{'text': f'{capital}{end}', 'take': 'whole'},
            {'text': f'{capital}!' if end else capital, 'take': 'whole'},
            {'text': f'{capital}, {word}{end}', 'take': 'first'},
            {'text': f'{lead} {word}{end}', 'take': 'last'}]


def _binding(pair):
    """A length mark binds tightest, then closing diphthongs and affricates, then centering diphthongs ending in ə."""
    return 3 if pair[1] == ':' else 1 if pair[1] == 'ə' else 2


def _tokens(variant):
    text = variant.replace('ː', ':').replace('ˈ', "'").replace(' ', '')
    tokens, stressed, i = [], None, 0
    while i < len(text):
        if text[i] in "'ˌ":
            if text[i] == "'" and stressed is None:
                stressed = len(tokens)
            i += 1
            continue
        pair, following = text[i:i + 2], text[i + 1:i + 3]
        if pair in MULTI and not (following in MULTI and _binding(following) > _binding(pair)):
            tokens.append(MULTI[pair])
            i += 2
        elif text[i] in SINGLE:
            tokens.append(SINGLE[text[i]])
            i += 1
        else:
            raise Unconvertible(f'symbol {text[i]!r} in [{variant}]')
    vowels = [n for n, t in enumerate(tokens) if t in VOWELS]
    if not vowels:
        return tokens, None
    if stressed is not None:
        after = [n for n in vowels if n >= stressed]
        stressed = after[0] if after else vowels[-1]
    else:
        full = [n for n in vowels if tokens[n] not in REDUCED]
        stressed = (full or vowels)[0]
    return tokens, stressed


def _final_r(spelling):
    return re.search(r'r[^aeiouy]*e?s?$', spelling.lower().replace(' ', '')) is not None


def _alternatives(tokens, stressed, spelling):
    lower = spelling.lower()
    final_r = _final_r(spelling)
    vowels = [n for n, t in enumerate(tokens) if t in VOWELS]
    last_vowel = vowels[-1] if vowels else None
    options = []
    for n, token in enumerate(tokens):
        final = n == len(tokens) - 1
        if token == 'ɪ' and final:
            alts = ['i', 'ɪ']
        elif token == 'ɪ' and n != stressed:
            alts = ['ɪ', 'ə']
        elif token == 'ɒ':
            alts = ['ɑː', 'ɒ', 'ɔ', 'ɑ']
        elif token == 'ɑː':
            alts = ['ɑː', 'ɑːɹ'] if 'ar' in lower else ['ɑː']
        elif token == 'ɔː':
            alts = ['ɔː', 'ɔːɹ'] if re.search(r'o[oau]?r', lower) else ['ɔː']
        elif token == 'ɜː':
            alts = ['ɜː', 'ɚ']
        elif token == 'ə' and n == last_vowel and final_r:
            alts = ['ə', 'ɚ']
        elif token == 'ə' and final:
            alts = ['ə', 'ɐ']
        elif token == 'iə':
            alts = ['ɪɹ', 'iə', 'ɪ ɚ'] if final_r else ['iː ə', 'i ə', 'iə']
        elif token == 'eə':
            alts = ['ɛɹ', 'eə'] if final_r else ['eə']
        elif token == 'uə':
            alts = ['ʊɹ', 'ʊə'] if final_r else ['ʊə']
        elif token == 'oʊ':
            alts = ['oʊ', 'əʊ']
        elif token == 'l' and n > 0 and tokens[n - 1] not in VOWELS and (final or tokens[n + 1] not in VOWELS):
            alts = ['əl', 'ɪ l', 'l']
        else:
            alts = [token]
        options.append(alts)
    return options


def yod_variants(sequence, with_positions=False):
    """Sequences without the j that follows an alveolar (t d n s z l θ), the accepted American yod dropping."""
    phones = sequence.split()
    spots = [n for n in range(1, len(phones)) if phones[n] == 'j' and phones[n - 1] in YOD_DROPPING]
    variants = []
    for mask in range(1, 2 ** len(spots)):
        drop = {spot for bit, spot in enumerate(spots) if mask >> bit & 1}
        kept = [n for n in range(len(phones)) if n not in drop]
        text = ' '.join(phones[n] for n in kept)
        variants.append((text, kept) if with_positions else text)
    return variants


def neutral(a, b, stressed, following, following_is_last, final_r):
    """Two vowels that count as one in this position: weak vowels of an unstressed syllable, and ɪ/iː in any of their
    length forms before r (a word-final ə of a word spelled with a final r counts as r)."""
    if not stressed and any(a in group and b in group for group in WEAK_GROUPS):
        return True
    before_r = following in ('ɹ', 'ɚ') or (following == 'ə' and following_is_last and final_r)
    return before_r and a != b and {a, b} <= {'ɪ', 'ɪː', 'iː', 'i'}


def neutralized(candidate, sequence, stress, final_r):
    phones, other = sequence.split(), candidate.split()
    if len(phones) != len(other):
        return False
    diff = [n for n, (x, y) in enumerate(zip(phones, other)) if x != y]
    return bool(diff) and all(neutral(phones[n], other[n], n in stress, phones[n + 1] if n + 1 < len(phones) else None,
                                      n + 2 == len(phones), final_r)
                              for n in diff)


def length_forms(sequence):
    """Every spelling of the sequence with each phone replaced by the members of its LENGTH_GROUPS entry."""
    return [' '.join(combo) for combo in product(*[LENGTH.get(p, (p,)) for p in sequence.split()])]


def length_key(sequence):
    return ' '.join(LENGTH[p][0] if p in LENGTH else p for p in sequence.split())


def systematic_confusables(expected, stress, final_r):
    """Every expected sequence with: each vowel moved to each NEIGHBORS entry, each consonant deleted, a word-initial
    vowel swapped between weak and strong forms, j deleted or fronted to i (with or without the phone before it), the
    first or last phone dropped, the final and initial consonant swaps, each ctc_directions direction alone and two of
    them together; then every one of those in each of its length_forms. Left out: anything in expected, any sequence
    that differs from an expected one only by neutral() vowels (stress: expected sequence → stressed phone indices, one
    per word), and length forms that are only another length of an expected sequence."""
    import ctc_directions

    found = []

    def add(phones):
        text = ' '.join(p for p in phones if p)
        if (text and text not in expected and text not in found
                and not any(neutralized(text, e, stress[e], final_r) for e in expected)):
            found.append(text)

    for sequence in expected:
        phones = sequence.split()
        for n, phone in enumerate(phones):
            for swap in NEIGHBORS.get(phone, []):
                add(phones[:n] + [swap] + phones[n + 1:])
            if phone not in VOWELS | set(NEIGHBORS):
                add(phones[:n] + phones[n + 1:])
            if phone == 'j':
                add(phones[:n] + ['i'] + phones[n + 1:])
                if n:
                    add(phones[:n - 1] + ['i'] + phones[n + 1:])
        if phones[0] in STRONG:
            for swap in STRONG[phones[0]]:
                add([swap] + phones[1:])
        elif phones[0] in VOWELS:
            add(['ə'] + phones[1:])
        if len(phones) > 1:
            add(phones[1:])
            add(phones[:-1])
        if phones[-1] in FINAL_SWAP:
            add(phones[:-1] + [FINAL_SWAP[phones[-1]]])
        if phones[0] in INITIAL_SWAP and len(phones) > 1:
            add([INITIAL_SWAP[phones[0]]] + phones[1:])
    declared = [e for e in expected if e in stress]
    for name in ctc_directions.DIRECTIONS:
        for text in ctc_directions.direction_confusables(name, declared, stress, final_r):
            add(text.split())
    for text in ctc_directions.direction_combinations(declared, stress, final_r):
        add(text.split())
    expected_lengths = {length_key(e) for e in expected}
    for text in list(found):
        for form in length_forms(text):
            if length_key(form) not in expected_lengths:
                add(form.split())
    return found


def refresh_confusables(word, targets):
    """The word's targets with the systematic confusables it lacks appended after the ones it has."""
    missing = [c for c in systematic_confusables(targets['expected'], targets['expected_stress'], _final_r(word))
               if c not in targets['confusable']]
    return {**targets, 'confusable': targets['confusable'] + missing}, missing


def _options(variant, spelling, sources=None):
    """Alternatives per token and the stressed token; each word of a phrase gets its own word-final rules.

    sources pairs each spelled part with its source IPA; a part takes as many space-separated
    chunks of the variant as its source IPA has, so one word may span several syllables."""
    if sources:
        words = [part for part, _ in sources]
        if ' '.join(words) != ' '.join(spelling.split()):
            raise Unconvertible(f'source parts {words} do not spell {spelling!r}')
        chunks, sizes = variant.replace('-', '').split(), [len(ipa.split()) for _, ipa in sources]
        if sum(sizes) != len(chunks):
            raise Unconvertible(f'[{variant}] has {len(chunks)} chunks but the source parts have {sum(sizes)}')
        ends = [sum(sizes[:n + 1]) for n in range(len(sizes))]
        parts = [''.join(chunks[end - size:end]) for end, size in zip(ends, sizes)]
    else:
        parts = variant.replace('-', '').split()
        words = re.split(r'[\s-]+', spelling.strip())
    if len(parts) > 1 and len(parts) != len(words):
        raise Unconvertible(f'[{variant}] has {len(parts)} words but {spelling!r} has {len(words)}')
    pieces = [_tokens(part) for part in parts]
    tokens = [t for part_tokens, _ in pieces for t in part_tokens]
    options, stressed, word_stress = [], None, set()
    for n, (part, (part_tokens, local)) in enumerate(zip(parts, pieces)):
        if local is not None:
            word_stress.add(len(options) + local)
        if stressed is None and local is not None and ("'" in part or 'ˈ' in part):
            stressed = len(options) + local
        options += _alternatives(part_tokens, local, words[n] if len(parts) > 1 else spelling)
    if stressed is None:
        vowels = [n for n, t in enumerate(tokens) if t in VOWELS]
        if not vowels:
            return options, None, word_stress
        full = [n for n in vowels if tokens[n] not in REDUCED]
        stressed = (full or vowels)[0]
    return options, stressed, word_stress


def _primary(options, stressed):
    firsts = [a[0] for a in options]
    return ' '.join(firsts), len(' '.join(firsts[:stressed]).split())


def primary_sequence(phonetic, spelling):
    """First expected sequence of the first usable variant and the index of its stressed vowel."""
    for variant in phonetic_variants(phonetic):
        if variant.startswith('-') or variant.endswith('-') or '(' in variant:
            continue
        options, stressed, _ = _options(variant, spelling)
        if stressed is not None:
            return _primary(options, stressed)
    raise Unconvertible(f'no vowel in {phonetic}')


def phonetic_variants(phonetic):
    body = phonetic.strip().removeprefix('[').removesuffix(']').strip()
    return [v.strip() for v in body.split(',') if v.strip()]


def phoneme_targets(entry, entries, label='word list', sources=None):
    """Expected and confusable sequences from the word-list phonetic; phrases without one use their words' entries."""
    phonetic = entry['phonetic'].strip()
    source = label
    if not phonetic:
        parts = entry['word'].split()
        if len(parts) < 2:
            raise Unconvertible('no phonetic in the word list')
        pieces = []
        for part in parts:
            match = next((e for e in entries if e['word'].lower() == part.lower() and e['phonetic'].strip()), None)
            match = match or next((e for e in all_entries() if e['word'].lower() == part.lower() and e['phonetic'].strip()), None)
            if match is None:
                raise Unconvertible(f'no phonetic for {part!r}, needed to compose the phrase')
            pieces.append(phonetic_variants(match['phonetic'])[0])
        phonetic = '[ ' + ' '.join(pieces) + ' ]'
        source = 'composed from the word-list entries of ' + ', '.join(parts)
    variants, skipped = [], []
    for variant in phonetic_variants(phonetic):
        if variant.startswith('-') or variant.endswith('-') or '(' in variant:
            skipped.append(variant)
            continue
        options, stressed, word_stress = _options(variant, entry['word'], sources)
        if stressed is not None:
            variants.append((options, word_stress))
    if not variants:
        raise Unconvertible(f'no vowel in {phonetic}')
    expected, basis, stress = [], {}, {}
    for options, word_stress in variants:
        for combo in product(*options):
            sequence = ' '.join(combo)
            if sequence not in expected:
                expected.append(sequence)
                basis[sequence] = f'{source} {phonetic}'
                stress[sequence] = [len(' '.join(combo[:n]).split()) for n in sorted(word_stress)]
    for sequence in list(expected):
        for variant, kept in yod_variants(sequence, with_positions=True):
            if variant not in expected:
                expected.append(variant)
                basis[variant] = YOD_BASIS
                stress[variant] = [kept.index(n) for n in stress[sequence]]
    final_r = _final_r(entry['word'])
    confusable = systematic_confusables(expected, stress, final_r)
    if not confusable:
        raise Unconvertible(f'no confusable sequence could be derived from {expected}')
    note = f'; partial or optional variants not used: {", ".join(skipped)}' if skipped else ''
    return {'expected': expected, 'confusable': confusable, 'expected_basis': basis, 'expected_stress': stress,
            'source': f'{source}: {phonetic}{note}'}


def check_targets(word, targets):
    """Each expected sequence names its basis (word list, IPA override, the yod rule, or OLD's BrE/NAmE transcription)
    and its stressed phones; the confusables include every systematic one and no neutralized form."""
    expected = targets.get('expected', [])
    basis = targets.get('expected_basis')
    if type(basis) is not dict or set(basis) != set(expected):
        raise SystemExit(f'phoneme_targets.{word}.expected_basis must name a basis for exactly the expected sequences')
    for sequence, text in basis.items():
        if text == YOD_BASIS:
            if not any(sequence in yod_variants(other) for other in expected if basis[other] != YOD_BASIS):
                raise SystemExit(f'phoneme_targets.{word}: {sequence!r} is not a yod-dropped form of another expected sequence')
        elif not (type(text) is str and (text.startswith(DERIVED_BASES + (OLD,)))):
            raise SystemExit(f'phoneme_targets.{word}: {sequence!r} has no word-list, rule or dictionary source ({text!r})')
    stress = targets.get('expected_stress')
    if type(stress) is not dict or set(stress) != set(expected) or not all(
            type(v) is list and v and all(type(n) is int and 0 <= n < len(s.split()) for n in v) for s, v in stress.items()):
        raise SystemExit(f'phoneme_targets.{word}.expected_stress must list the stressed phone indices of every expected sequence')
    final_r = _final_r(word)
    confusable = targets.get('confusable', [])
    missing = [c for c in systematic_confusables(expected, stress, final_r) if c not in confusable]
    if missing:
        raise SystemExit(f'phoneme_targets.{word} lacks systematic confusables {missing}')
    neutral_forms = [c for c in confusable if any(neutralized(c, e, stress[e], final_r) for e in expected)]
    if neutral_forms:
        raise SystemExit(f'phoneme_targets.{word} lists neutralized forms of expected sequences as confusable: {neutral_forms}')


def all_entries():
    return json.loads((ROOT / 'words/nce_words.json').read_text())


def book_entries(book):
    return [w for w in all_entries() if w['book'] == book]


def ipa_overrides(book, path=None):
    """words/book{B}_ipa_overrides.json → {(book, lesson, word): item}; the file must have no _unresolved entries."""
    path = Path(path or ROOT / f'words/book{book}_ipa_overrides.json')
    if not path.exists():
        return {}
    data = json.loads(path.read_text())
    if data.get('_unresolved'):
        raise SystemExit(f'{path} still has unresolved words: {data["_unresolved"]}')
    result = {}
    for item in data['items']:
        if (type(item) is not dict or type(item.get('book')) is not int or type(item.get('lesson')) is not int
                or not all(type(item.get(k)) is str and item[k].strip() for k in ['word', 'ipa', 'note'])
                or type(item.get('sources')) is not list or not item['sources']
                or not all(type(x) is dict and all(type(x.get(k)) is str and x[k].strip() for k in ['part', 'ipa', 'source'])
                           for x in item['sources'])):
            raise SystemExit(f'{path}: item needs book, lesson, word, ipa, note and sources [{{part, ipa, source}}]: {item!r}')
        if '[' in item['ipa'] or ']' in item['ipa']:
            raise SystemExit(f'{path}: write the ipa of {item["word"]!r} without brackets')
        key = (item['book'], item['lesson'], item['word'])
        if key in result:
            raise SystemExit(f'{path}: {key} is listed twice')
        result[key] = item
    return result


def override_parts(item):
    return [(x['part'], x['ipa']) for x in item['sources']]


def draft(book, lesson, title, overrides=None):
    """A new recipe and the list of items the batch cannot derive (each needs an agent)."""
    entries = book_entries(book)
    words = [w for w in entries if w['lesson_seq'] == lesson]
    if not words:
        raise SystemExit(f'No words for book {book} lesson {lesson}')
    base = f'voices/{VOICE_ID}/lessons/book{book}-{lesson}'
    recipe = {'book': book, 'lesson': lesson, 'review_rules': 2, 'title': title,
              'seed_base': (book * 1000 + lesson) * 100, 'voice_profile': f'voices/{VOICE_ID}/profile.json',
              'english_text': {}, 'chinese_text': {}, 'trim_file': f'{base}/trims.json', 'raw_archive': f'{base}/raw',
              'approved_manifest': f'public/audio/book{book}/lesson-{lesson}/generation.json',
              'review_report': f'{base}/raw/review-final.json', 'english_seeds': {}, 'chinese_seeds': {},
              'phoneme_targets': {}, 'vowel_rules': {}, 'asr_homophones': {},
              'batch': {'generated_chinese_text': [], 'manual': {}, 'target_sources': {}}}
    overrides = ipa_overrides(book) if overrides is None else overrides
    for entry in words:
        word = entry['word']
        try:
            text, generated = chinese_text(entry)
            if generated:
                recipe['chinese_text'][word] = text
                recipe['batch']['generated_chinese_text'].append(word)
        except Unconvertible as error:
            recipe['batch']['manual'].setdefault(word, []).append(f'chinese_text: {error}')
        try:
            override = overrides.get((book, lesson, word))
            source_entry = {**entry, 'phonetic': f'[ {override["ipa"]} ]'} if override else entry
            label = f'IPA override words/book{book}_ipa_overrides.json' if override else 'word list'
            targets = phoneme_targets(source_entry, entries, label, override_parts(override) if override else None)
            source = targets.pop('source')
            recipe['batch']['target_sources'][word] = f'IPA override, words/book{book}_ipa_overrides.json: {source}' if override else source
            if override:
                recipe['batch'].setdefault('ipa_override_sources', {})[word] = {k: override[k] for k in ['ipa', 'sources', 'note']}
            recipe['phoneme_targets'][word] = targets
        except Unconvertible as error:
            recipe['batch']['manual'].setdefault(word, []).append(f'phoneme_targets: {error}')
    return recipe
