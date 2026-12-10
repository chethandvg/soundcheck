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
  tone-alac.m4a  tone.wav's samples as Apple Lossless (ALAC) in .m4a, every frame in ALAC's
             uncompressed form, so a decoder must give back exactly tone.wav's samples
  noise-aac.m4a  noise.aac's frames in a plain .m4a (not fragmented, the movie box before the
             data), the layout of the files music shops sell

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


def aac_raw(nrg: int = 84, band: int = 10) -> bytes:
    """One AAC-LC raw_data_block (48 kHz, mono) that carries one noise-substitution band."""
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
    return raw.bytes()


def aac(frames: int = 30, nrg: int = 84, band: int = 10) -> bytes:
    """AAC-LC in ADTS (MPEG-4), 48 kHz, mono; one noise-substitution band per frame."""
    payload = aac_raw(nrg, band)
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


def box(kind: bytes, *parts: bytes, flags: int | None = None) -> bytes:
    """An MP4 box: 32-bit size and four-letter type; with `flags`, a full box (version 0)."""
    head = b"" if flags is None else struct.pack(">I", flags)
    body = head + b"".join(parts)
    return struct.pack(">I", 8 + len(body)) + kind + body


UNITY = struct.pack(">9I", 0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000)


def audio_entry(kind: bytes, channels: int, rate: int, codec: bytes) -> bytes:
    """An MP4 sound sample entry (16-bit, version 0) followed by its codec's own box."""
    assert rate < 65536, "the rate field is 16.16 fixed point"
    fields = struct.pack(">HHHHI", channels, 16, 0, 0, rate << 16)
    return box(kind, bytes(6), struct.pack(">H", 1), bytes(8), fields, codec)


def m4a(entry: bytes, frames: list[bytes], durations: list[int], rate: int) -> bytes:
    """A plain .m4a with one sound track: ftyp, moov, then mdat, as music shops sell them.

    Not fragmented: the movie box with every table comes before the media data, and all
    frames sit in one chunk. `durations` gives each frame's length in samples at `rate`.
    """
    total = sum(durations)
    runs: list[list[int]] = []  # stts: runs of equal frame lengths
    for d in durations:
        if runs and runs[-1][1] == d:
            runs[-1][0] += 1
        else:
            runs.append([1, d])
    ftyp = box(b"ftyp", b"M4A ", struct.pack(">I", 0), b"M4A mp42isom")
    ms = total * 1000 // rate

    def moov(offset: int) -> bytes:
        mvhd = box(
            b"mvhd",
            struct.pack(">IIIIIH", 0, 0, 1000, ms, 0x10000, 0x100),
            bytes(10),
            UNITY,
            bytes(24),
            struct.pack(">I", 2),
            flags=0,
        )
        tkhd = box(
            b"tkhd",
            struct.pack(">IIIII", 0, 0, 1, 0, ms),
            bytes(8),
            struct.pack(">HHHH", 0, 0, 0x100, 0),
            UNITY,
            bytes(8),
            flags=3,
        )
        und = (21 << 10) | (14 << 5) | 4  # language "und", three 5-bit letters
        mdhd = box(b"mdhd", struct.pack(">IIIIHH", 0, 0, rate, total, und, 0), flags=0)
        hdlr = box(
            b"hdlr", bytes(4), b"soun", bytes(12), b"SoundHandler", bytes(1), flags=0
        )
        url = box(b"url ", flags=1)  # the data is in this file
        dinf = box(b"dinf", box(b"dref", struct.pack(">I", 1), url, flags=0))
        stbl = box(
            b"stbl",
            box(b"stsd", struct.pack(">I", 1), entry, flags=0),
            box(
                b"stts",
                struct.pack(">I", len(runs)),
                *(struct.pack(">II", *r) for r in runs),
                flags=0,
            ),
            box(b"stsc", struct.pack(">IIII", 1, 1, len(frames), 1), flags=0),
            box(
                b"stsz",
                struct.pack(">II", 0, len(frames)),
                *(struct.pack(">I", len(f)) for f in frames),
                flags=0,
            ),
            box(b"stco", struct.pack(">II", 1, offset), flags=0),
        )
        minf = box(b"minf", box(b"smhd", bytes(4), flags=0), dinf, stbl)
        return box(b"moov", mvhd, box(b"trak", tkhd, box(b"mdia", mdhd, hdlr, minf)))

    offset = (
        len(ftyp) + len(moov(0)) + 8
    )  # the frames start after mdat's own 8-byte header
    return ftyp + moov(offset) + box(b"mdat", *frames)


