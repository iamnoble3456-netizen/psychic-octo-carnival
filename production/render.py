"""Render segments (clips, bumpers) with burned captions, blurred fill, ducked original audio + voice.
Music is NOT mixed here: one continuous bed is mixed over the whole episode/short (see production/bgm.py)."""
import json
import subprocess
from pathlib import Path

from config import settings as S
from db import store

LAYOUTS = {
    "wide": dict(w=1920, h=1080, font=78, margin=110, blur=30, name="clip.mp4", ass="caps.ass"),
    "short": dict(w=1080, h=1920, font=74, margin=430, blur=40, name="short.mp4", ass="caps_short.ass"),
}


def _ts(t: float) -> str:
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def write_ass(lines, path: Path, layout: str = "wide"):
    L = LAYOUTS[layout]
    head = (f"[Script Info]\nScriptType: v4.00+\nPlayResX: {L['w']}\nPlayResY: {L['h']}\n\n[V4+ Styles]\n"
            "Format: Name,Fontname,Fontsize,PrimaryColour,OutlineColour,BackColour,Bold,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV\n"
            f"Style: Default,Arial,{L['font']},&H00FFFFFF,&H00000000,&HA0000000,1,3,14,0,2,60,60,{L['margin']}\n\n"
            "[Events]\nFormat: Layer,Start,End,Style,Text\n")
    ev = "".join(f"Dialogue: 0,{_ts(l['start'])},{_ts(l['start'] + l['duration'])},Default,{l['text'].replace(chr(10), ' ')}\n"
                 for l in lines)
    path.write_text(head + ev, encoding="utf-8")


def has_audio(p: str) -> bool:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
                        "-of", "csv=p=0", p], capture_output=True, text=True)
    return bool(r.stdout.strip())


