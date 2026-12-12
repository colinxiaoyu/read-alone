#!/usr/bin/env bash
# Generate courses in a disposable workspace. Only the final MP4s survive.
set -euo pipefail
BOOK=
LESSONS=
OUTPUT_DIR=
while [ $# -gt 0 ]; do
  case "$1" in
    --book) BOOK=$2; shift 2 ;;
    --lessons) LESSONS=$2; shift 2 ;;
    --output-dir) OUTPUT_DIR=$2; shift 2 ;;
    --help|-h) echo 'Usage: npm run video -- --book 1|2 --lessons A-B[,C] [--output-dir DIR]'; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
done
[[ "$BOOK" = 1 || "$BOOK" = 2 ]] && [ -n "$LESSONS" ] || { echo 'Provide --book 1|2 and --lessons A-B[,C]' >&2; exit 2; }
[[ "$(uname -s)" = Darwin && "$(uname -m)" = arm64 ]] || { echo 'Video generation runs on the Apple Silicon Mac.' >&2; exit 2; }
export TMPDIR=/Volumes/SSD/Developer/tmp/ TMP=/Volumes/SSD/Developer/tmp/ TEMP=/Volumes/SSD/Developer/tmp/
export PATH=/usr/local/n/versions/node/24.11.1/bin:/opt/homebrew/bin:/usr/local/bin:$PATH
REPO=$(cd "$(dirname "$0")/.." && pwd)
TASK=$(mktemp -d "$TMPDIR/read-alone-course.XXXXXX")
VOICE_TOOLS=/Volumes/SSD/Projects/.tools/read-alone-voice
COMPLETE=0
cleanup() {
  if [ "$COMPLETE" = 1 ]; then
    rm -rf "$TASK"
  else
    echo "Generation needs attention. Temporary workspace: $TASK/project; remove $TASK after resolving the task." >&2
  fi
}
trap cleanup EXIT
mkdir "$TASK/project"
for ITEM in src scripts words voices public package.json package-lock.json index.html vite.config.js; do
  cp -R "$REPO/$ITEM" "$TASK/project/$ITEM"
done
ln -s "$REPO/node_modules" "$TASK/project/node_modules"
cd "$TASK/project"
export PYTHONDONTWRITEBYTECODE=1
"$VOICE_TOOLS/review-venv/bin/python" scripts/batch_lesson_audio.py --book "$BOOK" --lessons "$LESSONS" --work-root "$TASK/batch" </dev/null
ARGS=(--book "$BOOK" --lessons "$LESSONS")
[ -z "$OUTPUT_DIR" ] || ARGS+=(--output-dir "$OUTPUT_DIR")
bash scripts/record_book_video.sh "${ARGS[@]}" </dev/null
COMPLETE=1
