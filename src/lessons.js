export const lessons = [
  { lesson: 62, title: 'After the fire' },
  { lesson: 63, title: 'She was not amused' },
  { lesson: 64, title: 'The Channel Tunnel' },
  { lesson: 65, title: 'Jumbo versus the police' },
  { lesson: 66, title: 'Sweet as honey!' },
  { lesson: 67, title: 'Volcanoes' },
  { lesson: 68, title: 'Persistent' },
  { lesson: 69, title: 'But not murder!' },
  { lesson: 70, title: 'Red for danger' },
];

const storageKey = 'read-alone.lesson.v1';

export function readSelectedLesson() {
  try {
    const selected = Number(localStorage.getItem(storageKey));
    if (lessons.some(item => item.lesson === selected)) return selected;
  } catch { /* The latest course remains available without browser storage. */ }
  return lessons.at(-1).lesson;
}

export function saveSelectedLesson(lesson) {
  try { localStorage.setItem(storageKey, String(lesson)); } catch { /* Selection still works. */ }
}
