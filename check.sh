#!/usr/bin/env bash
# Re-runs every check of the page. Usage: bash check.sh
# The browser-made clips (Opus, MP4 AAC) are made once by `node tests/record.mjs` and kept; this
# script does not record them again. Set RUFF or PYTHON to use other copies of those tools.
set -u
cd "$(dirname "$0")"
export PATH="$HOME/.cargo/bin:$PATH" PYTHONIOENCODING=utf-8 CARGO_BUILD_JOBS=4
RUFF="${RUFF:-ruff}"
PYTHON="${PYTHON:-python}"
mkdir -p results
fails=0
log=results/step.log
step() {
  local name="$1"
  shift
  if "$@" >"$log" 2>&1; then
    echo "PASS $name"
  else
    echo "FAIL $name"
    tail -8 "$log"
    fails=$((fails + 1))
  fi
}
clips_read() {
  command -v ffmpeg >/dev/null || { echo "ffmpeg not installed"; return 1; }
  for f in clips/*; do
    ffmpeg -v error -nostats -i "$f" -f null - || return 1
  done
}
codec() {
  ffprobe -v error -show_entries stream=codec_name -of csv=p=0 "$1" | tr -d '\r'
}
m4a_true() {
  [ "$(codec clips/tone-alac.m4a)" = alac ] || { echo "tone-alac.m4a is not ALAC to ffprobe"; return 1; }
  [ "$(codec clips/noise-aac.m4a)" = aac ] || { echo "noise-aac.m4a is not AAC to ffprobe"; return 1; }
  cmp <(ffmpeg -v error -i clips/tone-alac.m4a -f s16le -) <(ffmpeg -v error -i clips/tone.wav -f s16le -)
}
vorbis() {
  local bin=tools/vorbis-clip/target/release/vorbis-clip
  [ -f "$bin.exe" ] && bin="$bin.exe"
  "$bin" "$@"
}
nothing_outside() {
  ! grep -nE '(src|href|action)="(https?:)?//' index.html
}

step "wasm: cargo fmt --check" cargo fmt --manifest-path wasm/Cargo.toml --check
step "wasm: clippy -D warnings" cargo clippy --manifest-path wasm/Cargo.toml --release --target wasm32-unknown-unknown -- -D warnings
step "wasm: build" cargo build --manifest-path wasm/Cargo.toml --release --target wasm32-unknown-unknown
step "wasm: exports and tone level (node)" node tests/wasm.test.mjs
step "vorbis tool: cargo fmt --check" cargo fmt --manifest-path tools/vorbis-clip/Cargo.toml --check
step "vorbis tool: clippy -D warnings" cargo clippy --manifest-path tools/vorbis-clip/Cargo.toml --release -- -D warnings
step "vorbis tool: build" cargo build --manifest-path tools/vorbis-clip/Cargo.toml --release
step "clips: make WAV, AIFF, FLAC, MP3, AAC, ALAC and AAC in .m4a" "$PYTHON" tools/clips.py
step "clips: make Ogg Vorbis" vorbis clips/tone.wav clips/tone.ogg
step "clips: every clip read back by ffmpeg (a checker only)" clips_read
step "clips: the .m4a files are ALAC and AAC, and ALAC gives back tone.wav's exact samples" m4a_true
step "python: ruff check" "$RUFF" check tools
step "python: ruff format --check" "$RUFF" format --check tools
step "colours: contrast in both themes" "$PYTHON" tools/contrast.py
step "page: build index.html" "$PYTHON" tools/build.py
step "page: no address outside the file" nothing_outside
step "js: node --check" bash -c 'for f in tests/*.mjs; do node --check "$f" || exit 1; done'
step "engines: probe run in every installed engine" node tests/run.mjs
cat results/summary.txt
rm -f "$log"
echo "failed steps: $fails"
exit $((fails > 0))
