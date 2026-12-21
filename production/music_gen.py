"""Original background music, made by code for each video (the human, 2026-12-20: "with bgm ... make sure it's copyright free and it
won't affect the trend").

Why made here and not downloaded: CC-BY tracks (most of work/audio/bgm, from Jamendo) are legal with credit, but some of their artists
register them with Content ID, and one claim takes the ad money of a video. A bed synthesised from scratch belongs to nobody else, so
there is nothing for Content ID to match. No samples, no model, no download: plain additive synthesis in numpy.

The sound: a soft electric-piano pad (sine partials, slow attack, long decay, light chorus), a round sine bass on the chord root and a
very quiet off-beat shaker, 76 bpm, four warm seventh-chord progressions, transposed per video. A gentle low-pass, a small room echo and
loudness at -20 LUFS (the level bgm._wav gives downloaded tracks), then it sits far under the voice (the long-form MUSIC_GAIN).
Deterministic: the same seed gives the same file."""
from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

import numpy as np

SR = 48000
BPM = 76.0
BEATS_PER_CHORD = 8                       # two bars of 4/4 per chord: calm, never busy under speech
PROGRESSIONS = [                          # semitones above the key root: chord tones (seventh chords, mid register)
    [[5, 9, 12, 16], [7, 11, 14, 17], [4, 7, 11, 14], [9, 12, 16, 19]],      # IVmaj7  V7  iii7  vi7
    [[0, 4, 7, 11], [9, 12, 16, 19], [5, 9, 12, 16], [7, 11, 14, 17]],       # Imaj7  vi7  IVmaj7  V7
    [[9, 12, 16, 19], [5, 9, 12, 16], [0, 4, 7, 11], [7, 11, 14, 17]],       # vi7  IVmaj7  Imaj7  V7
    [[2, 5, 9, 12], [7, 11, 14, 17], [0, 4, 7, 11], [9, 12, 16, 19]],        # ii7  V7  Imaj7  vi7
]
KEYS = [0, 2, 3, 5, 7, 8, 10]             # transposition of the key root above C3 (MIDI 48)


def _hz(midi: float) -> float:
    return 440.0 * 2 ** ((midi - 69) / 12)


def _note(f: float, n: int, amp: float, rng: np.random.Generator) -> np.ndarray:
    """One electric-piano-like note: sine partials 1-4 with falling amplitudes, two slightly detuned voices (chorus), 40 ms attack,
    exponential decay, released softly at the end."""
    t = np.arange(n) / SR
    out = np.zeros(n)
    for det in (-0.0018, 0.0018):
        ph = rng.uniform(0, 2 * np.pi)
        for k, a in ((1, 1.0), (2, 0.32), (3, 0.10), (4, 0.04)):
            out += a * np.sin(2 * np.pi * f * k * (1 + det) * t + ph * k)
    env = np.minimum(1.0, t / 0.04) * np.exp(-t / 3.2) * (0.55 + 0.45 * np.exp(-t / 0.6))
    rel = int(0.25 * SR)
    if n > rel:
        env[-rel:] *= np.linspace(1, 0, rel)
    return amp * out * env / 2.4


def _bass(f: float, n: int) -> np.ndarray:
    t = np.arange(n) / SR
    env = np.minimum(1.0, t / 0.15) * np.exp(-t / 2.2)
    rel = int(0.2 * SR)
    if n > rel:
        env[-rel:] *= np.linspace(1, 0, rel)
    return 0.05 * np.sin(2 * np.pi * f * t) * env                   # a soft root under the chords, never boomy under speech


def render(duration: float, seed: str) -> np.ndarray:
    """Stereo float32 [n, 2] of `duration` seconds (dry, before the room echo and loudness)."""
    h = int(hashlib.sha1(seed.encode()).hexdigest(), 16)
    rng = np.random.default_rng(h % (2 ** 32))
    prog = PROGRESSIONS[h % len(PROGRESSIONS)]
    root = 48 + KEYS[(h // 7) % len(KEYS)]
    beat = 60.0 / BPM
    chord_n = int(BEATS_PER_CHORD * beat * SR)
    n = int((duration + 1.0) * SR)
    left, right = np.zeros(n), np.zeros(n)
    i = 0
    while i * chord_n < n:
        ch = prog[i % len(prog)]
        s0 = i * chord_n
        for strike in (0, 4):                              # the chord, then a softer re-strike on beat 5
            st = s0 + int(strike * beat * SR)
            m = min(chord_n - int(strike * beat * SR), n - st)
            if m <= 0:
                continue
            amp = 0.20 if strike == 0 else 0.12
            for k, iv in enumerate(ch):
                note = _note(_hz(root + 12 + iv), m, amp * (0.85 if k else 1.0), rng)
                pan = 0.5 + 0.18 * (k - 1.5) / 1.5
                left[st:st + m] += note * (1 - pan) * 2 ** 0.5
                right[st:st + m] += note * pan * 2 ** 0.5
        m = min(chord_n, n - s0)
        b = _bass(_hz(root - 12 + ch[0] % 12), m)
        left[s0:s0 + m] += b
        right[s0:s0 + m] += b
        i += 1
    tl = int(0.05 * SR)                                    # off-beat shaker: short filtered noise ticks, very quiet, a little swing
    tick = rng.standard_normal(tl) * np.exp(-np.arange(tl) / (0.008 * SR))
    tick = np.diff(tick, prepend=0.0) * 0.035
    k = 0
    while True:
        st = int((k * beat + beat * 0.56) * SR)
        if st + tl >= n:
            break
        g = 1.0 if k % 2 else 0.7
        left[st:st + tl] += tick * g * 0.9
        right[st:st + tl] += tick * g
        k += 1
    st = np.stack([left, right], axis=1)[: int(duration * SR)]
    fi, fo = int(2.0 * SR), int(3.0 * SR)
    st[:fi] *= np.linspace(0, 1, fi)[:, None]
    st[-fo:] *= np.linspace(1, 0, fo)[:, None]
    return (st / (np.abs(st).max() + 1e-9) * 0.8).astype(np.float32)


def make_bed(duration: float, out: Path, seed: str) -> Path:
    """Write the original bed as 48 kHz stereo PCM wav at about -20 LUFS: low-pass 5.2 kHz, a small room echo, loudness."""
    import soundfile as sf
    out = Path(out)
    raw = out.with_suffix(".dry.wav")
    sf.write(str(raw), render(duration, seed), SR, subtype="PCM_16")
    r = subprocess.run(["ffmpeg", "-y", "-i", str(raw), "-af",
                        "highpass=f=90,lowpass=f=5200,aecho=0.8:0.6:60|113:0.25|0.18,loudnorm=I=-20:TP=-3,aresample=48000", "-ar", "48000", "-ac", "2",
                        "-c:a", "pcm_s16le", str(out)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    raw.unlink(missing_ok=True)
    if r.returncode or not out.exists():
        raise SystemExit("music bed failed:\n" + r.stderr[-600:])
    return out
