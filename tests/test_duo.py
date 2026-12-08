"""Duo bits (production/duo.py): voice keys, phone band, script rules, Marie's track and a small rendered episode."""
import json
from pathlib import Path

import numpy as np
import pytest

from production import duo, niche_a2_long as L


def test_prof_keys_unchanged_and_others_distinct():
    from commentary import expressive
    p = {"say": "Hello class."}
    assert duo.vkey(p) == "Hello class." == expressive.voice_key(p)
    assert expressive.key_for(p) == expressive.key_for({"say": "Hello class.", "who": "prof"})
    assert duo.vkey({"say": "Hi.", "who": "marie"}) == "marie|Hi." == expressive.voice_key({"say": "Hi.", "who": "marie"})
    assert duo.vkey({"say": "Hi.", "who": "marie", "via": "phone"}) == "marie|Hi.|phone"
    assert [duo.vkey(x) for x in duo.voice_parts({"say": "Bye!", "who": "both"})] == ["Bye!", "marie|Bye!"]


def test_phone_keeps_the_voice_band_only():
    sr = 24000
    t = np.arange(sr) / sr
    tone = lambda f: np.sin(2 * np.pi * f * t).astype("float32")
    gain = lambda f: np.abs(duo.phone(tone(f), sr)).max() / np.abs(duo.phone(tone(1000), sr)).max()
    assert gain(100) < 0.05 and gain(7000) < 0.05 and gain(2000) > 0.9


def _voiced(scenes):
    out = {}
    for s in scenes:
        for l in s.get("lines", []):
            for p in duo.voice_parts(l):
                d = 0.6 + 0.08 * len(p["say"].split())
                x = (0.2 * np.sin(np.arange(int(d * 24000)) * 0.07) * (np.arange(int(d * 24000)) % 4800 < 3000)).astype("float32")
                out[duo.vkey(p)] = {"wav": "", "dur": d, "data": x, "sr": 24000}
    return duo.finish_voices(scenes, out)


CALL = {"type": "duo", "bit": "call", "lines": [
    {"who": "marie", "via": "phone", "say": "Hello Prof Brainstein, I am at the restaurant waiting for you!"},
    {"who": "prof", "say": "Five more minutes, I promise."}]}
TAKE = {"type": "duo", "bit": "takeover", "lines": [
    {"who": "marie", "say": "Let me explain this part."},
    {"who": "prof", "say": "Hey, that is my class!"}]}
OUTRO = {"type": "duo", "bit": "duo_outro", "lines": [{"who": "both", "say": "See you next time!"}]}


def test_validator_rules():
    talk = {"type": "talk", "lines": [{"say": "A plain lesson line, long enough to count for something here."}] * 6}
    ok = [talk, CALL, talk, TAKE, talk, OUTRO]
    assert duo.validate(ok, L.est_sec, lambda s: 15.0 if s["type"] == "duo" else 150.0) == []
    bad = "\n".join(duo.validate([CALL, dict(TAKE, bit="dance"), {"type": "talk", "lines": [{"who": "marie", "say": "Hi."}]},
                                  {"type": "duo", "bit": "call", "lines": [{"who": "marie", "say": "No phone."}]},
                                  {"type": "duo", "bit": "visit", "lines": [{"who": "marie", "say": "Hi.", "pose": "moonwalk"}]}],
                                 L.est_sec, L.scene_est))
    for want in ("open with the lesson", "bit must be one of", "only duo scenes", "in a call Marie speaks via phone",
                 "not in the pose catalog", "of the video"):
        assert want in bad, want


