#!/usr/bin/env python3
import argparse
import os
import shutil
import hashlib
import json
import math
import struct
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

parser = argparse.ArgumentParser(description='Assemble a 1920x1080, 25 fps course MP4 from browser video and recorded playback events.')
parser.add_argument('--book', type=int, default=2)
parser.add_argument('--lesson', type=int, required=True)
parser.add_argument('--capture-dir', type=Path, required=True)
parser.add_argument('--output', type=Path, help='MP4 path; Mac default is /Volumes/SSD/视屏/新概念第N册/第NNN课.mp4')
parser.add_argument('--report', type=Path, help='JSON validation report; defaults next to the MP4')
parser.add_argument('--ffmpeg', default=os.environ.get('READ_ALONE_FFMPEG'), help='FFmpeg executable; otherwise use imageio-ffmpeg')
parser.add_argument('--ffprobe', default=os.environ.get('READ_ALONE_FFPROBE'), help='FFprobe executable; otherwise use PyAV from the selected Python environment')
args = parser.parse_args()
if args.book <= 0 or args.lesson <= 0:
    parser.error('--book and --lesson must be positive')
if args.output is None:
    if sys.platform != 'darwin':
        parser.error('The default output location is Mac-only; specify --output on other systems')
    book_name = {1: '一', 2: '二', 3: '三', 4: '四'}.get(args.book, str(args.book))
    args.output = Path('/Volumes/SSD/视屏') / f'新概念第{book_name}册' / f'第{args.lesson:03d}课.mp4'

import numpy as np
import soundfile as sf
if args.ffmpeg:
    FFMPEG = args.ffmpeg
else:
    import imageio_ffmpeg
    FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
if not args.ffprobe:
    import av


def run(command, binary=False):
    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode:
        raise RuntimeError(result.stderr.decode())
    return result.stdout if binary else result.stdout.decode()


def sha256(file):
    return hashlib.sha256(Path(file).read_bytes()).hexdigest()


def ratio(value):
    fraction = Fraction(value.replace(':', '/')) if isinstance(value, str) else Fraction(value.numerator, value.denominator)
    return f'{fraction.numerator}/{fraction.denominator}'


def frame_times(file):
    if args.ffprobe:
        frames = json.loads(run([args.ffprobe, '-v', 'error', '-select_streams', 'v:0', '-show_frames',
                                 '-show_entries', 'frame=best_effort_timestamp_time', '-of', 'json', str(file)]))
        return np.array([float(frame['best_effort_timestamp_time']) for frame in frames['frames']])
    with av.open(str(file)) as container:
        return np.array([float(frame.pts * frame.time_base) for frame in container.decode(video=0)])


