import copy
import json
from pathlib import Path

from production import niche_a2 as A, niche_a2_long as L


def test_every_long_script_is_valid_sourced_and_paced():
    keys = L.scripts()
    assert "dark-traits" in keys
    rows, chars = A.bank(), A.characters()
    for k in keys:
        sc = L.load_script(k)
        assert L.validate_script(sc, rows, chars) == [], (k, L.validate_script(sc, rows, chars))
        durs = [L.scene_est(s) for s in sc["scenes"]]
        assert max(L.break_gaps(durs, [s["type"] in L.BREAKS for s in sc["scenes"]])) <= L.MAX_BREAK_GAP * 1.1
        facts = [l for s in sc["scenes"] for l in s.get("lines", []) if l.get("fact")]
        assert len(facts) >= 20 and all(l["src"] for l in facts)
        used = {i for l in facts for i in l["src"]}
        assert used == set(range(len(sc["sources"]))), "every listed source is used by a line, every line's source is listed"


def test_validate_script_guards():
    good = L.load_script("dark-traits")
    def broken(fn):
        sc = copy.deepcopy(good); fn(sc); return L.validate_script(sc)
    art = lambda sc: next(s for s in sc["scenes"] if s["type"] == "art")
    assert broken(lambda sc: art(sc)["lines"][1].pop("src"))                               # unsourced fact line
    assert broken(lambda sc: art(sc)["lines"][1].update(src=[99]))                         # source index out of range
    assert broken(lambda sc: sc["scenes"][0]["lines"][0].update(say="They kill for fun."))  # banned word
    assert broken(lambda sc: next(s for s in sc["scenes"] if s["type"] == "pair").update(x="Gaslighting"))   # a term from another cluster
    ex = lambda sc: next(s for s in sc["scenes"] if s["type"] == "ex")
    assert broken(lambda sc: ex(sc).update(life="a poster with big text on a wall"))        # everyday scene: no text
    assert broken(lambda sc: ex(sc)["lines"][0].update(fact=True, src=[0]))                 # everyday scene is not a claim
    assert broken(lambda sc: next(s for s in sc["scenes"] if s["type"] == "art").update(art="the Joker laughing on stairs"))
    assert broken(lambda sc: sc["scenes"].insert(0, {"type": "title", "text": "Intro"}))  # no cold open
    assert broken(lambda sc: sc.update(sources=["https://dictionary.apa.org/a", "https://dictionary.apa.org/b"]))   # one site
    def long_panel(sc):                                                                    # 3 minutes of panel, no break
        sc["scenes"] = [s for s in sc["scenes"] if s["type"] not in L.BREAKS]
    assert any("full-canvas break" in b for b in broken(long_panel))


def test_wide_captions_fit_two_lines_and_cover_the_line():
    sc = L.load_script("dark-traits")
    for s in sc["scenes"]:
        for l in s.get("lines", []):
            pieces, est = L.cap_pieces(l["say"], 6.0)
            assert " ".join(pieces).split() == l["say"].split()
            assert all(L._fits(p) for p in pieces) and abs(sum(est) - 6.0) < 1e-6


def test_chapters_and_description():
    scenes = [{"type": "question", "start": 0.4}, {"type": "title", "text": "What the words mean", "start": 40.0},
              {"type": "title", "text": "How it starts", "start": 95.5}]
    ch = L.chapters_of(scenes, "Hannibal or the Joker?")
    assert ch[0] == {"t": 0.0, "title": "Hannibal or the Joker?"} and len(ch) == 3              # YouTube: first chapter at 0:00
    sc = L.load_script("dark-traits")
    d = L.description(sc, ch, ["Music: x"])
    assert "0:00 Hannibal or the Joker?" in d and "1:35 How it starts" in d
    assert all(u in d for u in sc["sources"]) and "not diagnoses" in d


