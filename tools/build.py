"""Builds index.html: the probe page with its test clips and its WebAssembly module inside it.

The result is one self-contained file that loads nothing from anywhere else.
Usage: python tools/build.py
"""

from __future__ import annotations

import base64
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
WASM = HERE / "wasm/target/wasm32-unknown-unknown/release/probe_tone.wasm"

# id, file in clips/, short name, label on the page, MIME type, what made it
CLIPS = [
    (
        "wav",
        "tone.wav",
        "WAV",
        "WAV (PCM 16-bit, 44.1 kHz)",
        "audio/wav",
        "tools/clips.py",
    ),
    (
        "aiff",
        "tone.aiff",
        "AIFF",
        "AIFF (PCM 16-bit, 44.1 kHz)",
        "audio/aiff",
        "tools/clips.py",
    ),
    (
        "flac",
        "tone.flac",
        "FLAC",
        "FLAC (16-bit, 44.1 kHz)",
        "audio/flac",
        "tools/clips.py",
    ),
    (
        "mp3",
        "tone.mp3",
        "MP3",
        "MP3 (MPEG-1 Layer III, 48 kHz)",
        "audio/mpeg",
        "tools/clips.py",
    ),
    (
        "aac",
        "noise.aac",
        "AAC (ADTS)",
        "AAC-LC in an ADTS stream (.aac, 48 kHz)",
        "audio/aac",
        "tools/clips.py",
    ),
    (
        "vorbis",
        "tone.ogg",
        "Ogg Vorbis",
        "Ogg Vorbis (44.1 kHz)",
        'audio/ogg; codecs="vorbis"',
        "tools/vorbis-clip (vorbis_rs, BSD-3-Clause)",
    ),
    (
        "opus-ogg",
        "opus-firefox.ogg",
        "Ogg Opus",
        "Ogg Opus (recorded by Firefox)",
        'audio/ogg; codecs="opus"',
        "Firefox's MediaRecorder (tests/record.mjs)",
    ),
    (
        "opus-webm",
        "opus-chromium.webm",
        "WebM Opus",
        "WebM Opus (recorded by Chromium)",
        'audio/webm; codecs="opus"',
        "Chromium's MediaRecorder (tests/record.mjs)",
    ),
    (
        "mp4-aac",
        "aac-chrome.mp4",
        "MP4 AAC (recorded)",
        "AAC in MP4 (recorded by Chrome: a fragmented file, not a shop .m4a)",
        'audio/mp4; codecs="mp4a.40.2"',
        "Chrome's MediaRecorder (tests/record.mjs)",
    ),
    (
        "m4a-aac",
        "noise-aac.m4a",
        "AAC (.m4a)",
        "AAC-LC in a plain .m4a, laid out as music shops sell it (not fragmented, 48 kHz)",
        'audio/mp4; codecs="mp4a.40.2"',
        "tools/clips.py",
    ),
    (
        "alac",
        "tone-alac.m4a",
        "ALAC (.m4a)",
        "Apple Lossless (ALAC) in .m4a (16-bit, 44.1 kHz, uncompressed frames)",
        'audio/mp4; codecs="alac"',
        "tools/clips.py",
    ),
    (
        "video-mp4",
        "video-chrome.mp4",
        "MP4 video",
        "The sound of a video: MP4 with H.264 picture and AAC sound (recorded by Chrome)",
        'video/mp4; codecs="avc1.42E01E, mp4a.40.2"',
        "Chrome's MediaRecorder (tests/record.mjs)",
    ),
    (
        "video-webm",
        "video-chromium.webm",
        "WebM video",
        "The sound of a video: WebM with VP8 picture and Opus sound (recorded by Chromium)",
        'video/webm; codecs="vp8, opus"',
        "Chromium's MediaRecorder (tests/record.mjs)",
    ),
]
ALWAYS_UNTESTED = [
    "ALAC with compressed frames (the clip here uses ALAC's uncompressed form)",
    "a phone camera's own video (often an HEVC picture): use Try your own files",
    "WAV, AIFF or FLAC at 24 bits or above 48 kHz",
]


def main() -> None:
    src = (HERE / "src/probe.html").read_text(encoding="utf-8")
    clips, missing = [], []
    for cid, name, short, label, mime, source in CLIPS:
        path = HERE / "clips" / name
        if not path.exists():
            missing.append(f"{short} (no clip: {source} has not made one here)")
            continue
        data = path.read_bytes()
        clips.append(
            {
                "id": cid,
                "short": short,
                "label": label,
                "mime": mime,
                "source": source,
                "b64": base64.b64encode(data).decode("ascii"),
            }
        )
        print(f"  {name}: {len(data)} bytes ({source})")
    wasm = base64.b64encode(WASM.read_bytes()).decode("ascii")
    out = src
    for marker, value in (
        ("/*CLIPS*/[]/*END*/", json.dumps(clips)),
        ("/*NOTTESTED*/[]/*END*/", json.dumps(missing + ALWAYS_UNTESTED)),
        ('"/*WASM*/"', json.dumps(wasm)),
    ):
        assert out.count(marker) == 1, (
            f"marker {marker} must appear once in src/probe.html"
        )
        out = out.replace(marker, value)
    (HERE / "index.html").write_text(out, encoding="utf-8", newline="\n")
    print(
        f"index.html: {len(out.encode('utf-8'))} bytes, {len(clips)} clips, wasm {len(WASM.read_bytes())} bytes"
    )
    for m in missing:
        print(f"  not embedded: {m}")


if __name__ == "__main__":
    main()
