"""Validate the immutable audio inputs used by pronunciation checks."""

import json
from pathlib import Path

from voice_prompt import sha256


def check_fixed_reference(entry, root):
    root = Path(root)
    manifest = json.loads((root / entry['reference_set']).read_text())
    prompt = root / manifest['voice_prompt']['file']
    if sha256(prompt) != manifest['voice_prompt']['sha256']:
        raise SystemExit('Fixed references belong to a different voice prompt')
    expected = manifest['files'].get(entry['file'])
    if expected != entry['sha256'] or sha256(root / entry['file']) != expected:
        raise SystemExit(f'Fixed reference checksum differs: {entry["file"]}')
