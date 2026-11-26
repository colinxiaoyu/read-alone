import json
import re
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
from faster_whisper import WhisperModel

public = Path(sys.argv[1])
lessons = [int(x) for x in sys.argv[2].split(',')]
out = Path(sys.argv[3])
only = set(sys.argv[4].split(',')) if len(sys.argv) > 4 else None

model = WhisperModel('small', device='cpu', compute_type='int8', cpu_threads=int(__import__('os').environ.get('ASR_THREADS','1')),
                     download_root=str(Path.home() / '.cache/read-alone/whisper'), local_files_only=True)


def tokens(t):
    return re.findall(r'[a-z]+', t.lower())


def segments_of(x, rate):
    frame = round(rate * .01)
    n = len(x) // frame
    rms = np.sqrt(np.mean(x[:n * frame].reshape(n, frame) ** 2, axis=1))
    thr = max(rms.max() * .05, .002)
    act = rms > thr
    segs = []
    start = None
    for i, a in enumerate(list(act) + [False]):
        if a and start is None:
            start = i
        if not a and start is not None:
            segs.append([start, i])
            start = None
    merged = []
    for s in segs:
        if merged and s[0] - merged[-1][1] < 6:
            merged[-1][1] = s[1]
        else:
            merged.append(s)
    info = [{'start': a / 100, 'end': b / 100, 'peak_rms': round(float(rms[a:b].max()), 4)} for a, b in merged]
    first, last = merged[0], merged[-1]
    return {'segments': info,
            'tail_rms_ratio': round(float(rms[last[1] - 2:last[1]].mean() / rms.max()), 3),
            'head_rms_ratio': round(float(rms[first[0]:first[0] + 2].mean() / rms.max()), 3),
            'peak': round(float(np.abs(x).max()), 4), 'duration': round(len(x) / rate, 3)}


report = []
for lesson in lessons:
    data = json.loads((public / f'data/book2/lesson-{lesson}.json').read_text())
    for w in data['words']:
        if only and w['word'] not in only:
            continue
        for kind in ['slow', 'normal', 'meaning']:
            path = public / w['audio'][kind]
            audio, rate = sf.read(path, dtype='float32')
            x = np.interp(np.arange(round(len(audio) * 16000 / rate)) / 16000,
                          np.arange(len(audio)) / rate, audio).astype('float32')
            lang = 'zh' if kind == 'meaning' else 'en'
            segs, _ = model.transcribe(x, language=lang, beam_size=3, word_timestamps=True,
                                       vad_filter=False, condition_on_previous_text=False)
            segs = list(segs)
            text = ' '.join(s.text.strip() for s in segs)
            rec = {'lesson': lesson, 'word': w['word'], 'kind': kind, 'recognized': text,
                   'words': [[ww.word, round(ww.start, 2), round(ww.end, 2), round(ww.probability, 3)]
                             for s in segs for ww in (s.words or [])],
                   **segments_of(audio, rate)}
            if lang == 'en':
                rec['exact'] = tokens(text) == tokens(w['word'])
                rec['question'] = '?' in text
            report.append(rec)
            print(json.dumps({k: rec[k] for k in ['lesson', 'word', 'kind', 'recognized']}, ensure_ascii=False), flush=True)
out.write_text(json.dumps(report, ensure_ascii=False, indent=1))
