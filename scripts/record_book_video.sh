#!/usr/bin/env bash
# Usage: scripts/record_book_video.sh --book 1 --lessons 4-10 [--port 8899] [--keep-previews DIR]
set -euo pipefail

BOOK=
LESSONS=
PORT=8899
KEEP_PREVIEWS=
OUTPUT_DIR=
while [ $# -gt 0 ]; do
  case "$1" in
    --book) BOOK=$2; shift 2 ;;
    --lessons) LESSONS=$2; shift 2 ;;
    --port) PORT=$2; shift 2 ;;
    --keep-previews) KEEP_PREVIEWS=$2; shift 2 ;;
    --output-dir) OUTPUT_DIR=$2; shift 2 ;;
    *) echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
done
[ -n "$BOOK" ] && [ -n "$LESSONS" ] || { echo 'Usage: --book N --lessons A-B[,C]' >&2; exit 2; }
case "$BOOK" in
  1) BOOK_DIR=新概念第一册 ;;
  2) BOOK_DIR=新概念第二册 ;;
  *) echo "Unsupported book $BOOK" >&2; exit 2 ;;
esac

REPO=$(cd "$(dirname "$0")/.." && pwd)
export TMPDIR=/Volumes/SSD/Developer/tmp/ TMP=/Volumes/SSD/Developer/tmp/ TEMP=/Volumes/SSD/Developer/tmp/
export PATH=/usr/local/n/versions/node/24.11.1/bin:/opt/homebrew/bin:/usr/local/bin:$PATH
VIDEO_TOOLS=/Volumes/SSD/Projects/.tools/read-alone-video
VOICE_PY=/Volumes/SSD/Projects/.tools/read-alone-voice/venv/bin/python
export READ_ALONE_PLAYWRIGHT="$VIDEO_TOOLS/node_modules/playwright"
export READ_ALONE_BROWSER=/Users/colin/Library/Caches/ms-playwright/chromium_headless_shell-1254/chrome-headless-shell-mac-arm64/chrome-headless-shell
export PYTHONPATH="$VIDEO_TOOLS/pydeps${PYTHONPATH:+:$PYTHONPATH}"
OUTPUT_DIR=${OUTPUT_DIR:-"/Volumes/SSD/视屏/$BOOK_DIR"}

LIST=$(python3 -c '
import re, sys
out = []
for part in sys.argv[1].split(","):
    m = re.fullmatch(r"([0-9]+)(?:-([0-9]+))?", part)
    if not m or int(m[1]) < 1 or int(m[2] or m[1]) < int(m[1]):
        sys.exit(f"Bad lesson range: {part!r}")
    out += range(int(m[1]), int(m[2] or m[1]) + 1)
print(" ".join(map(str, sorted(set(out)))))' "$LESSONS") || exit 2
[ -n "$LIST" ] || { echo 'No lessons given' >&2; exit 2; }
if curl -s --max-time 2 -o /dev/null "http://127.0.0.1:$PORT/" || lsof -nP -iTCP:"$PORT" -sTCP:LISTEN > /dev/null 2>&1; then
  echo "Port $PORT is already in use" >&2
  exit 1
fi

for LESSON in $LIST; do
  [ -f "$REPO/public/data/book$BOOK/lesson-$LESSON.json" ] || { echo "Book $BOOK lesson $LESSON has no published audio" >&2; exit 1; }
done
READ_ALONE_FFMPEG="$("$VOICE_PY" -c 'import imageio_ffmpeg;print(imageio_ffmpeg.get_ffmpeg_exe())')"
export READ_ALONE_FFMPEG

TASK=$(mktemp -d "$TMPDIR/read-alone-video.XXXXXX")
SERVER=
cleanup() {
  if [ -n "$SERVER" ]; then
    kill "$SERVER" 2>/dev/null || true
    wait "$SERVER" 2>/dev/null || true
  fi
  rm -rf "$TASK"
}
trap cleanup EXIT

keep_failure() {
  tail -20 "$2" >&2
  echo "Video generation failed for book $BOOK lesson $1" >&2
  exit 1
}

cp "$REPO/scripts/record-lesson.mjs" "$REPO/scripts/assemble-video.py" "$TASK/"
(cd "$REPO" && npx vite build --outDir "$TASK/dist" --emptyOutDir) > "$TASK/build.log" 2>&1 || { tail -20 "$TASK/build.log" >&2; exit 1; }
(cd "$REPO" && exec "$REPO/node_modules/.bin/vite" preview --outDir "$TASK/dist" --host 127.0.0.1 --port "$PORT" --strictPort) > "$TASK/preview.log" 2>&1 &
SERVER=$!
for _ in $(seq 1 60); do
  kill -0 "$SERVER" 2>/dev/null || { cat "$TASK/preview.log" >&2; exit 1; }
  curl -sf "http://127.0.0.1:$PORT/__read_alone__" > /dev/null && break
  sleep 0.5
done
kill -0 "$SERVER" 2>/dev/null || { cat "$TASK/preview.log" >&2; exit 1; }
curl -sf "http://127.0.0.1:$PORT/__read_alone__" > /dev/null || { echo "Preview server did not answer on port $PORT" >&2; exit 1; }

for LESSON in $LIST; do
  CAPTURE="$TASK/capture-$LESSON"
  NAME=$(printf '第%03d课.mp4' "$LESSON")
  REPORT="$TASK/video-recording-$LESSON.json"
  node "$TASK/record-lesson.mjs" --book "$BOOK" --lesson "$LESSON" --public "$REPO/public" \
    --url "http://127.0.0.1:$PORT" --output "$CAPTURE" > "$TASK/record-$LESSON.log" 2>&1 \
    || keep_failure "$LESSON" "$TASK/record-$LESSON.log" "$CAPTURE"
  "$VOICE_PY" "$TASK/assemble-video.py" --book "$BOOK" --lesson "$LESSON" --capture-dir "$CAPTURE" \
    --output "$OUTPUT_DIR/$NAME" --report "$REPORT" > "$TASK/assemble-$LESSON.log" 2>&1 \
    || keep_failure "$LESSON" "$TASK/assemble-$LESSON.log" "$CAPTURE"
  tail -1 "$TASK/assemble-$LESSON.log"
  if [ -n "$KEEP_PREVIEWS" ]; then
    mkdir -p "$KEEP_PREVIEWS"
    for P in first middle last; do cp "$CAPTURE/preview-$P-960.png" "$KEEP_PREVIEWS/book$BOOK-$LESSON-$P.png"; done
  fi
  rm -rf "$CAPTURE"
done