ALAC_FRAME = 4096


def alac_frame(x: list[int]) -> bytes:
    """One ALAC frame of mono 16-bit samples in the format's uncompressed (escape) form."""
    b = Bits()
    b.put(0, 3)  # ID_SCE: one single-channel element
    b.put(0, 4)  # element instance tag
    b.put(0, 12)  # unused header bits
    partial = len(x) != ALAC_FRAME
    b.put(partial, 1)  # a shorter last frame states its sample count
    b.put(0, 2)  # no bytes shifted off
    b.put(1, 1)  # escape: the samples follow uncompressed
    if partial:
        b.put(len(x), 32)
    for v in x:
        b.put(v, 16)  # put keeps the low 16 bits: two's complement
    b.put(7, 3)  # ID_END
    b.align()
    return b.bytes()


def alac_m4a(samples: list[int], rate: int = RATE) -> bytes:
    """Apple Lossless (ALAC) in .m4a: 16-bit mono, 4096-sample frames, uncompressed form."""
    chunks = [samples[i : i + ALAC_FRAME] for i in range(0, len(samples), ALAC_FRAME)]
    frames = [alac_frame(c) for c in chunks]
    bitrate = sum(len(f) for f in frames) * 8 * rate // len(samples)
    # ALACSpecificConfig: frame length, version, bit depth, pb, mb, kb (Apple's defaults),
    # channels, maxRun, largest frame in bytes, average bit rate, sample rate.
    config = struct.pack(
        ">IBBBBBBHIII",
        ALAC_FRAME,
        0,
        16,
        40,
        10,
        14,
        1,
        255,
        max(map(len, frames)),
        bitrate,
        rate,
    )
    entry = audio_entry(b"alac", 1, rate, box(b"alac", config, flags=0))
    return m4a(entry, frames, [len(c) for c in chunks], rate)


def aac_m4a(frames: int = 30, nrg: int = 84, band: int = 10) -> bytes:
    """noise.aac's AAC-LC frames (48 kHz, mono, 1024 samples each) in a plain .m4a."""
    raw = aac_raw(nrg, band)
    bitrate = len(raw) * 8 * 48000 // 1024

    def descr(tag: int, *parts: bytes) -> bytes:
        body = b"".join(parts)
        assert len(body) < 128, "a one-byte descriptor length"
        return bytes([tag, len(body)]) + body

    asc = bytes([0x11, 0x88])  # AudioSpecificConfig: AAC LC, 48 kHz, one channel
    config = descr(
        4,  # DecoderConfigDescriptor: MPEG-4 audio, an audio stream, buffer and bit rates
        bytes([0x40, 0x15]),
        struct.pack(">I", len(raw))[1:],
        struct.pack(">II", bitrate, bitrate),
        descr(5, asc),
    )
    es = descr(3, struct.pack(">HB", 1, 0), config, descr(6, bytes([2])))
    entry = audio_entry(b"mp4a", 1, 48000, box(b"esds", es, flags=0))
    return m4a(entry, [raw] * frames, [1024] * frames, 48000)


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
        "tone-alac.m4a": alac_m4a(s),
        "noise-aac.m4a": aac_m4a(nrg=opts.get("--aac-nrg", 84)),
    }
    for name, data in files.items():
        (out / name).write_bytes(data)
        print(f"{name}: {len(data)} bytes")


if __name__ == "__main__":
    main(sys.argv[1:])
