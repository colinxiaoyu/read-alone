import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from fixed_references import check_fixed_reference
from batch_lesson_audio import _lessons_js_add


class FixedReferencesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / 'prompt.npz').write_bytes(b'fixed voice')
        (self.root / 'clip.wav').write_bytes(b'fixed reference')
        sha = lambda name: hashlib.sha256((self.root / name).read_bytes()).hexdigest()
        self.entry = {'file': 'clip.wav', 'sha256': sha('clip.wav'), 'reference_set': 'references.json'}
        (self.root / 'references.json').write_text(json.dumps({
            'voice_prompt': {'file': 'prompt.npz', 'sha256': sha('prompt.npz')},
            'files': {'clip.wav': sha('clip.wav')},
        }))

    def test_reference_is_self_contained_without_historical_courses(self):
        check_fixed_reference(self.entry, self.root)

    def test_changed_audio_is_rejected(self):
        (self.root / 'clip.wav').write_bytes(b'changed reference')
        with self.assertRaises(SystemExit):
            check_fixed_reference(self.entry, self.root)

    def test_changed_voice_is_rejected(self):
        (self.root / 'prompt.npz').write_bytes(b'changed voice')
        with self.assertRaises(SystemExit):
            check_fixed_reference(self.entry, self.root)

    def test_first_lesson_can_be_registered_in_an_empty_project(self):
        target = self.root / 'lessons.js'
        target.write_text('export const lessons = [\n];\nexport const book1Lessons = [\n];\n')
        _lessons_js_add(1, 2, 'Is this your...?', target)
        _lessons_js_add(1, 1, 'Excuse me!', target)
        _lessons_js_add(2, 1, 'Lesson 1', target)
        text = target.read_text()
        self.assertIn("  { lesson: 1, title: 'Excuse me!' },\n  { lesson: 2", text)
        self.assertIn("export const lessons = [\n  { lesson: 1, title: 'Lesson 1' },\n];", text)
