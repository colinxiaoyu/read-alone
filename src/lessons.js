export const lessons = [
];

export const book1Lessons = [
];

export const books = [
  { book: 1, name: '第一册', lessons: book1Lessons },
  { book: 2, name: '第二册', lessons },
];

export const courses = books.flatMap(({ book, name, lessons: items }) => items.map(item => ({ ...item, book, bookName: name })));

export const courseKey = course => `${course.book}-${course.lesson}`;

const storageKey = 'read-alone.lesson.v1';

export function readSelectedLesson() {
  let stored;
  try {
    stored = localStorage.getItem(storageKey);
  } catch (error) {
    console.error('无法读取上次选择的课程，改为最新一课', error);
    return courses.at(-1);
  }
  if (stored === null) return courses.at(-1);
  // A bare number was saved before book 1 existed and always means book 2.
  const key = /^\d+$/.test(stored) ? `2-${stored}` : stored;
  const selected = courses.find(course => courseKey(course) === key);
  if (selected) return selected;
  console.error(`无法识别上次选择的课程 ${JSON.stringify(stored)}，改为最新一课`);
  return courses.at(-1);
}

export function saveSelectedLesson(course) {
  try {
    localStorage.setItem(storageKey, courseKey(course));
  } catch (error) {
    console.error('无法保存所选课程', error);
  }
}
