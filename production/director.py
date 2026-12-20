"""Episode director: Hook bumper -> clips (best first, second-best last, category cooldown) -> CTA bumper.
Long-form: length is not a priority; every QC_PASSED clip is included (nothing skipped, nothing padded)."""
import json
import subprocess
import time
from pathlib import Path

from config import settings as S
from db import store
from production import bgm, bumpers, formats, packaging, render
from qc import inspector


def _dur(p: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True)
    return float(r.stdout.strip())


def used_in_posts(c, kind: str) -> set[int]:
    """Clip ids already inside a queued/posted video of this kind (so a new episode/Short never repeats them)."""
    used = set()
    q, args = ("SELECT clip_ids FROM posts WHERE state!='FAILED'", ()) if kind == "any" else         ("SELECT clip_ids FROM posts WHERE kind=? AND state!='FAILED'", (kind,))
    for r in c.execute(q, args):
        used |= set(json.loads(r["clip_ids"]))
    return used


def load_candidates(c, exclude=(), kind: str | None = None):
    if kind:
        exclude = set(exclude) | used_in_posts(c, kind)
    out = []
    for r in c.execute("SELECT * FROM clips WHERE state IN ('QC_PASSED','EPISODE_ASSEMBLED') ORDER BY id"):
        if r["id"] in exclude:
            continue
        rp = S.TASKS_DONE / f"{r['id']:04d}_analyze" / "result.json"
        if not rp.exists() or not (S.WORK / "render" / f"{r['id']:04d}" / "clip.mp4").exists():
            continue
        a = json.loads(rp.read_text(encoding="utf-8"))
        cut = a["best_cut"]
        out.append({"row": r, "cat": a["category"], "score": a["funny_score"], "dur": cut["end"] - cut["start"],
                    "summary": a["summary"]})
    return out


def arrange(clips, max_same_run=2):
    """Strongest clip first, second-strongest last, middle ordered to avoid long same-category runs."""
    cs = sorted(clips, key=lambda x: -x["score"])
    if len(cs) <= 2:
        return cs
    first, last, pool = cs[0], cs[1], list(cs[2:])
    order = [first]
    while pool:
        run = 0
        for p in reversed(order):
            if p["cat"] == order[-1]["cat"]:
                run += 1
            else:
                break
        pick = next((p for p in pool if not (p["cat"] == order[-1]["cat"] and run >= max_same_run)), pool[0])
        pool.remove(pick)
        order.append(pick)
    return order + [last]


def _label(i, n):
    if i == 0:
        return "Opener"
    if i == n - 1 and n > 2:
        return "Finale"
    third = max((n - 2) / 3, 1)
    return f"Round {min(int((i - 1) // third) + 1, 3)}"


def _run(args, what):
    r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        store.agent_inbox("assemble_failed", f"{what}: " + r.stderr[-400:])
        raise SystemExit(f"{what} failed:\n" + r.stderr[-600:])


def concat(files: list[Path], out: Path):
    """Video: concat demuxer, stream copy (no audio). Audio: each clip decoded to PCM, trimmed/padded to its
    exact VIDEO duration, then joined. (Stream-copy concat of the clips' audio produced 60 s silent blocks.)"""
    lst = out.with_suffix(".txt")
    lst.write_text("".join(f"file '{f.resolve().as_posix()}'\n" for f in files), encoding="utf-8")
    vid = out.with_suffix(".v.mp4")
    _run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-an", "-c:v", "copy", str(vid)], "concat video")
    wavs = []
    for i, f in enumerate(files):
        vd = float(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=duration",
                                   "-of", "csv=p=0", str(f)], capture_output=True, text=True).stdout.strip())
        w = out.with_name(f"{out.stem}_a{i:03d}.wav")
        _run(["ffmpeg", "-y", "-i", str(f), "-vn", "-af", f"aresample=48000,apad=whole_dur={vd:.4f},atrim=0:{vd:.4f}",
              "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(w)], f"decode audio {f.parent.name}")
        wavs.append(w)
    alst = out.with_suffix(".a.txt")
    alst.write_text("".join(f"file '{w.resolve().as_posix()}'\n" for w in wavs), encoding="utf-8")
    aud = out.with_suffix(".a.wav")
    _run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(alst), "-c:a", "pcm_s16le", str(aud)], "concat audio")
    _run(["ffmpeg", "-y", "-i", str(vid), "-i", str(aud), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac",
          "-b:a", "256k", "-ar", "48000", str(out)], "mux")
    for w in wavs + [aud, vid, alst]:
        w.unlink(missing_ok=True)
    return lst