def test_track_moves_only_the_speakers_mouth():
    talk = {"type": "talk", "words": ["X"], "lines": [{"say": "We start the lesson here."}]}
    sc = {"scenes": [talk, CALL, dict(talk), TAKE, dict(talk), OUTRO]}
    voiced = _voiced(sc["scenes"])
    scenes, total = L.lay_out(sc, voiced)
    nfr = int(round(total * L.FPS))
    tk = L.teacher_track(scenes, voiced, nfr, {})
    tk = duo.track(scenes, voiced, {}, nfr, tk)
    qc = {q["check"]: q for q in duo.checks(scenes, tk, nfr, total)}
    assert qc["speaker_mouth"]["severity"] == "ok"
    call, take = scenes[1], scenes[3]
    f = int((call["lines"][0]["start"] + 0.3) * L.FPS)
    assert tk["bubble"][f] == 1.0 and tk["t_pose"][f] == duo.prof_pose("phone_ear")          # she is on the phone, he listens
    assert any(v != "rest" for v in tk["m_vis"][f:f + 20]) and all(v == "rest" for v in tk["vis"][f:f + 20])
    f = int((take["lines"][0]["start"] + 0.3) * L.FPS)
    from production import stage as G
    assert tk["t_pose"][f] is None                                                             # nudged off: she teaches from his spot
    assert tk["m_cx"][f] == pytest.approx(G.SIDE_CX["L" if tk["side_mix"][f] < 0.5 else "R"])
    fe = int((take["end"] - 0.1) * L.FPS)
    assert tk["t_pose"][fe] is not None                                                        # he is back at the end
    assert take["lines"][0]["start"] - take["start"] == pytest.approx(duo.LEAD["takeover"])
    assert all(len(v) == nfr for k, v in tk.items() if k.startswith("m_") or k == "bubble")


def test_marie_is_drawn_feet_on_the_floor():
    from PIL import Image
    from production import stage as G
    im = Image.new("RGB", (1920, 1080), (30, 52, 42))
    duo.draw_marie(im, "idle", "a", True, 900, 5.0, 3.0, 0.0, -1)
    a = np.array(im).astype(int)
    diff = np.abs(a - np.array([30, 52, 42])).sum(axis=2) > 60
    ys, xs = np.where(diff)
    assert 700 < xs.mean() < 1100 and abs(ys.max() - G.FOOT_Y) < 30
    assert 600 < ys.max() - ys.min() < 860                                                       # about the prof's height


def test_episode_with_duo_renders(tmp_path, monkeypatch):
    import soundfile as sf
    from PIL import Image
    from production import a2_sync, bgm
    from qc import inspector
    sc = {"key": "duo", "title": "Duo", "rows": [], "thumb": {"x": "Psychopath", "y": "Sociopath", "text": "TEST"},
          "pinned_comment": "?", "sources": ["https://a.org/x", "https://b.org/y"],
          "scenes": [{"type": "talk", "words": ["STRESS"], "lines": [{"say": "Stress is a response to a pressure."}]}, CALL,
                     {"type": "outro", "words": ["SUBSCRIBE"], "lines": [{"say": "Subscribe."}]}]}
    monkeypatch.setattr(L, "load_script", lambda k: sc)
    monkeypatch.setattr(L, "validate_script", lambda sc_, rows_=None: [])
    monkeypatch.setattr(L, "BASE", tmp_path)
    card = tmp_path / "card.jpg"
    Image.new("RGB", (812, 692), (60, 90, 70)).save(card)
    monkeypatch.setattr(L, "cards_for", lambda sc_, rows_, out, log=print: ({"psychopath": str(card), "sociopath": str(card)}, [], []))
    monkeypatch.setattr(L, "art_for", lambda sc_, out, log=print: ({}, []))
    monkeypatch.setattr(L, "voice_lines", lambda sc_, vdir, log=print: _voiced(sc_["scenes"]))
    monkeypatch.setattr(L, "word_spans_for", lambda scenes, voiced, vdir: {})
    monkeypatch.setattr(a2_sync, "word_starts", lambda data, sr: [])
    monkeypatch.setattr(inspector, "qc_final", lambda *a, **k: [])
    bed = tmp_path / "bed_src.wav"
    sf.write(str(bed), np.zeros(48000 * 30, dtype="float32"), 48000)
    monkeypatch.setattr(bgm, "make_bed", lambda dur, out, tracks_override=None: (Path(out).write_bytes(bed.read_bytes()), [])[1])
    monkeypatch.setattr(bgm, "attributions", lambda used: [])
    res = L.make("duo", log=lambda *a: None, workers=2)
    meta = json.loads((Path(res["folder"]) / "meta.json").read_text(encoding="utf-8"))
    qc = {q["check"]: q["severity"] for q in meta["qc"]}
    assert qc["speaker_mouth"] == "ok" and qc["av_drift"] == "ok"


