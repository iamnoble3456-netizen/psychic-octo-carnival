"""A tension score that follows the story (the human, 2026-12-20: "build the tension version ... and meet the goal": the soft piano bed
did not command attention). Made by code, like production/music_gen.py: no samples, no model, no download, so no one else owns it and
Content ID has nothing to match.

It reads the finished video's own timeline and the script's loop tags (niche_a2_long.loops):
  - bed: a dark minor drone (sawtooth-like harmonics, brightness breathing with the tension), a new chord every chapter
    (Dm, Bb, Gm, A, Dm), resolving to a warm F major after the big question is answered;
  - pulse: a low heartbeat (lub-dub, 64 bpm) whose level is the tension curve;
  - open loop (a question is planted): a riser across the line that plants it, tension climbs and stays up;
  - close loop (the answer): the music drops out for a breath, then a deep impact lands right before the answer;
  - chapter card: a whoosh, a low hit and a bell ping before the teacher reads the chapter;
  - Marie's duo bits: tension eases, pulse off (they are the comic relief);
  - the end: warm resolve, no pulse, fade.
Everything sits under the voice through bgm.mix_under (it ducks while anyone speaks). Deterministic."""
from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np
from scipy import signal

SR = 48000
BPM = 64.0
CHORDS = [[38, 45, 53, 57], [34, 41, 50, 53], [43, 50, 55, 58], [45, 52, 57, 61], [38, 45, 53, 57]]   # Dm  Bb  Gm  A  Dm (MIDI)
RESOLVE = [41, 48, 53, 57, 60]                                       # F major, the warm ending
BASE, OPEN_PEAK, AFTER = 0.30, 1.0, 0.55                             # tension levels: resting, at a planted question, while one is open


def _hz(m: float) -> float:
    return 440.0 * 2 ** ((m - 69) / 12)


def events_from(scenes: list[dict], timeline: list[dict]) -> list[dict]:
    """Score events on the video clock from the script's scenes (apply_style'd, lines in timeline order) and the timeline."""
    out, i = [], 0
    for s in scenes:
        for l in s.get("lines", []):
            t0, t1 = timeline[i]["start"], timeline[i]["start"] + timeline[i]["duration"]
            if s["type"] == "title":
                out.append({"kind": "chapter", "t": max(0.0, t0 - 0.6), "end": t1})
            if s["type"] == "duo":
                out.append({"kind": "duo", "t": t0, "end": t1})
            tag = l.get("loop", "")
            if tag.startswith("open:"):
                out.append({"kind": "open", "t": t0, "end": t1, "id": tag[5:]})
            elif tag.startswith("close:"):
                out.append({"kind": "close", "t": t0, "end": t1, "id": tag[6:]})
            i += 1
    first_open = next((e for e in out if e["kind"] == "open"), None)
    if first_open:
        big = next((e for e in out if e["kind"] == "close" and e["id"] == first_open["id"]), None)
        if big:
            out.append({"kind": "resolve", "t": big["end"]})
    return sorted(out, key=lambda e: e["t"])


def tension(n: int, events: list[dict]) -> np.ndarray:
    """0..1 per sample: rest at BASE, climbs to OPEN_PEAK across a planted question, eases to AFTER, drops to 0 just before an answer
    (the breath before the reveal), low in duo bits and after the resolve."""
    k = np.full(n, BASE)
    t = np.arange(n) / SR
    for e in events:
        if e["kind"] == "open":
            a, b = int(e["t"] * SR), int(e["end"] * SR)
            k[a:b] = np.maximum(k[a:b], np.linspace(BASE, OPEN_PEAK, max(1, b - a)))
            tail = (t >= e["end"])
            k[tail] = np.maximum(k[tail], AFTER + (OPEN_PEAK - AFTER) * np.exp(-(t[tail] - e["end"]) / 6.0))
    for e in events:
        if e["kind"] == "close":
            a, b = int((e["t"] - 0.95) * SR), int((e["t"] - 0.25) * SR)
            k[max(0, a):max(0, b)] = 0.0
            c = int((e["t"] - 0.25) * SR)
            d = min(n, c + int(8 * SR))
            k[c:d] = np.minimum(k[c:d], np.linspace(0.45, AFTER, max(1, d - c)))
        if e["kind"] == "duo":
            a, b = int(e["t"] * SR), int(e["end"] * SR)
            k[a:b] = np.minimum(k[a:b], 0.15)
        if e["kind"] == "resolve":
            k[int(e["t"] * SR):] = np.minimum(k[int(e["t"] * SR):], 0.2)
    return signal.savgol_filter(k, 2401, 2) if n > 2401 else k   # no clicks at the steps (50 ms smoothing)