def _raw_audio_check(raw: Path, name: str):
    """Voice/clip audio must survive the join BEFORE music is added (music can hide a dropout)."""
    err = inspector._ff(["-i", str(raw), "-vn", "-af", "silencedetect=n=-60dB:d=10", "-f", "null", "-"])
    starts = [float(x) for x in __import__("re").findall(r"silence_start: ([\d.]+)", err)]
    if starts:
        iss = [{"check": "raw_audio_dropout", "severity": "fail",
                "detail": f"{raw.name}: >10s digital silence starting at {', '.join(f'{s:.0f}s' for s in starts)}"}]
        inspector._record(name, iss)
        raise SystemExit("raw audio dropout: " + iss[0]["detail"])


def _novelty(c, folder: Path, clip_ids: list[int], timeline: list[dict], skip_reuse: bool = False):
    """Save every spoken line (hook/CTA included) for future repeat checks; refuse a build that repeats clips or the hook."""
    from production import novelty
    texts = [t["text"] for t in timeline]
    (folder / "lines.json").write_text(json.dumps({"lines": texts}, indent=1), encoding="utf-8")
    res = novelty.check(c, [] if skip_reuse else clip_ids, texts, hook=texts[0] if texts else "", folder=str(folder))
    for w in res["warn"]:
        print("  [novelty warn]", w)
    if res["fail"]:
        raise SystemExit("novelty FAIL: " + "; ".join(res["fail"]))