def test_marie_mouth_stays_on_her_face():
    """A mouth match that lands on the coat or the hair is refused (that pose keeps its drawn face)."""
    import numpy as np
    from production import rig
    fig = np.zeros((830, 300, 4), dtype="uint8"); fig[10:820, 50:250, 3] = 255         # a figure 810 px tall
    seed = (100, 250, 180, 280)                                                         # idle mouth near 0.32
    assert rig.on_face((100, 255, 180, 290), fig, seed, fig)
    assert not rig.on_face((100, 360, 180, 400), fig, seed, fig)                        # on the coat
    assert not rig.on_face((100, 125, 180, 160), fig, seed, fig)                        # in the hair


def test_mouth_check_survives_a_prop_held_up_and_a_jump():
    """A raised umbrella makes the picture taller, a jump lifts the soles: the mouth still counts as on her face. A covered mouth
    (yawn) never gets lip-sync."""
    import numpy as np
    from production import rig
    idle = np.zeros((800, 300, 4), "uint8"); idle[0:800, 50:250, 3] = 255
    seed = (100, 250, 180, 280)
    tall = np.zeros((950, 500, 4), "uint8"); tall[150:950, 50:250, 3] = 255; tall[0:150, 0:500, 3] = 255   # umbrella on top
    assert rig.on_face((100, 400, 180, 430), tall, seed, idle)
    jump = np.zeros((800, 300, 4), "uint8"); jump[0:700, 50:250, 3] = 255                                 # soles lifted
    assert rig.on_face((100, 250, 180, 280), jump, seed, idle)
    assert not rig.on_face((100, 600, 180, 630), idle, seed, idle)                                         # on the coat
    assert "yawn" in rig.HIDDEN_MOUTH["marie"]


def test_every_marie_pose_either_talks_or_says_why_not():
    """2026-12-07: 13 poses had no mouth found. A calm turned head is placed by hand (shopping); a mouth drawn as part of the
    expression or under her hand stays as drawn, on purpose, with the reason in rig.json."""
    from production import rig
    r = rig.build("marie", log=lambda *a: None)
    for pid, e in r["poses"].items():
        assert e["mouth"] or e.get("no_lipsync") in ("hidden", "drawn"), pid
    assert r["poses"]["shopping"]["mouth"] and r["poses"]["shopping"].get("manual")
    assert not r["poses"]["shock"]["mouth"] and r["poses"]["shock"]["no_lipsync"] == "drawn"


def test_every_new_prof_pose_either_talks_or_says_why_not():
    from production import rig
    from production.assets import catalog
    r = rig.build("prof", log=lambda *a: None)
    lists = rig.PROF_HIDDEN | rig.PROF_DRAWN | rig.PROF_TURNED
    assert not (rig.PROF_HIDDEN & rig.PROF_DRAWN) and not (rig.PROF_DRAWN & rig.PROF_TURNED) and not (rig.PROF_HIDDEN & rig.PROF_TURNED)
    for pose, ent in r["poses"].items():
        assert (ent["moustache"] is None) == (pose in lists or ent.get("no_lipsync") == "not found"), pose
        assert ent["moustache"] or ent["no_lipsync"] in ("hidden", "drawn", "turned", "not found"), pose
        im_rest, im_a = rig.compose("prof", pose, "rest"), rig.compose("prof", pose, "a")
        assert im_rest.size == im_a.size
        from production import teacher2
        if ent["moustache"] is None and not (teacher2.OUT / f"{pose}.png").exists():   # a mouth that may not talk is never painted over
            assert im_rest.tobytes() == im_a.tobytes(), pose


def test_old_prof_poses_still_use_teacher2_unchanged():
    from production import rig, teacher2
    for pose in ("idle", "explain", "point"):
        assert rig.compose("prof", pose, "a").tobytes() == teacher2.compose(pose, "a").tobytes()
