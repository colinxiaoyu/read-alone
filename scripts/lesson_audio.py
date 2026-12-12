"""Assemble approved clips into a complete follow-along lesson."""

from pathlib import Path
import wave

PUBLIC = Path(__file__).resolve().parents[1] / "public"


def build_full_audio(lesson, public_dir=PUBLIC, gap_seconds=2.2):
    sequence = []
    for word in lesson["words"]:
        sequence.extend([word["audio"]["slow"], word["audio"]["meaning"], None, word["audio"]["normal"], None])
    target = public_dir / f"audio/book{lesson['book']}" / f"lesson-{lesson['lesson']}" / f"lesson-{lesson['lesson']}-full.wav"
    temporary = target.with_suffix(".tmp.wav")
    with wave.open(str(temporary), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(24000)
        for clip in sequence:
            if clip is None:
                output.writeframes(b"\0\0" * int(24000 * gap_seconds))
            else:
                with wave.open(str(public_dir / clip), "rb") as source:
                    output.writeframes(source.readframes(source.getnframes()))
    temporary.replace(target)
    return target