def render_segment(src: str, start: float, dur: float, lines: list, rdir: Path, layout: str = "wide",
                   loop: bool = False, sfx: list | None = None, audio: str = "duck", orig_db: float = 0.0) -> Path:
    """lines: [{start, duration, text}] with voice wavs rdir/line{i}.wav. sfx: resolved cues from production/sfx.py.
    Output rdir/<layout name>. audio="keep": the clip's own laughter/animal/human sound stays prominent (louder, only lightly ducked
    under the voice) for formats such as rankings; "duck" is the default comedy mix."""
    L = LAYOUTS[layout]
    keep = audio == "keep"
    name = L["name"].replace(".mp4", "_keep.mp4") if keep else L["name"]
    L = LAYOUTS[layout]
    rdir.mkdir(parents=True, exist_ok=True)
    write_ass(lines, rdir / L["ass"], layout)
    n = len(lines)
    sfx = sfx or []
    inputs = (["-stream_loop", "-1"] if loop else []) + ["-ss", f"{start}", "-t", f"{dur}", "-i", str(Path(src).resolve())]
    for i in range(n):
        inputs += ["-i", f"line{i}.wav"]
    for c in sfx:
        inputs += ["-i", c["file"]]
    parts, labels = [], []
    for i, l in enumerate(lines):
        ms = int(l["start"] * 1000)
        parts.append(f"[{i+1}:a]adelay={ms}|{ms},apad[v{i}]")
        labels.append(f"[v{i}]")
    parts.append(f"{''.join(labels)}amix=inputs={n}:normalize=0:duration=longest,atrim=0:{dur},asetpts=N/SR/TB,loudnorm=I=-16:TP=-2,aresample=48000[voice]")
    parts.append("[voice]asplit=2[vkey][vout]")
    if has_audio(src):
        parts.append(f"[0:a]aresample=48000,atrim=0:{dur},asetpts=N/SR/TB,loudnorm=I={-20 if keep else -27}:TP=-3:LRA=11,volume={orig_db}dB,aresample=48000[a1]")
    else:
        parts.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{dur}[a1]")
    parts.append("[a1][vkey]sidechaincompress=threshold=0.06:ratio=2.5:attack=30:release=400[a1d]" if keep else
                 "[a1][vkey]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=300[a1d]")
    mix_in, k = "[a1d][vout]", 2
    for j, c in enumerate(sfx):   # effects sit above the ducked original, never ducked by voice (cues avoid speech)
        ms = int(c["t"] * 1000)
        parts.append(f"[{n + 1 + j}:a]aresample=48000,aformat=channel_layouts=stereo,volume={c.get('norm_db', 0) + c['gain_db'] + 8}dB,"
                     f"adelay={ms}|{ms},apad,atrim=0:{dur},asetpts=N/SR/TB[s{j}]")
        mix_in += f"[s{j}]"
        k += 1
    parts.append(f"{mix_in}amix=inputs={k}:normalize=0:duration=first,alimiter=limit=0.9:level=0,aresample=48000[aout]")
    w, h = L["w"], L["h"]
    parts.append("[0:v]split=2[bgsrc][fgsrc]")
    parts.append(f"[bgsrc]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},boxblur={L['blur']}:5,eq=brightness=-0.08[bgv]")
    parts.append(f"[fgsrc]scale={w}:{h}:force_original_aspect_ratio=decrease,setsar=1[fgv]")
    parts.append(f"[bgv][fgv]overlay=(W-w)/2:(H-h)/2,subtitles={L['ass']}[vout2]")
    out = rdir / name
    out.unlink(missing_ok=True)
    cmd = ["ffmpeg", "-y", *inputs, "-filter_complex", ";".join(parts), "-map", "[vout2]", "-map", "[aout]",
           "-c:v", "h264_nvenc", "-preset", "p5", "-cq", "23", "-r", "30", "-c:a", "aac", "-ar", "48000", "-b:a", "192k",
           "-t", f"{dur}", "-movflags", "+faststart", name]
    r = subprocess.run(cmd, cwd=rdir, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode or not out.exists():
        store.agent_inbox("render_failed", r.stderr[-500:], where=str(rdir))
        raise SystemExit("render failed:\n" + r.stderr[-800:])
    return out


def render_clip(clip_id: int, layout: str = "wide", audio: str = "duck", orig_db: float = 0.0) -> Path:
    c = store.conn()
    clip = c.execute("SELECT * FROM clips WHERE id=?", (clip_id,)).fetchone()
    rdir = S.WORK / "render" / f"{clip_id:04d}"
    voiced = json.loads((rdir / "voiced.json").read_text(encoding="utf-8"))
    cut = json.loads((S.TASKS_DONE / f"{clip_id:04d}_analyze" / "result.json").read_text(encoding="utf-8"))["best_cut"]
    out = render_segment(clip["path"], cut["start"], cut["end"] - cut["start"], voiced["lines"], rdir, layout,
                         sfx=voiced.get("sfx", []), audio=audio, orig_db=orig_db)
    if layout == "wide" and audio == "duck":
        store.set_state(c, clip_id, "RENDERED")
    return out


def burn_cards(src: Path, cards: list[dict], out: Path, layout: str = "wide") -> Path:
    """Burn on-screen cards (e.g. '#3 - 7/10') over a finished video. cards: [{start, dur, text}], top of frame. Audio is copied."""
    L = LAYOUTS[layout]
    ass = out.with_suffix(".cards.ass")
    nl = chr(10)
    head = nl.join([
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {L['w']}", f"PlayResY: {L['h']}", "", "[V4+ Styles]",
        "Format: Name,Fontname,Fontsize,PrimaryColour,OutlineColour,BackColour,Bold,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV",
        f"Style: Card,Arial,{int(L['font'] * 0.9)},&H0000E5FF,&H00000000,&HC0000000,1,3,10,0,8,60,60,{int(L['h'] * 0.06)}", "",
        "[Events]", "Format: Layer,Start,End,Style,Text", ""])
    ass.write_text(head + "".join(f"Dialogue: 0,{_ts(c['start'])},{_ts(c['start'] + c['dur'])},Card,{c['text']}{nl}" for c in cards), encoding="utf-8")
    out.unlink(missing_ok=True)
    r = subprocess.run(["ffmpeg", "-y", "-i", str(src.resolve()), "-vf", f"subtitles={ass.name}", "-c:v", "h264_nvenc", "-preset", "p5",
                        "-cq", "23", "-r", "30", "-c:a", "copy", "-movflags", "+faststart", out.name], cwd=out.parent, capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    ass.unlink(missing_ok=True)
    if r.returncode or not out.exists():
        raise SystemExit("burn cards failed:" + nl + r.stderr[-600:])
    return out
