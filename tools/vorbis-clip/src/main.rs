//! Encodes a mono 16-bit PCM WAV (the probe's clips/tone.wav, written by tools/clips.py) as Ogg
//! Vorbis with vorbis_rs (BSD-3-Clause; aoTuV and libogg underneath, both BSD-3-Clause).
//!
//! Usage: vorbis-clip <in.wav> <out.ogg>

use std::num::{NonZeroU8, NonZeroU32};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<String> = std::env::args().collect();
    let [_, input, output] = args.as_slice() else {
        return Err("usage: vorbis-clip <in.wav> <out.ogg>".into());
    };
    let wav = std::fs::read(input)?;
    let (rate, samples) = read_wav_mono16(&wav).ok_or("expected a mono 16-bit PCM WAV")?;
    let mut ogg = Vec::new();
    let mut encoder = vorbis_rs::VorbisEncoderBuilder::new_with_serial(
        NonZeroU32::new(rate).ok_or("zero rate")?,
        NonZeroU8::new(1).unwrap(),
        &mut ogg,
        0x50_52_42_45,
    )
    .build()?;
    for block in samples.chunks(1024) {
        encoder.encode_audio_block([block])?;
    }
    encoder.finish()?;
    std::fs::write(output, &ogg)?;
    println!("{output}: {} bytes", ogg.len());
    Ok(())
}

/// Returns the sample rate and the samples as f32 in [-1, 1) of a mono 16-bit PCM WAV.
fn read_wav_mono16(b: &[u8]) -> Option<(u32, Vec<f32>)> {
    let u16le = |i: usize| Some(u16::from_le_bytes(b.get(i..i + 2)?.try_into().ok()?));
    let u32le = |i: usize| Some(u32::from_le_bytes(b.get(i..i + 4)?.try_into().ok()?));
    if b.get(0..4)? != b"RIFF" || b.get(8..12)? != b"WAVE" {
        return None;
    }
    let (mut at, mut rate) = (12, None);
    while at + 8 <= b.len() {
        let id = &b[at..at + 4];
        let len = u32le(at + 4)? as usize;
        let body = at + 8;
        if id == b"fmt " {
            if u16le(body)? != 1 || u16le(body + 2)? != 1 || u16le(body + 14)? != 16 {
                return None;
            }
            rate = Some(u32le(body + 4)?);
        } else if id == b"data" {
            let data = b.get(body..body + len)?;
            let samples = data
                .as_chunks::<2>()
                .0
                .iter()
                .map(|c| i16::from_le_bytes(*c) as f32 / 32768.0)
                .collect();
            return Some((rate?, samples));
        }
        at = body + len + (len & 1);
    }
    None
}
