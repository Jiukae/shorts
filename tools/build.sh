#!/usr/bin/env bash
# Build one project end to end: ./tools/build.sh projects/01_fubao_china output/01_fubao_china_v2.mp4
set -euo pipefail
P=${1:?project dir}; OUT=${2:?output mp4}
PY=${PYTHON:-python}
[ -f "$P/build/timeline.json" ] || $PY tools/tts.py "$P"
$PY tools/gen_images.py "$P"
$PY tools/gen_video.py "$P"      # keyframes -> 2-3 s motion clips (LTX-Video, image-to-video)
$PY tools/render.py "$P" --plan >/dev/null
$PY tools/audio.py "$P"
$PY tools/render.py "$P"
mkdir -p "$(dirname "$OUT")"
ffmpeg -v error -y -i "$P/build/video.mp4" -i "$P/build/mix.wav" -map 0:v -map 1:a -c:v copy \
  -af "loudnorm=I=-14:TP=-1.5:LRA=11" -c:a aac -b:a 192k -ar 48000 -shortest -movflags +faststart "$OUT"
# contact sheet: one frame every second
ffmpeg -v error -y -i "$OUT" -vf "fps=1,scale=270:-1,tile=9x3" -frames:v 1 "${OUT%.mp4}_contact.jpg"
echo "built $OUT"
