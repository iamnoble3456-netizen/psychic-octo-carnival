"""One continuous music bed under a whole episode/short, ducked under speech. Never restarts per clip."""
import json
import subprocess
from pathlib import Path

from config import settings as S

BED_DIR = S.WORK / "audio" / "bgm"
INDEX = S.WORK / "audio" / "index.json"


def _dur(p: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def tracks() -> list[tuple[Path, float]]:
    """Valid tracks, best-scored first (audio/score.py). Unscored tracks are kept last; weak ones (<0.4) are dropped."""
    from audio import score
    sc = score.scores()
    out = []
    for p in sorted(BED_DIR.glob("*.mp3")):
        d = _dur(p)
        if d >= 20:  # skip truncated/corrupt downloads
            s_ = sc.get(p.name, {}).get("score")
            if s_ is not None and s_ < 0.4:
                continue
            out.append((p, d, s_ if s_ is not None else 0.0))
    out.sort(key=lambda t: -t[2])
    return [(p, d) for p, d, _ in out]


def attributions(used: list[Path]) -> list[str]:
    if not INDEX.exists():
        return []
    idx = json.loads(INDEX.read_text(encoding="utf-8"))
    paths = {str(p.resolve()) for p in used}
    return [a["attribution"] for a in idx if str(Path(a["path"]).resolve()) in paths]


def _wav(p: Path) -> Path:
    """Convert a track to loudness-matched 48k stereo PCM (cached). PCM joins are gap-free, unlike mp3 concat."""
    out = S.WORK / "audio" / "bed_wav" / (p.stem + ".wav")
    if out.exists() and out.stat().st_mtime >= p.stat().st_mtime:
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(["ffmpeg", "-y", "-i", str(p), "-af", "aresample=48000,silenceremove=start_periods=1:start_threshold=-55dB,areverse,silenceremove=start_periods=1:start_threshold=-55dB,areverse,loudnorm=I=-20:TP=-2", "-ar", "48000", "-ac", "2",
                        "-c:a", "pcm_s16le", str(out)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode or not out.exists():
        raise SystemExit("bgm convert failed:\n" + r.stderr[-400:])
    return out


def order_tracks(ts: list, history: list[str]) -> list:
    """Never-used tracks first (best score first, as `tracks()` sorted them), then least recently used.
    `history` = track file names used so far, oldest to newest. Stable, so equal ones keep their score order."""
    last = {n: k for k, n in enumerate(history)}
    return sorted(ts, key=lambda pd: last.get(pd[0].name, -1))


def history() -> list[str]:
    from db import store
    return [r["track"] for r in store.conn().execute("SELECT track FROM bgm_history ORDER BY id")]


def record(used: list[Path], folder: str):
    import time
    from db import store
    c = store.conn()
    for p in used:
        c.execute("INSERT INTO bgm_history(track,folder,ts) VALUES(?,?,?)", (p.name, str(folder), time.time()))
    c.commit()


def tracks_matching(names: list[str] | None) -> list | None:
    """Tracks whose file name contains any of `names` (a brief's music request, e.g. ['rain']); None = no request."""
    if not names:
        return None
    ts = [(p, d) for p, d in tracks() if any(n.lower() in p.name.lower() for n in names)]
    if not ts:
        raise SystemExit(f"no music track matches {names}: fetch some first (cli.py audio '<query>' --kind bgm)")
    return ts


def make_bed(duration: float, out: Path, tracks_override: list | None = None) -> list[Path]:
    """Concatenate tracks (repeating) to cover `duration`, with fade in/out. Returns tracks used.
    Track order rotates (least recently used first) so consecutive videos do not open on the same song;
    `tracks_override` = [(Path, dur)] lets a brief pick the music.
    With S.NO_MUSIC (the human, 2026-12-19: no background music in any video) the bed is silence and no track is used or credited."""
    if getattr(S, "NO_MUSIC", False):
        r = subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", f"{max(duration, 0.1):.3f}",
                            "-c:a", "pcm_s16le", str(out)], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode or not out.exists():
            raise SystemExit("silent bed failed:\n" + r.stderr[-600:])
        return []
    ts = order_tracks(tracks_override or tracks(), history())
    if not ts:
        raise SystemExit("no valid BGM tracks in work/audio/bgm (run: cli.py audio ... --kind bgm)")
    seq, total, i = [], 0.0, 0
    while total < duration + 2:
        p, d = ts[i % len(ts)]
        seq.append(p); total += d; i += 1
    ins = []
    for p in seq:
        ins += ["-i", str(_wav(p).resolve())]
    xf = 3  # seconds of crossfade between tracks (no dip at joins)
    if len(seq) == 1:
        chain, last = "", "[0:a]"
    else:
        chain, last = "", "[0:a]"
        for i in range(1, len(seq)):
            chain += f"{last}[{i}:a]acrossfade=d={xf}:c1=tri:c2=tri[x{i}];"
            last = f"[x{i}]"
    fade_out_at = max(duration - 3, 0)
    fc = f"{chain}{last}atrim=0:{duration},afade=t=in:d=1.5,afade=t=out:st={fade_out_at}:d=3[bed]"
    r = subprocess.run(["ffmpeg", "-y", *ins, "-filter_complex", fc, "-map", "[bed]", "-ar", "48000", "-ac", "2",
                        "-c:a", "pcm_s16le", str(out)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode or not out.exists():
        raise SystemExit("bed failed:\n" + r.stderr[-600:])
    return list({p: None for p in seq})


def _run(args, what):
    r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        raise SystemExit(f"{what} failed:\n" + r.stderr[-600:])
    return r.stderr


def mix_under(video: Path, bed: Path, out: Path, gain: float | None = None):
    """Mix music bed under the video's audio (bed ducks while anyone speaks), then two-pass LINEAR loudnorm
    so the gain is fixed for the whole file (single-pass loudnorm drifts and buries the voice)."""
    gain = S.BGM_GAIN if gain is None else gain
    tmp = out.with_suffix(".mix.wav")
    fc = (f"[0:a]asplit=2[k][a];[1:a]volume={gain}[b];"
          "[b][k]sidechaincompress=threshold=0.02:ratio=4:attack=30:release=500[bd];"
          "[a][bd]amix=inputs=2:normalize=0:duration=first[aout]")
    _run(["ffmpeg", "-y", "-i", str(video), "-i", str(bed), "-filter_complex", fc, "-map", "[aout]", "-ar", "48000",
          "-c:a", "pcm_s16le", str(tmp)], "bgm mix")
    err = _run(["ffmpeg", "-i", str(tmp), "-af", "loudnorm=I=-16:TP=-2:print_format=json", "-f", "null", "-"], "loudnorm measure")
    m = json.loads(err[err.rindex("{"):err.rindex("}") + 1])
    ln = (f"loudnorm=I=-16:TP=-2:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}:"
          f"measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true,aresample=48000,alimiter=limit=0.7:level=0")
    _run(["ffmpeg", "-y", "-i", str(video), "-i", str(tmp), "-map", "0:v", "-map", "1:a", "-af", ln, "-c:v", "copy", "-c:a", "aac",
          "-ar", "48000", "-b:a", "192k", "-movflags", "+faststart", str(out)], "bgm final")
    tmp.unlink(missing_ok=True)
    return out
