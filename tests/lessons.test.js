import test from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync } from 'node:fs';
import { courseKey, courses, readSelectedLesson, saveSelectedLesson } from '../src/lessons.js';

function useStorage(t, initial, { failing = false } = {}) {
  const savedCourses = [...courses];
  courses.splice(0, courses.length,
    { book: 1, lesson: 1, title: 'Excuse me!' },
    { book: 1, lesson: 2, title: 'Is this your...?' },
    { book: 2, lesson: 66, title: 'Sweet as honey!' },
    { book: 2, lesson: 70, title: 'Red for danger' });
  t.after(() => { courses.splice(0, courses.length, ...savedCourses); });
  const values = new Map(initial === undefined ? [] : [['read-alone.lesson.v1', initial]]);
  const fail = () => { throw new Error('storage unavailable'); };
  globalThis.localStorage = failing ? { getItem: fail, setItem: fail }
    : { getItem: key => values.get(key) ?? null, setItem: (key, value) => values.set(key, value) };
  t.after(() => { delete globalThis.localStorage; });
  return values;
}

function captureErrors(t) {
  const errors = t.mock.method(console, 'error', () => {});
  return () => errors.mock.calls.map(call => call.arguments);
}

test('every published book 1 lesson is selectable, in order, before book 2', () => {
  const published = readdirSync(new URL('../public/data/book1/', import.meta.url))
    .map(name => Number(name.match(/^lesson-(\d+)\.json$/)?.[1])).filter(Boolean).sort((a, b) => a - b);
  assert.deepEqual(courses.filter(course => course.book === 1).map(course => course.lesson), published);
  if (courses.some(course => course.book === 1) && courses.some(course => course.book === 2)) {
    assert.equal(courses.findIndex(course => course.book === 2) > courses.findIndex(course => course.book === 1), true);
  }
});

test('a clean project has no selected course', t => {
  const savedCourses = [...courses];
  courses.splice(0);
  globalThis.localStorage = { getItem: () => null };
  t.after(() => { courses.push(...savedCourses); delete globalThis.localStorage; });
  assert.equal(readSelectedLesson(), undefined);
});

test('without a saved selection the latest lesson is chosen silently', t => {
  useStorage(t);
  const errors = captureErrors(t);
  assert.equal(readSelectedLesson(), courses.at(-1));
  assert.equal(errors().length, 0);
});

test('a saved book 1 selection is restored', t => {
  const values = useStorage(t);
  saveSelectedLesson(courses.find(course => course.book === 1 && course.lesson === 2));
  assert.equal(values.get('read-alone.lesson.v1'), '1-2');
  assert.equal(courseKey(readSelectedLesson()), '1-2');
});

test('a bare lesson number saved earlier still selects book 2', t => {
  useStorage(t, '66');
  assert.equal(courseKey(readSelectedLesson()), '2-66');
});

test('an unknown saved selection is logged and falls back to the latest lesson', t => {
  useStorage(t, '1-99');
  const errors = captureErrors(t);
  assert.equal(readSelectedLesson(), courses.at(-1));
  assert.equal(errors().length, 1);
  assert.match(errors()[0][0], /无法识别上次选择的课程 "1-99"/);
});

test('storage failures are logged; reading falls back to the latest lesson', t => {
  useStorage(t, undefined, { failing: true });
  const errors = captureErrors(t);
  assert.equal(readSelectedLesson(), courses.at(-1));
  saveSelectedLesson(courses[0]);
  assert.equal(errors().length, 2);
  assert.match(errors()[0][0], /无法读取上次选择的课程/);
  assert.match(errors()[1][0], /无法保存所选课程/);
});