def _mini(tmp_path, monkeypatch):
    """A 3-scene episode (panel, table, sign-off) with fake voice, cards and music, rendered for real."""
    import numpy as np
    import soundfile as sf
    from PIL import Image
    from production import a2_sync, bgm
    rows = A.bank()
    sc = {"key": "mini", "title": "Mini", "cluster": "dark traits", "rows": ["psychopath|sociopath"], "thumb": {"x": "Psychopath", "y": "Sociopath", "text": "TEST"},
          "pinned_comment": "Which one?", "sources": ["https://dictionary.apa.org/psychopathy", "https://my.clevelandclinic.org/x"],
          "scenes": [
              {"type": "pair", "x": "Psychopath", "y": "Sociopath", "lines": [{"say": "This is a psychopath.", "focus": "x", "fact": True, "src": [0]},
                                                                            {"say": "And this is a sociopath.", "focus": "y"}]},
              {"type": "table", "cols": ["Psychopath", "Sociopath"], "rows": [["Core", "Cold", "Volatile"]],
               "lines": [{"say": "Side by side.", "fact": True, "src": [0, 1]}]},
              {"type": "outro", "words": ["COMMENT", "SUBSCRIBE"], "lines": [{"say": "Comment and subscribe."}]}]}
    monkeypatch.setattr(L, "load_script", lambda k: sc)
    monkeypatch.setattr(L, "validate_script", lambda sc_, rows_=None: [])
    monkeypatch.setattr(L, "BASE", tmp_path)
    card = tmp_path / "card.jpg"
    Image.new("RGB", (812, 692), (60, 90, 70)).save(card)
    monkeypatch.setattr(L, "cards_for", lambda sc_, rows_, out, log=print: ({"psychopath": str(card), "sociopath": str(card)}, ["Card credit"], []))
    monkeypatch.setattr(L, "art_for", lambda sc_, out, log=print: ({}, []))
    def fake_voice(sc_, vdir, log=print):
        out = {}
        for s in sc_["scenes"]:
            for l in s.get("lines", []):
                d = 0.6 + 0.08 * len(l["say"].split())
                x = (0.2 * np.sin(np.arange(int(d * 24000)) * 0.07)).astype("float32")
                out[l["say"]] = {"wav": "", "dur": d, "data": x, "sr": 24000}
        return out
    monkeypatch.setattr(L, "voice_lines", fake_voice)
    monkeypatch.setattr(a2_sync, "word_starts", lambda data, sr: [])
    from qc import inspector
    monkeypatch.setattr(inspector, "qc_final", lambda *a, **k: [])
    bed = tmp_path / "bed_src.wav"
    sf.write(str(bed), np.zeros(48000 * 30, dtype="float32"), 48000)
    monkeypatch.setattr(bgm, "make_bed", lambda dur, out, tracks_override=None: (Path(out).write_bytes(bed.read_bytes()), [])[1])
    monkeypatch.setattr(bgm, "attributions", lambda used: [])
    return L.make("mini", log=lambda *a: None, workers=2)


def test_mini_episode_renders_1080p_with_audio_in_sync(tmp_path, monkeypatch):
    res = _mini(tmp_path, monkeypatch)
    folder = Path(res["folder"])
    v = folder / "video.mp4"
    assert v.exists() and (folder / "thumbnail.jpg").exists() and (folder / "contact.jpg").exists()
    import subprocess
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate", "-of", "json", str(v)],
                       capture_output=True, text=True)
    st = json.loads(r.stdout)["streams"][0]
    assert (st["width"], st["height"], st["r_frame_rate"]) == (1920, 1080, "30/1")
    secs = L.stream_secs(v)
    assert abs(secs["video"] - secs["audio"]) < 0.05                                            # one audio render, no drift
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    assert meta["category"] == "Education" and meta["chapters"][0]["t"] == "0:00"
    assert next(q for q in meta["qc"] if q["check"] == "av_drift")["severity"] == "ok"
    assert not (folder / "chunks").exists() and not (folder / "frames").exists()                 # working files cleaned up
    from PIL import Image
    assert Image.open(folder / "thumbnail.jpg").size == (1280, 720)


def test_camera_never_holds_still_and_never_jumps():
    s = {"start": 10.0}
    z = [L.camera(10.0 + i / 30, s) for i in range(30 * 12)]                     # a 12 s scene, one long caption piece
    assert max(abs(a - b) for a, b in zip(z[45:], z[46:])) < 0.004             # smooth after the opening punch
    for i in range(15, len(z) - 90, 15):                                         # every 3 s window still moves the camera
        assert max(z[i:i + 90]) - min(z[i:i + 90]) > 0.02, i


def test_caption_sync_reads_spoken_numbers_in_long_form_only():
    from production import a2_sync
    heard = [("1", 0.0), ("cycle", 0.94), ("path", 1.2), ("and", 1.4), ("sociopath", 1.64)]
    pieces = ["One.", "Psychopath and sociopath"]
    assert a2_sync.boundaries(pieces, heard, numbers=True)[0] is not None
    assert a2_sync.boundaries(pieces, heard) == [None]                           # Shorts keep their old behaviour