def check_visual_sync(file, clips, record):
    times = frame_times(file)
    assert abs(times[0]) < .001, 'Final video origin is not zero'
    assert np.allclose(np.diff(times), .04, atol=.001), 'Final video frames are not 25 fps'
    slow = [item for item in clips if item['kind'] == 'slow']
    checks = []
    for index in sorted({0, len(slow) // 2, len(slow) - 1}):
        item = slow[index]
        layout = next(entry for entry in record['trace']['layout_checks'] if entry['audio_id'] == item['audio_id'])
        box = next(node for node in layout['nodes'] if node['name'] == 'current-word')
        x, y = math.floor(box['x']), math.floor(box['y'])
        width, height = math.ceil(box['x'] + box['width']) - x, math.ceil(box['y'] + box['height']) - y
        expected = item['video_start_seconds']
        selected = np.flatnonzero((times >= expected - .24) & (times <= expected + .24))
        assert len(selected) >= 8
        pixels = run([FFMPEG, '-v', 'error', '-copyts', '-i', str(file), '-vf',
                      f"select='between(n,{selected[0]},{selected[-1]})',format=rgb24,crop={width}:{height}:{x}:{y}:exact=1",
                      '-frames:v', str(len(selected)), '-fps_mode', 'passthrough', '-f', 'rawvideo', 'pipe:1'], binary=True)
        frames = np.frombuffer(pixels, np.uint8).reshape(-1, height, width, 3)
        assert len(frames) == len(selected), 'Decoded visual frames and timestamps differ'
        masks = ((frames[:, :, :, 0] > 120) & (frames[:, :, :, 1] < 130) & (frames[:, :, :, 2] < 130)
                 & (frames[:, :, :, 0] > frames[:, :, :, 1] * 1.5)
                 & (frames[:, :, :, 0] > frames[:, :, :, 2] * 1.5))
        template_index = int(np.argmin(np.abs(times[selected] - (expected + .12))))
        template = masks[template_index]
        assert np.count_nonzero(template) > 50, f'No red current-word text: {item["word"]}'
        intersection = np.count_nonzero(masks & template, axis=(1, 2))
        union = np.count_nonzero(masks | template, axis=(1, 2))
        similarities = intersection / np.maximum(union, 1)
        matched = similarities >= .85
        assert not matched[0] and matched[template_index], f'No visible word transition: {item["word"]}'
        first = int(np.flatnonzero(matched)[0])
        observed = float(times[selected[first]])
        error = observed - expected
        assert abs(error) <= .080001, f'Video/audio timing differs for {item["word"]}: {error:.4f}s'
        checks.append({'word': item['word'], 'audio_id': item['audio_id'],
                       'audio_start_seconds': expected, 'red_word_frame_seconds': observed,
                       'visual_alignment_error_seconds': error, 'maximum_error_seconds': .08,
                       'decoded_frame_index': int(selected[first]), 'bbox': [x, y, width, height],
                       'previous_frame_red_mask_similarity': float(similarities[first - 1]),
                       'first_red_frame_similarity': float(similarities[first])})
    return checks


def probe(file):
    if args.ffprobe:
        result = json.loads(run([args.ffprobe, '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(file)]))
        for stream in result['streams']:
            if stream['codec_type'] == 'video':
                stream['track_id'] = int(stream['id'], 0)
                stream['sample_aspect_ratio'] = ratio(stream['sample_aspect_ratio'])
                stream['display_aspect_ratio'] = ratio(stream['display_aspect_ratio'])
                stream['average_rate'] = ratio(stream['avg_frame_rate'])
                stream['metadata'] = stream.get('tags', {})
        return result
    with av.open(str(file)) as container:
        streams = []
        for stream in container.streams:
            codec = stream.codec_context
            item = {'codec_type': stream.type, 'codec_name': codec.name}
            if stream.type == 'video':
                item.update(width=codec.width, height=codec.height, pix_fmt=codec.format.name,
                            sample_aspect_ratio=ratio(stream.sample_aspect_ratio),
                            display_aspect_ratio=ratio(stream.display_aspect_ratio),
                            average_rate=ratio(stream.average_rate), track_id=stream.id,
                            metadata=dict(stream.metadata))
            elif stream.type == 'audio':
                item.update(sample_rate=codec.sample_rate, channels=len(codec.layout.channels))
            streams.append(item)
        return {'streams': streams, 'format': {'duration': container.duration / av.time_base}}


def mp4_structure(file):
    data = Path(file).read_bytes()
    def atoms(start, end):
        while start + 8 <= end:
            size, kind = struct.unpack_from('>I4s', data, start)
            header = 8
            if size == 1:
                size = struct.unpack_from('>Q', data, start + 8)[0]
                header = 16
            elif size == 0:
                size = end - start
            assert size >= header
            yield kind.decode('ascii'), start, start + header, start + size
            start += size
    top = list(atoms(0, len(data)))
    moov = next(item for item in top if item[0] == 'moov')
    mdat = next(item for item in top if item[0] == 'mdat')
    tracks = {}
    for kind, _, payload, end in atoms(moov[2], moov[3]):
        if kind != 'trak':
            continue
        tkhd = next(item for item in atoms(payload, end) if item[0] == 'tkhd')
        body = tkhd[2]
        version = data[body]
        track_offset, matrix_offset = (12, 40) if version == 0 else (20, 52)
        track_id = struct.unpack_from('>I', data, body + track_offset)[0]
        tracks[track_id] = list(struct.unpack_from('>9i', data, body + matrix_offset))
    return {'faststart': moov[1] < mdat[1], 'track_matrices': tracks}


capture = args.capture_dir.resolve()
destination = args.output.resolve()
assert destination.suffix.lower() == '.mp4', '--output must name an MP4 file'
report_file = (args.report or destination.with_suffix('.recording.json')).resolve()
record = json.loads((capture / 'capture.json').read_text())
assert record['book'] == args.book and record['lesson'] == args.lesson, 'Requested book/lesson differs from capture'
assert record['course_key'] == f'{args.book}-{args.lesson}'
assert record['clip_count'] == len(record['expected']) == record['word_count'] * 3
assert record['settings'] == {'volume': 1, 'speed': 1, 'gap': 2.2, 'readMeaning': True, 'loop': False}
source_data = Path(record['public_root']) / f'data/book{args.book}/lesson-{args.lesson}.json'
assert sha256(source_data) == record['source_data_sha256'], 'Course data changed after capture'
candidate = capture / 'encoded-pending.mp4'
assert candidate != destination
assert report_file.suffix == '.json' and report_file != destination, 'Report must be a separate JSON file'
raw_video = capture / 'capture.webm'
assert sha256(raw_video) == record['raw_capture_sha256'], 'Raw video and event trace differ'
pts = frame_times(raw_video)
assert len(pts) > 25
assert np.allclose(np.diff(pts), .04, atol=.001), 'Raw capture frames are not 25 fps'
pixel_bytes = run([FFMPEG, '-v', 'error', '-copyts', '-i', str(raw_video), '-vf', 'scale=1:1,format=rgb24',
                   '-fps_mode', 'passthrough', '-f', 'rawvideo', 'pipe:1'], binary=True)
pixels = np.frombuffer(pixel_bytes, np.uint8).reshape(-1, 3)
assert len(pixels) == len(pts), 'Calibration pixels and decoded frame timestamps differ'
magenta = (pixels[:, 0] > 200) & (pixels[:, 1] < 60) & (pixels[:, 2] > 200)
indices = np.flatnonzero(magenta)
assert len(indices) >= 10, 'Missing visual calibration'
assert np.all(np.diff(indices) == 1), 'Discontinuous visual calibration'
on_frame, off_frame = int(indices[0]), int(indices[-1] + 1)
calibration = record['trace']['calibration']
offset_on = pts[on_frame] - calibration['on_ms'] / 1000
offset_off = pts[off_frame] - calibration['off_ms'] / 1000
assert abs(offset_on - offset_off) <= 0.081, (offset_on, offset_off)
offset = (offset_on + offset_off) / 2
requested_start = calibration['off_ms'] / 1000 + offset + .16
start = float(pts[np.flatnonzero(pts >= requested_start)[0]])
completed = next(item for item in record['trace']['states'] if item['state'] == '本课跟读完成')
requested_end = completed['performance_ms'] / 1000 + offset + 1.4
duration = math.floor((requested_end - start) * 25) / 25
assert duration > 4
assert start + duration <= pts[-1] + .04, 'Capture ended too early'
sample_rate = 24000
track = np.zeros(round(duration * sample_rate), dtype=np.int32)
clip_records = []
for item in record['expected']:
    source = Path(record['public_root']) / item['path']
    assert sha256(source) == item['sha256'], f'Source changed: {source}'
    samples, sr = sf.read(source, dtype='int16')
    assert sr == sample_rate and samples.ndim == 1
    seconds = item['play_start_ms'] / 1000 + offset - start
    first = round(seconds * sample_rate)
    assert first >= 0 and first + len(samples) <= len(track)
    assert not np.any(track[first:first + len(samples)]), f'Overlapping clips: {source}'
    track[first:first + len(samples)] = samples
    clip_records.append({**item, 'video_start_seconds': seconds, 'duration_seconds': len(samples) / sample_rate, 'track_sample_start': first})
assert np.max(np.abs(track)) <= 32767
timeline = capture / 'timeline.wav'
sf.write(timeline, track.astype(np.int16), sample_rate, subtype='PCM_16')
run([FFMPEG, '-v', 'error', '-y', '-copyts', '-i', str(raw_video), '-i', str(timeline), '-filter_complex', f'[0:v]trim=start={start:.6f}:end={start + duration:.6f},setpts=PTS-STARTPTS,setsar=1[v]', '-map', '[v]', '-map', '1:a:0', '-t', f'{duration:.6f}', '-r', '25', '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '160k', '-ar', '48000', '-movflags', '+faststart', str(candidate)])
metadata = probe(candidate)
video_stream = next(item for item in metadata['streams'] if item['codec_type'] == 'video')
audio_stream = next(item for item in metadata['streams'] if item['codec_type'] == 'audio')
assert (video_stream['width'], video_stream['height'], video_stream['codec_name'], video_stream['pix_fmt']) == (1920, 1080, 'h264', 'yuv420p')
assert (video_stream['sample_aspect_ratio'], video_stream['display_aspect_ratio'], video_stream['average_rate']) == ('1/1', '16/9', '25/1')
assert not video_stream['metadata'].get('rotate')
structure = mp4_structure(candidate)
assert structure['faststart']
assert structure['track_matrices'][video_stream['track_id']] == [65536, 0, 0, 0, 65536, 0, 0, 0, 1073741824], 'Rotation or scaling matrix found'
assert (audio_stream['codec_name'], int(audio_stream['sample_rate']), audio_stream['channels']) == ('aac', 48000, 1)
assert abs(float(metadata['format']['duration']) - duration) <= .081
visual_checks = check_visual_sync(candidate, clip_records, record)
decoded = np.frombuffer(run([FFMPEG, '-v', 'error', '-i', str(candidate), '-map', '0:a:0', '-ar', str(sample_rate), '-ac', '1', '-f', 's16le', 'pipe:1'], binary=True), dtype=np.int16).astype(np.float32)
sync_checks = []
for index in sorted({0, len(clip_records) // 2, len(clip_records) - 1}):
    item = clip_records[index]
    reference, sr = sf.read(Path(record['public_root']) / item['path'], dtype='float32')
    voiced = np.flatnonzero(np.abs(reference) > .04)
    assert len(voiced)
    offset_samples = max(0, int(voiced[0]) - 240)
    length = min(len(reference) - offset_samples, sample_rate)
    target = reference[offset_samples:offset_samples + length:3]
    expected_sample = item['track_sample_start'] + offset_samples
    margin = 2400
    window_start = expected_sample - margin
    assert window_start >= 0
    search = decoded[window_start:expected_sample + length + margin:3] / 32768
    values = np.correlate(search, target, mode='valid')
    best = int(np.argmax(values))
    actual_sample = window_start + best * 3
    deviation = (actual_sample - expected_sample) / sample_rate
    aligned_samples = search[best:best + len(target)]
    correlation = float(np.dot(aligned_samples, target) / (np.linalg.norm(aligned_samples) * np.linalg.norm(target)))
    assert abs(deviation) <= .008, deviation
    assert correlation > .95, correlation
    sync_checks.append({'word': item['word'], 'kind': item['kind'], 'audio_alignment_error_seconds': deviation, 'correlation': correlation})
readability = {}
for name in ['current-word', 'phonetic', 'meaning']:
    sizes = [node['font_size_px'] for item in record['trace'].get('layout_checks', []) for node in item['nodes'] if node['name'] == name]
    if sizes:
        readability[name] = {'minimum_font_px_1920': min(sizes), 'minimum_font_px_scaled_to_960': min(sizes) / 2, 'minimum_font_px_scaled_to_640': min(sizes) / 3}
assert readability['current-word']['minimum_font_px_scaled_to_640'] >= 24
if 'phonetic' in readability:
    assert readability['phonetic']['minimum_font_px_scaled_to_640'] >= 16
assert readability['meaning']['minimum_font_px_scaled_to_640'] >= 19
for label, seconds in [('first', clip_records[0]['video_start_seconds'] + .25), ('middle', clip_records[len(clip_records) // 2]['video_start_seconds'] + .25), ('last', duration - .4)]:
    run([FFMPEG, '-v', 'error', '-y', '-ss', f'{seconds:.6f}', '-i', str(candidate), '-vf', 'scale=960:540', '-frames:v', '1', str(capture / f'preview-{label}-960.png')])
destination.parent.mkdir(parents=True, exist_ok=True)
shutil.copyfile(candidate, destination)
assert sha256(destination) == sha256(candidate)
candidate.unlink()
report = {
    'book': args.book, 'lesson': record['lesson'], 'course_key': record['course_key'], 'title': record['title'],
    'method': 'Playwright Chromium browser video; source WAV audio aligned to actual HTMLAudioElement playing events; calibration frames removed',
    'voice_id': record['expected_voice'], 'word_count': record['word_count'], 'clip_count': record['clip_count'],
    'settings': record['settings'], 'layout': record.get('layout'), 'source_data_sha256': record['source_data_sha256'],
    'output': str(destination), 'sha256': sha256(destination), 'bytes': destination.stat().st_size,
    'duration_seconds': float(metadata['format']['duration']), 'width': 1920, 'height': 1080, 'fps': 25,
    'sample_aspect_ratio': '1:1', 'display_aspect_ratio': '16:9', 'rotation_degrees': 0, 'faststart': True,
    'media_validation': ('FFprobe' if args.ffprobe else 'PyAV') + ' stream metadata and MP4 track matrix / atom checks',
    'track_matrix': structure['track_matrices'][video_stream['track_id']],
    'mobile_landscape_text': readability,
    'video_codec': 'h264', 'audio_codec': 'aac', 'audio_sample_rate': 48000, 'audio_channels': 1,
    'calibration': {'on_frame_pts': float(pts[on_frame]), 'off_frame_pts': float(pts[off_frame]), 'offset_on_seconds': offset_on, 'offset_off_seconds': offset_off, 'offset_seconds': offset, 'edge_disagreement_seconds': abs(offset_on - offset_off), 'video_frame_seconds': .04, 'estimated_visual_alignment_bound_seconds': .08},
    'source_timeline': {'first_decoded_frame_pts_seconds': float(pts[0]), 'decoded_frames': len(pts),
                        'calibration_pixel_frames': len(pixels),
                        'trim_semantics': 'copyts preserves source PTS; trim uses absolute source PTS; setpts normalizes selected video to zero'},
    'trim_start_seconds': start, 'first_audio_seconds': clip_records[0]['video_start_seconds'],
    'completion_seconds': completed['performance_ms'] / 1000 + offset - start,
    'last_audio_ended_to_completion_seconds': (completed['performance_ms'] - record['expected'][-1]['ended_ms']) / 1000,
    'final_completion_hold_seconds': duration - (completed['performance_ms'] / 1000 + offset - start),
    'browser_completed_one_pass': True, 'loop_disabled': True, 'audio_order_matches_lesson': True,
    'gap_checks': record['gap_checks'],
    'audio_sync_checks': sync_checks, 'visual_sync_checks': visual_checks, 'clips': clip_records,
}
report_file.parent.mkdir(parents=True, exist_ok=True)
report_file.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
print(json.dumps({key: report[key] for key in ['book', 'lesson', 'output', 'bytes', 'duration_seconds', 'word_count', 'clip_count', 'audio_sync_checks']}, ensure_ascii=False))
