"""Tiny test clips for the device probe, from small encoders written here (standard library only).

Each clip is short and uses only a small part of its format, enough to show whether a browser's
decodeAudioData reads that format at all:

  tone.wav   PCM 16-bit, 44.1 kHz, mono, a 440 Hz sine
  tone.aiff  the same samples in AIFF (big-endian PCM)
  tone.flac  the same samples in FLAC: fixed order-2 predictor, Rice-coded residual, MD5 set
  tone.mp3   MPEG-1 Layer III, 48 kHz, mono, 32 kb/s: every granule carries one spectral line
             (line 9, about 396 Hz), so a decoder gives a steady tone-like sound
  noise.aac  AAC-LC in ADTS, 48 kHz, mono: every frame carries one band of perceptual noise
             substitution (band 10, about 0.94 to 1.1 kHz), so a decoder gives band-limited noise

Usage: python tools/clips.py [out_dir]   (default: clips/ beside this folder)
       python tools/clips.py out_dir --mp3-gain 200 --aac-nrg 84   (level experiments)
"""

from __future__ import annotations

import hashlib
import math
import struct
import sys
from pathlib import Path

RATE = 44100
SECONDS = 0.3
FREQ = 440.0
AMP = 0.5


class Bits:
    """MSB-first bit writer shared by the FLAC, MP3 and AAC writers."""

    def __init__(self) -> None:
        self.out = bytearray()
        self.acc = 0
        self.n = 0

    def put(self, value: int, width: int) -> None:
        if width == 0:
            return
        self.acc = (self.acc << width) | (value & ((1 << width) - 1))
        self.n += width
        while self.n >= 8:
            self.n -= 8
            self.out.append((self.acc >> self.n) & 0xFF)
        self.acc &= (1 << self.n) - 1

    def put_bits(self, text: str) -> None:
        for ch in text:
            self.put(ch == "1", 1)

    def align(self) -> None:
        if self.n:
            self.put(0, 8 - self.n)

    def bytes(self) -> bytes:
        assert self.n == 0, "not byte aligned"
        return bytes(self.out)


def pcm16(rate: int = RATE, seconds: float = SECONDS) -> list[int]:
    """A 440 Hz sine at amplitude 0.5 with 10 ms linear fades, as signed 16-bit integers."""
    total = round(rate * seconds)
    fade = round(rate * 0.01)
    out = []
    for i in range(total):
        g = min(1.0, i / fade, (total - 1 - i) / fade)
        out.append(round(32767 * AMP * g * math.sin(2 * math.pi * FREQ * i / rate)))
    return out


def wav(samples: list[int], rate: int = RATE) -> bytes:
    data = struct.pack(f"<{len(samples)}h", *samples)
    fmt = struct.pack("<HHIIHH", 1, 1, rate, rate * 2, 2, 16)
    body = b"WAVE" + b"fmt " + struct.pack("<I", len(fmt)) + fmt
    body += b"data" + struct.pack("<I", len(data)) + data
    return b"RIFF" + struct.pack("<I", len(body)) + body


def extended80(value: int) -> bytes:
    """An integer as an IEEE 754 80-bit extended float (AIFF's sample rate field)."""
    e = value.bit_length() - 1
    return struct.pack(">HQ", 16383 + e, value << (63 - e))


def aiff(samples: list[int], rate: int = RATE) -> bytes:
    comm = struct.pack(">hIh", 1, len(samples), 16) + extended80(rate)
    ssnd = struct.pack(">II", 0, 0) + struct.pack(f">{len(samples)}h", *samples)
    body = b"AIFF" + b"COMM" + struct.pack(">I", len(comm)) + comm
    body += b"SSND" + struct.pack(">I", len(ssnd)) + ssnd
    return b"FORM" + struct.pack(">I", len(body)) + body


def crc(data: bytes, poly: int, width: int) -> int:
    """Non-reflected CRC with zero start value (FLAC's CRC-8 0x07 and CRC-16 0x8005)."""
    top, mask, reg = 1 << (width - 1), (1 << width) - 1, 0
    for byte in data:
        reg ^= byte << (width - 8)
        for _ in range(8):
            reg = ((reg << 1) ^ poly) if reg & top else (reg << 1)
            reg &= mask
    return reg


def flac(samples: list[int], rate: int = RATE, block: int = 4096) -> bytes:
    assert rate == 44100, "the frame header below codes 44.1 kHz"
    md5 = hashlib.md5(struct.pack(f"<{len(samples)}h", *samples)).digest()
    info = Bits()
    for value, width in (
        (block, 16),
        (block, 16),
        (0, 24),
        (0, 24),
        (rate, 20),
        (0, 3),
        (15, 5),
    ):
        info.put(value, width)
    info.put(len(samples), 36)
    head = b"fLaC" + bytes([0x80, 0, 0, 34]) + info.bytes() + md5
    frames = bytearray()
    for number, start in enumerate(range(0, len(samples), block)):
        x = samples[start : start + block]
        assert number < 128, "frame number coded in one byte"
        hdr = bytes([0xFF, 0xF8, 0x79, 0x08, number]) + struct.pack(">H", len(x) - 1)
        hdr += bytes([crc(hdr, 0x07, 8)])
        res = [x[i] - 2 * x[i - 1] + x[i - 2] for i in range(2, len(x))]
        zig = [(r << 1) ^ (r >> 63) for r in res]
        k = min(range(15), key=lambda k: sum((u >> k) + 1 + k for u in zig))
        sub = Bits()
        sub.put(0b0001010 << 1, 8)  # zero bit, FIXED order 2, no wasted bits
        sub.put(x[0], 16)
        sub.put(x[1], 16)
        sub.put(0, 2)  # Rice coding with 4-bit parameters
        sub.put(0, 4)  # partition order 0
        sub.put(k, 4)
        for u in zig:
            sub.put(1, (u >> k) + 1)  # unary quotient: zeros then a one
            sub.put(u, k)
        sub.align()
        frame = hdr + sub.bytes()
        frames += frame + struct.pack(">H", crc(frame, 0x8005, 16))
    return head + bytes(frames)