def test_stick_touches_text_before_its_first_letter_and_pictures_inside():
    from production import stage as G
    box = (700, 300, 1000, 350)
    tx, _ = G.aim_point(box, "L", text=True)
    assert box[0] - G.RING_PAD[0] < tx < box[0]                                  # in the ring's margin, not on the words
    px, _ = G.aim_point(box, "L")
    assert px > box[0]
    tx, _ = G.aim_point(box, "R", text=True)
    assert box[2] < tx < box[2] + G.RING_PAD[0]


def test_music_bed_has_no_holes(tmp_path):
    """A pause inside a song must not leave silence in the long-form bed (anxiety-stress pilot, 2026-12-06)."""
    import numpy as np
    import soundfile as sf
    sr = 48000
    t = np.arange(sr * 20) / sr
    x = 0.2 * np.sin(2 * np.pi * 330 * t)
    x[sr * 8:int(sr * 10.5)] = 0                                    # a 2.5 s pause in the song
    src, dst = tmp_path / "raw.wav", tmp_path / "bed.wav"
    sf.write(str(src), np.stack([x, x], 1).astype("float32"), sr)
    L.bed_without_holes(src, dst, 15.0)
    y, _ = sf.read(str(dst), dtype="float32")
    y = y.mean(axis=1)
    assert abs(len(y) / sr - 15.0) < 0.05
    w = sr // 4
    lv = [20 * np.log10(np.sqrt((y[i:i + w] ** 2).mean()) + 1e-9) for i in range(0, sr * 11, w)]
    assert min(lv[2:]) > -30                                        # music all the way (fade-out starts at 12 s)


def test_final_audio_is_the_measured_one(tmp_path):
    """The last AAC encode moves the true peak (pilot: -1.1 dBFS became +0.4 after the length trim): finish_audio must leave a file
    that was measured under PEAK_MAX and cut to the picture length."""
    import subprocess
    import numpy as np
    import soundfile as sf
    from production import loudness
    sr = 48000
    t = np.arange(int(sr * 6.5)) / sr
    x = 0.3 * np.sin(2 * np.pi * 220 * t)
    x[sr * 2:sr * 2 + 40] = 0.999 * np.sign(np.sin(2 * np.pi * 3000 * t[:40]))   # a sharp transient at full scale
    wav, mp4 = tmp_path / "a.wav", tmp_path / "v.mp4"
    sf.write(str(wav), np.stack([x, x], 1).astype("float32"), sr)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=black:s=64x64:r=30:d=6", "-i", str(wav),
                    "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-c:a", "aac", "-b:a", "192k", str(mp4)], check=True)
    before = loudness.measure(mp4)
    assert before["peak"] > L.PEAK_MAX
    loud = L.finish_audio(mp4, 6.0, before)
    assert loud["peak"] <= L.PEAK_MAX and loud["trim"] > 0
    assert loudness.measure(mp4)["peak"] == loud["peak"]
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=duration", "-of", "csv=p=0",
                                str(mp4)], capture_output=True, text=True).stdout.strip())
    assert abs(dur - 6.0) < 0.05


def test_end_fade_is_not_a_dropout():
    """The music's own fade-out after the last word passes; a gap mid-video, or one over the last words, still fails."""
    from production import niche_a2_long as L
    gap = lambda t: {"check": "audio_gap", "severity": "fail", "detail": f"silence from {t}s (music/voice dropped out)"}
    got = L.end_fade_ok([gap(584.16), gap(300.0)], 585.27, 582.9)
    assert [i["severity"] for i in got] == ["ok", "fail"]
    assert "fade-out" in got[0]["detail"]
    assert L.end_fade_ok([gap(584.16)], 585.27, 584.9)[0]["severity"] == "fail"     # voice still talking there


def test_4k_upload_copy(tmp_path):
    import subprocess
    src = tmp_path / "s.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=1920x1080:rate=30:duration=1", "-f", "lavfi",
                    "-i", "sine=duration=1", "-c:v", "libx264", "-c:a", "aac", "-shortest", str(src)], check=True)
    out = L.make_4k(src, tmp_path / "v4k.mp4")
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,codec_name,width,height", "-of", "csv=p=0", str(out)],
                       capture_output=True, text=True).stdout.split()
    assert any("hevc" in x and "3840" in x and "2160" in x for x in p)
    assert any(x.startswith("aac") for x in p)                             # the measured audio is copied, not re-encoded