def _drone(n: int, chord: list[int], bright: np.ndarray, rng) -> np.ndarray:
    t = np.arange(n) / SR
    out = np.zeros(n)
    for m in chord:
        f = _hz(m)
        for h in range(1, 9):
            if f * h > 6000:
                break
            det = 1 + rng.uniform(-0.002, 0.002)
            out += np.sin(2 * np.pi * f * h * det * t + rng.uniform(0, 6.28)) * (1.0 / h) * bright ** (h - 1)
    return out / len(chord)


def _thump(n_beat: int, amp: float) -> np.ndarray:
    t = np.arange(n_beat) / SR
    f = 45 + 45 * np.exp(-t / 0.04)                                   # pitch drops 90 -> 45 Hz: a body, not a click
    return amp * np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.16) * np.minimum(1, t / 0.004)


def _riser(n: int, rng) -> np.ndarray:
    t = np.linspace(0, 1, n)
    noise = rng.standard_normal(n)
    b, a = signal.butter(2, [0.01, 0.2], "band")
    noise = signal.lfilter(b, a, noise)
    f = 180 + 900 * t ** 2
    tone = np.sin(2 * np.pi * np.cumsum(f) / SR)
    return (0.6 * noise / (np.abs(noise).max() + 1e-9) + 0.4 * tone) * t ** 2.2


def _impact(rng) -> np.ndarray:
    n = int(2.2 * SR)
    t = np.arange(n) / SR
    sub = np.sin(2 * np.pi * np.cumsum(32 + 40 * np.exp(-t / 0.08)) / SR) * np.exp(-t / 0.9)
    b, a = signal.butter(2, 0.03)
    crack = signal.lfilter(b, a, rng.standard_normal(n)) * np.exp(-t / 0.12) * 3.0
    return (sub + 0.5 * crack) * np.minimum(1, t / 0.003)


def _sting(rng) -> np.ndarray:
    n = int(2.4 * SR)
    t = np.arange(n) / SR
    ping = sum(a * np.sin(2 * np.pi * 740 * r * t) for r, a in ((1, 1.0), (2.76, 0.45), (5.4, 0.2))) * np.exp(-t / 0.9)
    hit = np.sin(2 * np.pi * np.cumsum(40 + 50 * np.exp(-t / 0.05)) / SR) * np.exp(-t / 0.5)
    return 0.35 * ping * np.minimum(1, t / 0.002) + 0.8 * hit


def _whoosh(n: int, rng) -> np.ndarray:
    b, a = signal.butter(2, [0.02, 0.25], "band")
    w = signal.lfilter(b, a, rng.standard_normal(n))
    env = np.sin(np.linspace(0, np.pi, n)) ** 2
    return w / (np.abs(w).max() + 1e-9) * env