def mp3(frames: int = 25, gain: int = 200, line: int = 9) -> bytes:
    """MPEG-1 Layer III, 48 kHz, 32 kb/s, mono; frame length 144 * 32000 / 48000 = 96 bytes."""
    header = bytes([0xFF, 0xFB, 0x14, 0xC0])
    pairs = line // 2 + 1
    # Huffman table 1: (0,0) -> 1, (0,1) -> 001, (1,0) -> 01; one sign bit per non-zero value.
    last = ("001" if line % 2 else "01") + "0"
    granule = "1" * (pairs - 1) + last
    out = bytearray()
    for _ in range(frames):
        side = Bits()
        side.put(0, 9)  # main_data_begin: no bit reservoir
        side.put(0, 5)  # private bits
        side.put(0, 4)  # scfsi
        for _ in range(2):
            for value, width in (
                (len(granule), 12),  # part2_3_length (no scalefactor bits)
                (pairs, 9),  # big_values
                (gain, 8),  # global_gain
                (0, 4),  # scalefac_compress: slen1 = slen2 = 0
                (0, 1),  # window_switching_flag: long blocks
                (1, 5),
                (1, 5),
                (1, 5),  # table_select for the three regions
                (7, 4),  # region0_count
                (7, 3),  # region1_count
                (0, 1),
                (0, 1),
                (0, 1),  # preflag, scalefac_scale, count1table_select
            ):
                side.put(value, width)
        main = Bits()
        main.put_bits(granule * 2)
        main.align()
        frame = header + side.bytes() + main.bytes()
        out += frame + bytes(96 - len(frame))
    return bytes(out)


def aac(frames: int = 30, nrg: int = 84, band: int = 10) -> bytes:
    """AAC-LC in ADTS (MPEG-4), 48 kHz, mono; one noise-substitution band per frame."""
    raw = Bits()
    raw.put(0, 3)  # single_channel_element
    raw.put(0, 4)  # element_instance_tag
    gg = 100
    raw.put(gg, 8)  # global_gain
    raw.put(0, 1)  # ics_reserved_bit
    raw.put(0, 2)  # ONLY_LONG_SEQUENCE
    raw.put(0, 1)  # window_shape
    raw.put(band + 1, 6)  # max_sfb
    raw.put(0, 1)  # predictor_data_present
    raw.put(0, 4)  # section 1: ZERO_HCB ...
    assert band < 31
    raw.put(band, 5)  # ... over bands 0 to band - 1
    raw.put(13, 4)  # section 2: NOISE_HCB ...
    raw.put(1, 5)  # ... over one band
    raw.put(nrg - (gg - 90) + 256, 9)  # first noise energy: 9-bit offset
    raw.put(0, 3)  # no pulse, TNS or gain control data
    raw.put(7, 3)  # ID_END
    raw.align()
    payload = raw.bytes()
    length = 7 + len(payload)
    hdr = Bits()
    for value, width in (
        (0xFFF, 12),
        (0, 1),  # MPEG-4
        (0, 2),
        (1, 1),  # no CRC
        (1, 2),  # AAC LC
        (3, 4),  # 48 kHz
        (0, 1),
        (1, 3),  # mono
        (0, 4),
        (length, 13),
        (0x7FF, 11),
        (0, 2),
    ):
        hdr.put(value, width)
    return (hdr.bytes() + payload) * frames


def main(argv: list[str]) -> None:
    args = list(argv)
    opts = {}
    for name in ("--mp3-gain", "--aac-nrg"):
        if name in args:
            i = args.index(name)
            opts[name] = int(args[i + 1])
            del args[i : i + 2]
    out = Path(args[0]) if args else Path(__file__).resolve().parent.parent / "clips"
    out.mkdir(parents=True, exist_ok=True)
    s = pcm16()
    files = {
        "tone.wav": wav(s),
        "tone.aiff": aiff(s),
        "tone.flac": flac(s),
        "tone.mp3": mp3(gain=opts.get("--mp3-gain", 200)),
        "noise.aac": aac(nrg=opts.get("--aac-nrg", 84)),
    }
    for name, data in files.items():
        (out / name).write_bytes(data)
        print(f"{name}: {len(data)} bytes")


if __name__ == "__main__":
    main(sys.argv[1:])