def test_open_and_closed_loops_are_checked():
    """2026-12-20 (the human): long-form uses open and closed loops; a question planted must be answered later, the big one near the end."""
    import copy, json
    sc = json.loads(open("config/niche_a2_long/manipulation-persuasion.json", encoding="utf-8").read())
    assert L.loop_problems(sc) == []
    ids = [e["id"] for e in L.loops(sc)]
    assert ids[0] == "shop" and len(ids) >= L.LOOP_MIN
    bad = copy.deepcopy(sc)
    for s in bad["scenes"]:
        for l in s.get("lines", []):
            if l.get("loop") == "close:test":
                l.pop("loop")
    assert any("loop 'test'" in x for x in L.loop_problems(bad))          # opened, never answered
    early = copy.deepcopy(sc)
    early["scenes"][1]["lines"][0]["loop"] = "close:shop"
    for s in early["scenes"][2:]:
        for l in s.get("lines", []):
            if l.get("loop") == "close:shop":
                l.pop("loop")
    assert any("first loop 'shop' closes" in x for x in L.loop_problems(early))
    old = json.loads(open("config/niche_a2_long/anger-rage.json", encoding="utf-8").read())
    assert L.loop_problems(old) == []                                     # scripts without loops are not affected


def test_no_music_pauses_are_judged_not_failed():
    """2026-12-20: with no music, a pause between lines is fine; silence inside a line or dead air over 1.6 s still fails."""
    tl = [{"start": 0.0, "duration": 4.0, "text": "one"}, {"start": 5.0, "duration": 4.0, "text": "two"}]
    got = L.judge_gaps([(4.05, 4.9), (6.0, 7.5), (9.1, 12.0)], tl, 30.0)
    assert [g["severity"] for g in got] == ["ok", "fail", "fail"]
    assert "inside a spoken line" in got[1]["detail"] and "dead air" in got[2]["detail"]
    assert L.judge_gaps([(28.9, None)], tl, 30.0)[0]["severity"] == "ok"           # the ending


def test_chapter_cards_are_read_out_when_there_is_no_music():
    assert L.title_line({"kicker": "Chapter 2", "text": "Manipulation"})["say"] == "Chapter 2. Manipulation."
    sc = L.apply_style({"style": 2, "scenes": [{"type": "title", "kicker": "Chapter 1", "text": "What it is"}]})
    assert sc["scenes"][0]["lines"][0]["say"] == "Chapter 1. What it is."


def test_narrator_is_sped_up_a_little(tmp_path):
    """2026-12-21: the human asked for the narrator a little faster: the teacher's take plays 8 % faster, cached beside it."""
    import numpy as np, soundfile as sf
    from production import niche_a2_long as L
    src = tmp_path / "take.wav"
    sf.write(str(src), (0.2 * np.sin(np.linspace(0, 2000, 48000))).astype("float32"), 48000)
    assert 1.03 <= L.NARRATOR_TEMPO <= 1.15
    fast = L.narrator_fast(str(src))
    assert fast != str(src) and abs(sf.info(fast).duration - 1.0 / L.NARRATOR_TEMPO) < 0.02
    assert L.narrator_fast(str(src), 1.0) == str(src)


def test_a_word_in_two_pairs_keeps_its_first_card(tmp_path, monkeypatch):
    """2026-12-21: Persuasion is in two pairs; the second pair's card file overwrote Morpheus. Each pair now draws into its own folder."""
    from pathlib import Path
    from production import niche_a2 as A, niche_a2_long as L
    rows = [{"x": "Persuasion", "y": "Manipulation"}, {"x": "Persuasion", "y": "Coercion"}]
    monkeypatch.setattr(A, "characters", lambda: {})
    monkeypatch.setattr(A, "draw_arts", lambda use, log: {})
    def fake(r, img_dir, taken, chars, log, arts=None):
        img_dir.mkdir(parents=True, exist_ok=True)
        a, b = img_dir / "persuasion_card.jpg", img_dir / f"{r['y'].lower()}_card.jpg"
        a.write_text(r["y"]); b.write_text(r["y"])
        return {"a_img": str(a), "b_img": str(b), "credits": [], "flags": []}
    monkeypatch.setattr(A, "prepare_pair", fake)
    sc = {"rows": [A.pair_key(r) for r in rows]}
    cards, _, _ = L.cards_for(sc, rows, tmp_path)
    assert Path(cards["persuasion"]).read_text() == "Manipulation"      # still the first pair's card after the second is drawn
    assert Path(cards["coercion"]).parent != Path(cards["persuasion"]).parent