def assemble(max_clips: int | None = None, rebuild: bool = False, brief: dict | None = None) -> str:
    c = store.conn()
    reserved = bumpers.reserved_clip_ids()
    clips = load_candidates(c, exclude=reserved, kind=None if rebuild else "any")
    if not clips:
        raise SystemExit("no QC_PASSED clips to assemble")
    fmt = formats.load((brief or {}).get("format"))
    pol = formats.audio_policy(brief or {}, fmt)
    if (brief or {}).get("clips"):   # the human/agent named the clips
        want = [int(i) for i in brief["clips"]]
        clips = [x for x in clips if x["row"]["id"] in want]
    max_clips = max_clips or ((brief.get("max_clips") or fmt["max_clips"]) if brief else None)
    if max_clips:   # smaller episodes: keep the best-scoring clips only
        clips = sorted(clips, key=lambda x: -x["score"])[:max_clips]
    order = formats.order(clips, fmt, brief or {}, arrange)
    edir = S.WORK / "episodes" / f"ep_{int(time.time())}"
    edir.mkdir(parents=True, exist_ok=True)
    brief = brief or {}
    hook_b = bumpers.build("hook", lines=brief.get("hook_lines"))
    cta_b = bumpers.build("cta", lines=brief.get("cta_lines"))
    (edir / "bumpers_used.json").write_text(json.dumps({"hook": {k: hook_b[k] for k in ("idx", "clip_id", "first_line")},
                                                        "cta": {k: cta_b[k] for k in ("idx", "clip_id", "first_line")}}, indent=1), encoding="utf-8")
    files = [hook_b["path"]] + [S.WORK / "render" / f"{x['row']['id']:04d}" / "clip.mp4" if pol["original"] == "duck"
                                 else render.render_clip(x["row"]["id"], "wide", audio="keep", orig_db=pol.get("orig_db", 0)) for x in order] + [cta_b["path"]]
    for f in files:
        if not f.exists() or f.stat().st_size < 10_000:
            raise SystemExit(f"missing/empty segment: {f}")
    raw = edir / "raw.mp4"
    lst = concat(files, raw)
    _raw_audio_check(raw, f"episode:{edir.name}")
    seg_durs = [_dur(f) for f in files]
    if fmt["cards"] != "none":   # on-screen rank / contender cards, timed from the real segment durations
        starts = [sum(seg_durs[:i + 1]) for i in range(len(order))]
        cards = formats.make_cards(fmt["cards"], starts, seg_durs[1:-1], [formats.score_of(x, brief or {}) for x in order])
        raw_c = render.burn_cards(raw, cards, edir / "raw_cards.mp4")
        raw_c.replace(raw)
    total = _dur(raw)
    # voice timeline (episode-relative) + chapters, from real segment durations
    timeline, chapters, attrs, t = [], [], [], 0.0
    names = ["Hook"] + ([formats.card_text("rank", i, len(order)) for i in range(len(order))] if fmt["order"] == "countdown"
                        else [_label(i, len(order)) for i in range(len(order))]) + ["Verdict" if fmt["order"] == "countdown" else "Outro"]
    segs = [("hook", hook_b["lines"])]
    segs += [(x["row"]["id"], json.loads((S.WORK / "render" / f"{x['row']['id']:04d}" / "voiced.json").read_text(encoding="utf-8"))["lines"])
             for x in order]
    segs.append(("cta", cta_b["lines"]))
    for i, (sid, lines) in enumerate(segs):
        m, s = divmod(int(t), 60)
        title = "Stop Scrolling opener" if i == 0 else "Thanks for watching" if i == len(segs) - 1 else order[i - 1]["summary"][:55]
        chapters.append(f"{m}:{s:02d} {names[i]} - {title}")
        for l in lines:
            timeline.append({"start": t + l["start"], "duration": l["duration"], "text": l["text"]})
        if 0 < i < len(segs) - 1:
            attrs.append(order[i - 1]["row"]["attribution"])
        t += seg_durs[i]
    # also credit the bumper source clips
    c2 = store.conn()
    for cid in sorted({hook_b["clip_id"], cta_b["clip_id"]}):
        a = c2.execute("SELECT attribution FROM clips WHERE id=?", (cid,)).fetchone()["attribution"]
        if a not in attrs:
            attrs.append(a)
    bed = edir / "bed.wav"
    used = bgm.make_bed(total, bed, bgm.tracks_matching(pol.get("music_tracks")))
    final = edir / "episode.mp4"
    bgm.mix_under(raw, bed, final, gain=pol["music_gain"])
    from production import uhd
    uhd.upload_copy(final)                                           # episode_4k.mp4: the upload file (4K only, 2026-12-19)
    if pol["music"] != "none":
        bgm.record(used, str(edir))
    music = bgm.attributions(used) if pol["music"] != "none" else []
    if brief and brief.get("title") and not (edir / "packaging_override.json").exists():
        (edir / "packaging_override.json").write_text(json.dumps({"title": brief["title"].format(n=len(order))}), encoding="utf-8")
    elif fmt.get("title") and not (edir / "packaging_override.json").exists():
        (edir / "packaging_override.json").write_text(json.dumps({"title": fmt["title"].format(n=len(order))}), encoding="utf-8")
    desc = ("STOP SCROLLING - animals, roasting you.\n\nChapters:\n" + "\n".join(chapters) +
            "\n\nLike if you got roasted. Comment which animal is you. Subscribe or the goat tells everyone.\n"
            "\nClip credits:\n" + "\n".join("- " + a for a in attrs) +
            ("\n\nMusic credits:\n" + "\n".join("- " + a for a in music) if music else ""))
    (edir / "description.txt").write_text(desc, encoding="utf-8")
    segments_found = sum(1 for ln in lst.read_text(encoding="utf-8").splitlines() if ln.startswith("file "))
    (edir / "episode.json").write_text(json.dumps(
        {"clips": [x["row"]["id"] for x in order], "segments": len(files), "duration": total,
         "privacy": "UNLISTED"}, indent=2), encoding="utf-8")
    _novelty(c, edir, [x["row"]["id"] for x in order], timeline, rebuild)
    issues = inspector.qc_final(final, total, f"episode:{edir.name}", timeline, len(files), segments_found,
                               silence_sev="warn" if pol["music"] == "none" else "fail", min_sec=fmt.get("min_sec", 300))   # no music requested: quiet stretches are a warning
    pkg = packaging.package("episode", edir, [x["row"]["id"] for x in order])
    print(f"title: {pkg['title']}  thumbnail: {edir / 'thumbnail.jpg'}")
    for x in order:
        store.set_state(c, x["row"]["id"], "EPISODE_ASSEMBLED", edir.name)
    bumpers.record("hook", hook_b["idx"], str(edir))
    bumpers.record("cta", cta_b["idx"], str(edir))
    fails = [i for i in issues if i["severity"] == "fail"]
    print(f"segments={len(files)} duration={total:.0f}s fails={len(fails)} warns={len(issues) - len(fails)}")
    for i in issues:
        print(f"  [{i['severity']}] {i['check']}: {i['detail']}")
    return str(edir)
