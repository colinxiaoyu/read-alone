"""Energy outside the speech of a clip."""

import numpy as np

from phoneme_ctc import align

FRAME_SECONDS = .01
CTC_FRAME_SECONDS = .02
FLOOR_DBFS = -60.0
ABOVE_FLOOR_DB = 10.0
MAX_SEGMENT_SECONDS = .1
MAX_ONSET_SECONDS = .4
SPEECH_RELATIVE_DB = -35.0
NARROWBAND_SHARE = .4
BOUNDARY_LEAD_MS = 30
BOUNDARY_TAIL_MS = 30
BOUNDARY_WINDOW_SECONDS = .03
ZH_ONSET_BEFORE_FIRST_END_SECONDS = .02
ZH_ONSET_BRIDGE_SECONDS = .03


def _dbfs(samples, rate):
    hop = round(rate * FRAME_SECONDS)
    frames = samples[:len(samples) // hop * hop].reshape(-1, hop).astype(np.float64)
    return 20 * np.log10(np.sqrt(np.mean(frames ** 2, axis=1)) + 1e-12)


def speech_span(model, logp, samples, rate, sequence=None, words=None):
    """English (sequence): from the first to the last CTC phone onset, widened while frames stay within SPEECH_RELATIVE_DB
    of the peak. Chinese (words, Whisper's word timestamps): from the start of the first word to the end of the last,
    widened while frames stay above FLOOR_DBFS + ABOVE_FLOOR_DB without a break. Whisper puts the first word at 0 s, so
    the Chinese onset is the start of the loud run (gaps under ZH_ONSET_BRIDGE_SECONDS bridged) that holds the end of
    the first word minus ZH_ONSET_BEFORE_FIRST_END_SECONDS."""
    if (sequence is None) == (words is None):
        raise SystemExit('speech_span needs either the expected phones or the Whisper words of the clip')
    level = _dbfs(samples, rate)
    if sequence is not None:
        onsets = [frame * CTC_FRAME_SECONDS for _, frame in align(model, logp, sequence)]
        first = min(int(onsets[0] / FRAME_SECONDS), len(level) - 1)
        last = min(int(onsets[-1] / FRAME_SECONDS), len(level) - 1)
        loud = level >= level.max() + SPEECH_RELATIVE_DB
    else:
        if not words:
            raise SystemExit('Whisper gave no word timestamps for the Chinese clip')
        duration = len(samples) / rate
        times = [words[0]['start'], words[0]['end'], words[-1]['start'], words[-1]['end']]
        if not all(np.isfinite(t) and 0 <= t <= duration for t in times):
            raise SystemExit(f'Whisper word times {times} fall outside the {duration:.3f} s clip')
        if not (words[0]['end'] > ZH_ONSET_BEFORE_FIRST_END_SECONDS and words[0]['start'] <= words[-1]['start']
                and words[0]['end'] <= words[-1]['end']):
            raise SystemExit(f'Whisper word times {times} do not place a first word ending after '
                             f'{ZH_ONSET_BEFORE_FIRST_END_SECONDS} s before the last word')
        loud = level > FLOOR_DBFS + ABOVE_FLOOR_DB
        anchor = int((words[0]['end'] - ZH_ONSET_BEFORE_FIRST_END_SECONDS) / FRAME_SECONDS)
        if anchor >= len(level) or not loud[anchor]:
            raise SystemExit(f'The Chinese onset anchor {anchor * FRAME_SECONDS:.2f} s is not inside speech')
        first, gap = anchor, 0
        for n in range(anchor - 1, -1, -1):
            if loud[n]:
                first, gap = n, 0
            else:
                gap += 1
                if gap * FRAME_SECONDS >= ZH_ONSET_BRIDGE_SECONDS - 1e-9:
                    break
        # level has whole frames only; an end inside the trailing partial frame ends at the last whole one.
        last = min(int(np.ceil(words[-1]['end'] / FRAME_SECONDS)) - 1, len(level) - 1)
        while last + 1 < len(level) and loud[last + 1]:
            last += 1
        return first, last + 1, level
    while first > 0 and loud[first - 1]:
        first -= 1
    while last + 1 < len(level) and loud[last + 1]:
        last += 1
    return first, last + 1, level


def _narrowband(samples, rate, start, end):
    segment = samples[round(start * rate):round(end * rate)].astype(np.float64)
    spectrum = np.abs(np.fft.rfft(segment * np.hanning(len(segment)))) ** 2
    freqs = np.fft.rfftfreq(len(segment), 1 / rate)
    usable = freqs > 50
    peak = float(freqs[usable][np.argmax(spectrum[usable])])
    band = (freqs >= peak * 2 ** (-1 / 6)) & (freqs <= peak * 2 ** (1 / 6))
    share = float(spectrum[band].sum() / spectrum[usable].sum())
    return {'peak_hz': round(peak, 1), 'third_octave_share': round(share, 3), 'narrowband': share >= NARROWBAND_SHARE}


def _window_dbfs(samples, rate, start, end):
    window = samples[max(0, round(start * rate)):round(end * rate)].astype(np.float64)
    if not len(window):
        raise SystemExit(f'Empty boundary window {start:.3f}–{end:.3f} s')
    return float(20 * np.log10(np.sqrt(np.mean(window ** 2)) + 1e-12))


def energy_boundary(model, raw, rate, trim, sequence, processing, transcribe=None):
    """Silence between the trim edges of the raw take and the detected speech, at the level the export gives the clip.
    A Chinese take has no sequence; transcribe(samples, rate) gives the Whisper words that anchor its speech."""
    from clip_processing import crop_gain, trim as cut

    segment = cut(raw, rate, trim)
    _, _, gain = crop_gain(segment, rate, processing, 'boundary check')
    segment = (segment * gain).astype(np.float32)
    if sequence is None:
        first, end, _ = speech_span(model, None, segment, rate, words=transcribe(segment, rate))
    else:
        first, end, _ = speech_span(model, model.log_probs(segment, rate), segment, rate, sequence)
    length = len(segment) / rate
    threshold = FLOOR_DBFS + ABOVE_FLOOR_DB
    lead_ms = round(first * FRAME_SECONDS * 1000, 1)
    tail_ms = round((length - end * FRAME_SECONDS) * 1000, 1)
    start_db = _window_dbfs(segment, rate, 0, BOUNDARY_WINDOW_SECONDS)
    end_db = _window_dbfs(segment, rate, length - BOUNDARY_WINDOW_SECONDS, length)
    result = {'trim': list(trim), 'gain': round(gain, 3),
              'speech_seconds': [round(first * FRAME_SECONDS, 2), round(end * FRAME_SECONDS, 2)],
              'lead_ms': lead_ms, 'tail_ms': tail_ms,
              'start_dbfs': round(start_db, 1), 'end_dbfs': round(end_db, 1), 'max_dbfs': threshold,
              'min_lead_ms': BOUNDARY_LEAD_MS, 'min_tail_ms': BOUNDARY_TAIL_MS}
    result['start_ok'] = bool(lead_ms >= BOUNDARY_LEAD_MS and start_db <= threshold)
    result['end_ok'] = bool(tail_ms >= BOUNDARY_TAIL_MS and end_db <= threshold)
    result['passes'] = result['start_ok'] and result['end_ok']
    return result


def non_speech_check(model, logp, samples, rate, sequence=None, words=None):
    """sequence: the clip's expected phones for English; words: Whisper's word timestamps of the clip for Chinese."""
    first, end, level = speech_span(model, logp, samples, rate, sequence, words)
    threshold = FLOOR_DBFS + ABOVE_FLOOR_DB
    segments = []
    for lo, hi in [(0, first), (end, len(level))]:
        run = None
        for n in list(range(lo, hi)) + [None]:
            if n is not None and level[n] > threshold:
                run = n if run is None else run
                continue
            if run is not None:
                stop = n if n is not None else hi
                seconds = (stop - run) * FRAME_SECONDS
                if seconds > MAX_SEGMENT_SECONDS:
                    item = {'start_seconds': round(run * FRAME_SECONDS, 2), 'seconds': round(seconds, 2),
                            'max_dbfs': round(float(level[run:stop].max()), 1)}
                    item.update(_narrowband(samples, rate, run * FRAME_SECONDS, stop * FRAME_SECONDS))
                    segments.append(item)
                run = None
    onset = first * FRAME_SECONDS
    return {'speech_seconds': [round(onset, 2), round(end * FRAME_SECONDS, 2)], 'onset_ok': bool(onset <= MAX_ONSET_SECONDS),
            'segments_above_floor': segments, 'narrowband_tones': [s for s in segments if s['narrowband']],
            'passes': bool(onset <= MAX_ONSET_SECONDS and not segments)}