def render(duration: float, events: list[dict], seed: int = 7) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(duration * SR)
    k = tension(n, events)
    out = np.zeros(n)
    # bed: one chord per chapter, 2 s crossfades, brightness breathes with the tension
    cuts = [0] + [int(e["t"] * SR) for e in events if e["kind"] == "chapter"]
    res = next((int(e["t"] * SR) for e in events if e["kind"] == "resolve"), n)
    cuts = sorted(set(c for c in cuts if c < res)) + [res]
    bright = 0.35 + 0.4 * k
    xf = int(2.0 * SR)
    for j, a in enumerate(cuts):
        b = cuts[j + 1] if j + 1 < len(cuts) else n
        if b <= a:
            continue
        chord = RESOLVE if a == res else CHORDS[j % len(CHORDS)]
        s0, s1 = max(0, a - xf), min(n, b + xf)
        seg = _drone(s1 - s0, chord, bright[s0:s1], rng) * (0.6 if a == res else 1.0)
        env = np.ones(s1 - s0)
        if a > 0:
            env[:min(xf, len(env))] = np.linspace(0, 1, min(xf, len(env)))
        if b < n:
            env[-min(xf, len(env)):] = np.linspace(1, 0, min(xf, len(env)))
        out[s0:s1] += seg * env
    t_ = np.arange(n) / SR
    for j, a in enumerate(cuts[:-1]):                                 # tense strings: tremolo an octave up, they grow with the tension
        b = cuts[j + 1]
        chord = CHORDS[j % len(CHORDS)]
        trem = 0.55 + 0.45 * np.sin(2 * np.pi * 6.2 * t_[a:b])
        for m in chord[1:]:
            out[a:b] += 0.22 * np.sin(2 * np.pi * _hz(m + 12) * t_[a:b] + rng.uniform(0, 6.28)) * trem * k[a:b] ** 2
    out *= 0.12 + 0.88 * k                                            # quiet at rest, full at a planted question, near silent before an answer
    # heartbeat pulse, as loud as the tension (off in duo bits and after the resolve: k is low there)
    beat = 60.0 / BPM
    for i_ in range(int(duration / beat)):
        a = int(i_ * beat * SR)
        lvl = max(0.0, k[min(a, n - 1)] - 0.32) / 0.68
        if lvl <= 0.02:
            continue
        for off, amp in ((0.0, 1.0), (0.28, 0.65)):
            s = a + int(off * SR)
            th = _thump(int(0.6 * SR), 0.9 * amp * lvl)
            e_ = min(n, s + len(th))
            if s < n:
                out[s:e_] += th[:e_ - s]
    for e in events:
        if e["kind"] == "open":
            a, b = int(e["t"] * SR), int(e["end"] * SR)
            r = _riser(max(1, b - a), rng) * 1.1
            out[a:a + len(r)] += r[:max(0, min(len(r), n - a))]
        if e["kind"] == "close":
            a = int((e["t"] - 0.25) * SR)
            im = _impact(rng) * 1.6
            out[a:a + len(im)] += im[:max(0, min(len(im), n - a))]
        if e["kind"] == "chapter":
            w = _whoosh(int(0.5 * SR), rng) * 0.9
            a = int(e["t"] * SR)
            out[max(0, a - len(w)):a] += w[len(w) - (a - max(0, a - len(w))):]
            st = _sting(rng) * 1.5
            out[a:a + len(st)] += st[:max(0, min(len(st), n - a))]
    fi, fo = int(1.5 * SR), int(4.0 * SR)
    out[:fi] *= np.linspace(0, 1, fi)
    out[-fo:] *= np.linspace(1, 0, fo)
    st = np.stack([out, out], axis=1)
    st[:, 1] = np.roll(out, int(0.012 * SR))                          # a touch of width (12 ms Haas)
    return (st / (np.abs(st).max() + 1e-9) * 0.85).astype(np.float32)


def make_bed(duration: float, out: Path, events: list[dict], seed: int = 7) -> Path:
    import soundfile as sf
    out = Path(out)
    raw = out.with_suffix(".dry.wav")
    sf.write(str(raw), render(duration, events, seed), SR, subtype="PCM_16")
    pre = "highpass=f=28,lowpass=f=9000,aecho=0.8:0.5:70|131:0.2|0.12"
    m = subprocess.run(["ffmpeg", "-i", str(raw), "-af", pre + ",ebur128", "-f", "null", "-"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace").stderr
    import re
    lufs = float(re.findall(r"I:\s+(-?[\d.]+) LUFS", m)[-1])
    # a plain gain to -20 LUFS (not loudnorm: its dynamic mode flattened every rise and drop to within 5 dB), a limiter for the hits
    r = subprocess.run(["ffmpeg", "-y", "-i", str(raw), "-af", f"{pre},volume={-20 - lufs:.2f}dB,alimiter=limit=0.7:level=0,"
                        "aresample=48000", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(out)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    raw.unlink(missing_ok=True)
    if r.returncode or not out.exists():
        raise SystemExit("tension score failed:\n" + r.stderr[-600:])
    return out
