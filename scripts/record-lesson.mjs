#!/usr/bin/env node
import fs from 'node:fs/promises';
import path from 'node:path';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';

const { values: args } = parseArgs({ options: {
  book: { type: 'string', default: '2' }, lesson: { type: 'string' },
  output: { type: 'string' }, public: { type: 'string' },
  url: { type: 'string', default: 'http://127.0.0.1:8765' },
  playwright: { type: 'string' }, browser: { type: 'string' },
  'expected-voice': { type: 'string', default: 'uploaded-teacher-20261207' },
  'list-width': { type: 'string', default: '45' }, 'list-zoom': { type: 'string', default: '0.8' },
  'timeout-seconds': { type: 'string', default: '600' },
  help: { type: 'boolean', short: 'h' },
} });
if (args.help) {
  console.log(`Record one complete course from the local Read Alone browser app.
Usage: node scripts/record-lesson.mjs --lesson N --output CAPTURE_DIR [options]
  --book N             Book number (default 2)
  --public DIR         Approved public assets (default project public/)
  --url URL            Running app (default http://127.0.0.1:8765)
  --playwright PATH    External Playwright package; READ_ALONE_PLAYWRIGHT also works
  --browser PATH       Chromium executable; READ_ALONE_BROWSER also works
  --expected-voice ID  Required voice (default uploaded-teacher-20261207)
  --list-width N       Left panel percent (default 45)
  --list-zoom N        List zoom (default 0.8)
  --timeout-seconds N  Maximum course playback wait (default 600)
Output: capture.webm, capture.json and verification screenshots in CAPTURE_DIR.
Requires Playwright in a separate tool environment; no project dependency is needed.`);
  process.exit(0);
}
const book = Number(args.book);
const lessonNumber = Number(args.lesson);
assert.ok(Number.isSafeInteger(book) && book > 0, '--book must be a positive integer');
assert.ok(Number.isSafeInteger(lessonNumber) && lessonNumber > 0, '--lesson must be a positive integer');
assert.ok(args.output, '--output is required');
const layout = { width: Number(args['list-width']), zoom: Number(args['list-zoom']) };
assert.ok(layout.width >= 30 && layout.width <= 75 && layout.zoom >= .6 && layout.zoom <= 1.8, 'Layout is outside the app settings range');
const timeout = Number(args['timeout-seconds']) * 1000;
assert.ok(Number.isFinite(timeout) && timeout > 0, '--timeout-seconds must be positive');
const project = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const output = path.resolve(args.output);
const publicRoot = path.resolve(args.public || path.join(project, 'public'));
const baseURL = args.url.replace(/\/$/, '');
assert.ok(['127.0.0.1', 'localhost', '[::1]'].includes(new URL(baseURL).hostname), '--url must point to a local app');
const lessonPath = `data/book${book}/lesson-${lessonNumber}.json`;
const lessonBytes = await fs.readFile(path.join(publicRoot, lessonPath));
const lesson = JSON.parse(lessonBytes);
const expectedVoice = args['expected-voice'];
assert.equal(lesson.book, book);
assert.equal(lesson.lesson, lessonNumber);
assert.equal(lesson.voices.english, expectedVoice);
assert.equal(lesson.voices.chinese, expectedVoice);
const require = createRequire(import.meta.url);
const { chromium } = require(args.playwright || process.env.READ_ALONE_PLAYWRIGHT || 'playwright');
const executablePath = args.browser || process.env.READ_ALONE_BROWSER || chromium.executablePath();
const expected = lesson.words.flatMap((word, index) => ['slow', 'meaning', 'normal'].map(kind => ({ index, word: word.word, kind, path: word.audio[kind] })));
for (const item of expected) {
  item.sha256 = crypto.createHash('sha256').update(await fs.readFile(path.join(publicRoot, item.path))).digest('hex');
}
await fs.mkdir(output, { recursive: true });
await fs.rm(path.join(output, 'capture.json'), { force: true });
const browser = await chromium.launch({
  executablePath,
  headless: true,
  args: ['--autoplay-policy=no-user-gesture-required'],
});
let context;
try {
  context = await browser.newContext({
    viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1,
    locale: 'zh-CN', recordVideo: { dir: output, size: { width: 1920, height: 1080 } },
  });
  await context.addInitScript(({ book, lessonNumber, layout }) => {
    localStorage.setItem('read-alone.lesson.v1', `${book}-${lessonNumber}`);
    localStorage.setItem('read-alone.settings.v2', JSON.stringify({ volume: 1, speed: 1, gap: 2.2, readMeaning: true, loop: false }));
    localStorage.setItem('read-alone.layout.v1', JSON.stringify(layout));
    window.__recording = { events: [], states: [], calibration: {}, layout_checks: [], play_rejections: [] };
    const OriginalAudio = window.Audio;
    let audioId = 0;
    window.Audio = function (...constructorArgs) {
      const audio = new OriginalAudio(...constructorArgs);
      const id = audioId++;
      for (const type of ['playing', 'ended', 'waiting', 'stalled', 'error', 'pause']) {
        audio.addEventListener(type, () => window.__recording.events.push({
          type, id, performance_ms: performance.now(), current_time: audio.currentTime,
          duration: audio.duration, src: audio.currentSrc || audio.src,
          playback_rate: audio.playbackRate, volume: audio.volume,
          error_code: audio.error?.code ?? null, error_message: audio.error?.message || '',
          word: document.querySelector('#current-word')?.textContent || '',
          status: document.querySelector('#state-label')?.textContent || '',
        }));
      }
      const play = audio.play.bind(audio);
      audio.play = () => play().catch(error => {
        window.__recording.play_rejections.push({ id, performance_ms: performance.now(), src: audio.currentSrc || audio.src,
          name: error.name, message: error.message, word: document.querySelector('#current-word')?.textContent || '' });
        throw error;
      });
      audio.addEventListener('playing', () => requestAnimationFrame(() => {
        const nodes = ['current-word', 'phonetic', 'meaning'].map(name => {
          const node = document.getElementById(name);
          if (!node || !node.textContent.trim()) return null;
          const bounds = node.getBoundingClientRect();
          return { name, text: node.textContent, font_size_px: parseFloat(getComputedStyle(node).fontSize),
            x: bounds.x, y: bounds.y, width: bounds.width, height: bounds.height,
            visible_in_viewport: bounds.x >= 0 && bounds.y >= 0 && bounds.right <= innerWidth && bounds.bottom <= innerHeight };
        }).filter(Boolean);
        window.__recording.layout_checks.push({ audio_id: id, nodes });
      }));
      return audio;
    };
    window.Audio.prototype = OriginalAudio.prototype;
    window.addEventListener('DOMContentLoaded', () => {
      let last = '';
      const observer = new MutationObserver(() => {
        const state = document.querySelector('#state-label')?.textContent || '';
        const word = document.querySelector('#current-word')?.textContent || '';
        const key = `${state}|${word}`;
        if (key !== last) {
          last = key;
          window.__recording.states.push({ performance_ms: performance.now(), state, word });
        }
      });
      observer.observe(document.documentElement, { subtree: true, characterData: true, childList: true });
    });
  }, { book, lessonNumber, layout });
  const page = await context.newPage();
  const pageErrors = [];
  page.on('pageerror', error => pageErrors.push(error.message));
  await page.goto(`${baseURL}/#reading`, { waitUntil: 'networkidle' });
  await page.locator('#current-word').waitFor({ state: 'visible' });
  assert.equal((await page.locator('#current-word').textContent()).trim(), lesson.words[0].word);
  assert.equal(await page.locator('#lesson-select').inputValue(), `${book}-${lessonNumber}`);
  assert.match(await page.locator('.header h1').textContent(), new RegExp(`第 ${lessonNumber} 课`));
  const servedLesson = await page.evaluate(async pathname => (await fetch(pathname, { cache: 'no-store' })).json(), lessonPath);
  assert.deepEqual(servedLesson, lesson, 'Served lesson differs from approved source');
  await page.evaluate(() => document.fonts.ready);
  const decodedFiles = await page.evaluate(async paths => {
    const audioContext = new AudioContext();
    const hashes = [];
    for (const pathname of paths) {
      const response = await fetch(pathname);
      if (!response.ok) throw new Error(`Missing audio: ${pathname}`);
      const bytes = await response.arrayBuffer();
      const sha256 = [...new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))].map(value => value.toString(16).padStart(2, '0')).join('');
      const buffer = await audioContext.decodeAudioData(bytes);
      if (buffer.duration <= 0.1 || buffer.numberOfChannels !== 1) throw new Error(`Invalid audio: ${pathname}`);
      hashes.push({ path: pathname, sha256 });
    }
    await audioContext.close();
    return hashes;
  }, expected.map(item => item.path));
  assert.deepEqual(decodedFiles, expected.map(({ path, sha256 }) => ({ path, sha256 })), 'Served audio differs from approved source');
  await page.screenshot({ path: path.join(output, 'ready.png') });
  await page.evaluate(async () => {
    const marker = document.createElement('div');
    marker.id = 'video-sync-calibration';
    marker.style.cssText = 'position:fixed;inset:0;background:#ff00ff;z-index:2147483647;display:none';
    document.body.append(marker);
    await new Promise(resolve => requestAnimationFrame(() => {
      marker.style.display = 'block';
      window.__recording.calibration.on_ms = performance.now();
      resolve();
    }));
  });
  await page.waitForTimeout(600);
  await page.evaluate(async () => {
    await new Promise(resolve => requestAnimationFrame(() => {
      document.querySelector('#video-sync-calibration').remove();
      window.__recording.calibration.off_ms = performance.now();
      resolve();
    }));
  });
  await page.waitForTimeout(1300);
  await page.locator('#play').click();
  try {
    await page.waitForFunction(() => ['本课跟读完成', '声音播放中断'].includes(document.querySelector('#state-label')?.textContent), null, { timeout });
    assert.equal(await page.locator('#state-label').textContent(), '本课跟读完成', 'Course playback failed');
  } catch (error) {
    const scene = await page.evaluate(() => {
      const { events, states, play_rejections } = window.__recording;
      return { state_label: document.querySelector('#state-label')?.textContent ?? null,
        status_detail: document.querySelector('#status-detail')?.textContent ?? null,
        current_word: document.querySelector('#current-word')?.textContent ?? null,
        error_events: events.filter(item => item.type === 'error'), play_rejections,
        last_events: events.slice(-20), last_states: states.slice(-10), event_count: events.length };
    });
    await page.screenshot({ path: path.join(output, 'failure.png') });
    await fs.writeFile(path.join(output, 'failure.json'), JSON.stringify({ book, lesson: lessonNumber, error: error.message, page_errors: pageErrors, ...scene }, null, 2));
    throw error;
  }
  await page.waitForTimeout(1500);
  const trace = await page.evaluate(() => ({ ...window.__recording, capture_end_ms: performance.now(), final_state: document.querySelector('#state-label')?.textContent, final_word: document.querySelector('#current-word')?.textContent }));
  await page.screenshot({ path: path.join(output, 'complete.png') });
  const video = page.video();
  await context.close();
  context = null;
  await video.saveAs(path.join(output, 'capture.webm'));
  const browserVersion = browser.version();
  let plays, ends;
  const gapChecks = [];
  try {
    plays = trace.events.filter(item => item.type === 'playing');
    ends = trace.events.filter(item => item.type === 'ended');
    assert.equal(plays.length, expected.length, 'Unexpected playback event count');
    assert.equal(ends.length, expected.length, 'Unexpected end event count');
    assert.deepEqual(pageErrors, []);
    assert.equal(trace.final_state, '本课跟读完成');
    assert.equal(trace.final_word.trim(), lesson.words.at(-1).word);
    for (let i = 0; i < expected.length; i++) {
      assert.equal(plays[i].src, new URL(expected[i].path, `${baseURL}/`).href);
      const actualPath = expected[i].path;
      assert.equal(plays[i].word.trim(), expected[i].word);
      assert.equal(plays[i].playback_rate, 1);
      assert.equal(plays[i].volume, 1);
      assert.equal(ends[i].id, plays[i].id);
      const bytes = await fs.readFile(path.join(publicRoot, actualPath));
      assert.equal(crypto.createHash('sha256').update(bytes).digest('hex'), expected[i].sha256, 'Source changed during capture');
      expected[i].play_start_ms = plays[i].performance_ms - plays[i].current_time * 1000;
      expected[i].ended_ms = ends[i].performance_ms;
      expected[i].browser_duration_seconds = plays[i].duration;
      expected[i].audio_id = plays[i].id;
      const deviation = (ends[i].performance_ms - expected[i].play_start_ms) / 1000 - plays[i].duration;
      assert.ok(Math.abs(deviation) < 0.25, `Timing deviation: ${actualPath}: played ${(deviation + plays[i].duration).toFixed(3)} s for a ${plays[i].duration.toFixed(3)} s clip (${deviation.toFixed(3)} s)`);
      if (i > 0 && ['meaning', 'normal'].includes(expected[i - 1].kind)) {
        const gapSeconds = (expected[i].play_start_ms - ends[i - 1].performance_ms) / 1000;
        assert.ok(gapSeconds >= 2.15 && gapSeconds <= 2.55, `Follow-along gap differs: ${actualPath}: ${gapSeconds.toFixed(3)} s, expected 2.15-2.55 s`);
        gapChecks.push({ after_word: expected[i - 1].word, after_kind: expected[i - 1].kind, seconds: gapSeconds });
      }
    }
    const failures = trace.events.filter(item => {
      if (!['waiting', 'stalled', 'error', 'pause'].includes(item.type)) return false;
      if (item.type === 'pause' && Math.abs(item.current_time - item.duration) < .001) return false;
      const start = plays.find(play => play.id === item.id);
      const end = ends.find(ended => ended.id === item.id);
      return start && end && item.performance_ms > start.performance_ms && item.performance_ms < end.performance_ms;
    });
    assert.deepEqual(failures, [], 'Playback interrupted');
    const complete = trace.states.find(item => item.state === '本课跟读完成');
    assert.ok(complete, 'Missing completion observation');
    assert.ok(complete.performance_ms - ends.at(-1).performance_ms >= 2150, `Final follow-along gap missing: ${(complete.performance_ms - ends.at(-1).performance_ms).toFixed(0)} ms, expected >= 2150 ms`);
    assert.equal(trace.layout_checks.length, expected.length);
    assert.ok(trace.layout_checks.every(item => item.nodes.every(node => node.visible_in_viewport)), 'Current word details outside viewport');
  } catch (error) {
    await fs.writeFile(path.join(output, 'failure.json'), JSON.stringify({ book, lesson: lessonNumber, error: error.message, page_errors: pageErrors, expected, gap_checks: gapChecks, trace }, null, 2));
    throw error;
  }
  await fs.writeFile(path.join(output, 'capture.json'), JSON.stringify({
    book, lesson: lessonNumber, course_key: `${book}-${lessonNumber}`, title: lesson.title, viewport: { width: 1920, height: 1080 },
    expected_voice: expectedVoice,
    word_count: lesson.words.length, clip_count: expected.length, loop: false,
    settings: { volume: 1, speed: 1, gap: 2.2, readMeaning: true, loop: false },
    layout,
    source_data_sha256: crypto.createHash('sha256').update(lessonBytes).digest('hex'),
    raw_capture_sha256: crypto.createHash('sha256').update(await fs.readFile(path.join(output, 'capture.webm'))).digest('hex'),
    browser: executablePath, browser_version: browserVersion, public_root: publicRoot, expected, trace, page_errors: pageErrors,
    gap_checks: gapChecks,
  }, null, 2));
  console.log(JSON.stringify({ book, lesson: lessonNumber, words: lesson.words.length, clips: expected.length, complete: trace.final_state, output }));

} finally {
  if (context) await context.close();
  await browser.close();
}
