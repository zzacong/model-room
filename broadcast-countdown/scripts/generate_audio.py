"""Procedurally synthesise the broadcast countdown audio with the standard library.

Run:  python3 scripts/generate_audio.py

Writes 48 kHz / 16-bit / mono PCM WAV files into assets/audio/:
  beep_880hz_100ms.wav   880 Hz sine, 0.100 s, one per countdown number
  tone_1320hz_500ms.wav  1320 Hz sine, 0.500 s, on the LAUNCH title
  soundtrack.wav         12.0 s mix of the 11 events at their VSE cue times
and a measured assets/audio_report.json. Everything is deterministic.
"""
import array
import json
import math
import os
import wave

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AUDIO_DIR = os.path.join(ROOT, "assets", "audio")
REPORT_PATH = os.path.join(ROOT, "assets", "audio_report.json")

SAMPLE_RATE = 48000
SAMPLE_WIDTH = 2
AMPLITUDE = 0.72
FPS = 30
TOTAL_FRAMES = 360
BEEP_FREQ = 880.0
BEEP_FRAMES = 3  # 0.1 s
TONE_FREQ = 1320.0
TONE_FRAMES = 15  # 0.5 s
ACTION_STARTS = [1 + 30 * i for i in range(10)]
TONE_START = 301


def synth(freq_hz, duration_s, attack_s, release_s, amplitude=AMPLITUDE, phase0=0.0):
    """Sine tone with raised-cosine edges so the cut-off never clicks."""
    count = int(round(duration_s * SAMPLE_RATE))
    attack = int(round(attack_s * SAMPLE_RATE))
    release = int(round(release_s * SAMPLE_RATE))
    samples = []
    for n in range(count):
        envelope = 1.0
        if n < attack:
            envelope = 0.5 - 0.5 * math.cos(math.pi * n / attack)
        elif n >= count - release:
            envelope = 0.5 - 0.5 * math.cos(math.pi * (count - 1 - n) / release)
        value = amplitude * envelope * math.sin(2.0 * math.pi * freq_hz * n / SAMPLE_RATE + phase0)
        samples.append(max(-32768, min(32767, int(round(value * 32767.0)))))
    return samples


def write_wav(path, samples):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(SAMPLE_WIDTH)
        handle.setframerate(SAMPLE_RATE)
        handle.writeframes(array.array("h", samples).tobytes())


def dominant_frequency(samples):
    """Frequency from interpolated rising zero crossings — exact for a pure sine."""
    lo, hi = int(len(samples) * 0.2), int(len(samples) * 0.8)
    crossings = []
    for n in range(lo, hi - 1):
        a, b = samples[n], samples[n + 1]
        if a < 0 <= b:
            crossings.append(n + (-a) / (b - a))
    if len(crossings) < 2:
        return 0.0
    period = (crossings[-1] - crossings[0]) / (len(crossings) - 1)
    return round(SAMPLE_RATE / period, 2)


def measure(path, target_freq):
    with wave.open(path, "rb") as handle:
        channels = handle.getnchannels()
        width = handle.getsampwidth()
        rate = handle.getframerate()
        frames = handle.getnframes()
        raw = handle.readframes(frames)
    samples = array.array("h")
    samples.frombytes(raw)
    rms = math.sqrt(sum(s * s for s in samples) / len(samples)) / 32768.0
    peak = max(abs(s) for s in samples) / 32768.0
    return {
        "file": os.path.relpath(path, ROOT),
        "sample_rate_hz": rate,
        "channels": channels,
        "bits": width * 8,
        "sample_count": frames,
        "duration_s": round(frames / rate, 6),
        "peak_frequency_hz": dominant_frequency(samples) if target_freq else None,
        "target_frequency_hz": target_freq or None,
        "rms": round(rms, 5),
        "peak": round(peak, 5),
        "first_sample": samples[0],
        "last_sample": samples[-1],
    }


def main():
    os.makedirs(AUDIO_DIR, exist_ok=True)
    beep_path = os.path.join(AUDIO_DIR, "beep_880hz_100ms.wav")
    tone_path = os.path.join(AUDIO_DIR, "tone_1320hz_500ms.wav")
    mix_path = os.path.join(AUDIO_DIR, "soundtrack.wav")

    beep = synth(BEEP_FREQ, 0.100, 0.004, 0.014)
    tone = synth(TONE_FREQ, 0.500, 0.006, 0.060)
    write_wav(beep_path, beep)
    write_wav(tone_path, tone)

    total = TOTAL_FRAMES * SAMPLE_RATE // FPS
    mix = [0] * total
    events = []
    for index, frame_start in enumerate(ACTION_STARTS):
        offset = (frame_start - 1) * SAMPLE_RATE // FPS
        for n, value in enumerate(beep):
            mix[offset + n] += value
        events.append({
            "name": f"BEEP_{10 - index:02d}",
            "kind": "beep",
            "frame_start": frame_start,
            "duration_frames": BEEP_FRAMES,
            "sample_offset": offset,
            "frequency_hz": BEEP_FREQ,
            "duration_s": 0.100,
            "file": os.path.relpath(beep_path, ROOT),
        })
    offset = (TONE_START - 1) * SAMPLE_RATE // FPS
    for n, value in enumerate(tone):
        mix[offset + n] += value
    events.append({
        "name": "TONE_LAUNCH",
        "kind": "tone",
        "frame_start": TONE_START,
        "duration_frames": TONE_FRAMES,
        "sample_offset": offset,
        "frequency_hz": TONE_FREQ,
        "duration_s": 0.500,
        "file": os.path.relpath(tone_path, ROOT),
    })
    write_wav(mix_path, mix)

    report = {
        "sample_rate_hz": SAMPLE_RATE,
        "events": events,
        "files": [
            measure(beep_path, BEEP_FREQ),
            measure(tone_path, TONE_FREQ),
            {**measure(mix_path, None)},
        ],
        "mix": {
            "sample_count": total,
            "duration_s": total / SAMPLE_RATE,
            "events": len(events),
            "beeps": 10,
            "tones": 1,
        },
    }
    with open(REPORT_PATH, "w") as handle:
        json.dump(report, handle, indent=2)
        handle.write("\n")

    for item in report["files"]:
        print(f"{item['file']}: {item['sample_count']} samples, {item['duration_s']} s, "
              f"{item['sample_rate_hz']} Hz, peak {item['peak_frequency_hz']} Hz, peak amp {item['peak']}")
    print(f"WROTE {REPORT_PATH}")
    return report


if __name__ == "__main__":
    main()
