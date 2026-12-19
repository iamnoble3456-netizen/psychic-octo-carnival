"""2026-12-08 long-form pass: the prof's 81-pose library (profpose), the mouth blend, choreography (choreo), the 0.00 s hook, the
ComfyUI guard (no silent photos), bigger diagram text, the duo water hand-off / anonymous ringing call and in-story CTAs."""
import numpy as np
import pytest

from production import choreo, duo, profpose, niche_a2_long as L


# ---------------------------------------------------------------- pose library
def test_all_poses_reachable_and_new_ones_counted():
    names = profpose.names()
    assert len(set(profpose.new_names())) == 67                    # +3 P20 board poses (2026-12-19)
    assert set(profpose.new_names()) <= set(names) and len(names) >= 67 + 17
    for p in names:
        inf = profpose.info(p)
        assert inf["size"][0] > 0 and len(inf["foot"]) == 2, p


def test_every_choreo_pose_exists():
    have = set(profpose.names())
    for pools in (choreo.EMOTION, choreo.REACT, choreo.P_LISTEN):
        for pool in pools.values():
            assert set(pool) <= have, set(pool) - have
    assert set(choreo.GENERAL) <= have
    for _, poses in choreo.CUES:
        assert set(poses) <= have, set(poses) - have
    from production import rig
    marie = set(rig.rig("marie")["poses"])
    for pool in choreo.M_LISTEN.values():
        assert set(pool) <= marie, set(pool) - marie


def test_speaking_poses_always_lip_sync():
    for say in ("One. Stress is a response.", "Two.", "The NHS says this.", "You know this one?", "It is not a myth.",
                "A deadline at noon.", "Good news, it works."):
        for j in range(4):
            seq = choreo.prof_line({"say": say, "emotion": "serious"}, {"type": "talk"}, j)
            assert seq and all(profpose.talks(p) for p in seq), (say, seq)
    for k in range(10):
        assert choreo.marie_line({"say": "Here, water."}, k) in choreo._marie_talks()


def test_cues_pick_the_matching_gesture():
    assert choreo.prof_line({"say": "Three. A phobia sticks to one thing."}, {}, 0)[0] == "count3"
    assert choreo.prof_line({"say": "The dictionary defines it."}, {}, 0)[0] in ("book_show", "book_read", "book_page")
    assert choreo.prof_line({"say": "Do you know why?"}, {}, 0)[0] in ("point_viewer", "wink_thumb", "idle_lean")


def test_listener_never_freezes():
    """Over a line the listener changes pose (k = change index) and it is never the plain idle."""
    l = {"say": "Let me take this part, dear. The WHO says burnout is an occupational phenomenon.", "emotion": "excited"}
    for who in ("marie", "prof"):
        poses = [choreo.listener(who, l, k) for k in range(4)]
        assert "idle" not in poses and len(set(poses)) >= 2, (who, poses)
    funny = {"say": "Well, you are causing me some right now!", "act": "[chuckle]"}
    assert choreo.listener("prof", funny, 0) in choreo.P_LISTEN["caught"]          # caught off guard first


# ---------------------------------------------------------------- the mouth blend (no mask look)
@pytest.fixture
def blend_on():
    old = profpose.BLEND
    profpose.BLEND = True
    yield
    profpose.BLEND = old


def test_blend_keeps_size_and_opens_the_mouth(blend_on):
    pose = next(p for p in profpose.new_names() if profpose.talks(p))
    rest = np.asarray(profpose.compose(pose, "rest"))
    a = np.asarray(profpose.compose(pose, "a"))
    assert rest.shape == a.shape
    diff = np.abs(rest.astype(int) - a.astype(int)).max(-1) > 30
    ys, xs = np.where(diff)
    assert 0 < diff.mean() < 0.04                                       # only the mouth and jaw change
    h = rest.shape[0]
    assert ys.min() > 0.03 * h and ys.max() < 0.5 * h                    # ... on the head, not the body


# ---------------------------------------------------------------- hook / pacing
def test_hook_starts_at_once_for_style_2():
    assert L.HOOK_T0 <= 0.1 and choreo.CADENCE <= 2.0 and L.STILL_MAX_2 <= 2.0


def test_hook_check_fails_an_empty_board(tmp_path):
    import subprocess
    from PIL import Image
    bg = tmp_path / "bg.png"
    Image.new("RGB", (L.W, L.H), (30, 52, 42)).save(bg)
    vid = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", str(bg), "-t", "0.2", "-pix_fmt", "yuv420p", str(vid)],
                   check=True)
    scenes = [{"lines": [{"start": 0.05}]}]
    assert L.hook_check(vid, bg, scenes)["severity"] == "fail"
    busy = tmp_path / "busy.png"
    im = Image.new("RGB", (L.W, L.H), (30, 52, 42))
    im.paste((240, 240, 240), (0, 0, L.W // 2, L.H // 3))
    im.save(busy)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", str(busy), "-t", "0.2", "-pix_fmt", "yuv420p", str(vid)],
                   check=True)
    assert L.hook_check(vid, bg, scenes)["severity"] == "ok"
    assert L.hook_check(vid, bg, [{"lines": [{"start": 0.6}]}])["severity"] == "fail"


def test_pose_check_flags_talking_in_a_silent_pose():
    silent = next(p for p in profpose.names() if not profpose.talks(p))
    talk = next(p for p in profpose.new_names() if profpose.talks(p))
    tk = {"t_pose": [talk, talk, silent], "vis": ["a", "rest", "rest"]}
    r = L.pose_check(tk, 3)
    assert r["severity"] == "ok" and talk in r["new_used"]
    tk["vis"][2] = "a"
    assert L.pose_check(tk, 3)["severity"] == "fail"


def test_diagram_text_is_at_least_30_percent_bigger():
    from production import diagram
    assert diagram.TEXT_K >= 1.3 and L.TABLE_K >= 1.3


# ---------------------------------------------------------------- ComfyUI: never a silent photo downgrade
def test_comfy_down_raises_unless_photos_allowed(monkeypatch):
    from production import a2_gen
    monkeypatch.setattr(a2_gen, "ensure_running", lambda log=print, wait=0: (False, "not installed"))
    monkeypatch.setattr(a2_gen, "ALLOW_PHOTOS", False)
    with pytest.raises(a2_gen.ComfyUnavailable):
        a2_gen.require(lambda *a: None, "test cards")
    monkeypatch.setattr(a2_gen, "ALLOW_PHOTOS", True)
    said = []
    assert a2_gen.require(said.append, "test cards") is False and "WARNING" in said[0]
    monkeypatch.setattr(a2_gen, "ensure_running", lambda log=print, wait=0: (True, "already running"))
    assert a2_gen.require(lambda *a: None) is True


# ---------------------------------------------------------------- duo: water, ringing call, CTA
def _voiced(scenes):
    out = {}
    for s in scenes:
        for l in s.get("lines", []):
            for p in duo.voice_parts(l):
                d = 0.6 + 0.08 * len(p["say"].split())
                x = (0.2 * np.sin(np.arange(int(d * 24000)) * 0.07) * (np.arange(int(d * 24000)) % 4800 < 3000)).astype("float32")
                out[duo.vkey(p)] = {"wav": "", "dur": d, "data": x, "sr": 24000}
    return duo.finish_voices(scenes, out)


def _track(*bits):
    talk = {"type": "talk", "words": ["X"], "lines": [{"say": "We start the lesson here."}]}
    sc = {"scenes": [talk] + [x for b in bits for x in (b, dict(talk))]}
    voiced = _voiced(sc["scenes"])
    scenes, total = L.lay_out(sc, voiced)
    nfr = int(round(total * L.FPS))
    tk = L.teacher_track(scenes, voiced, nfr, {})
    return scenes, duo.track(scenes, voiced, {}, nfr, tk), nfr


def test_call_rings_before_any_reveal():
    call = {"type": "duo", "bit": "call", "lines": [
        {"who": "marie", "via": "phone", "say": "Hello! I am at the restaurant, waiting."},
        {"who": "prof", "say": "Ten more minutes, dear."}]}
    scenes, tk, nfr = _track(call)
    s = scenes[1]
    rings = [f for f in range(nfr) if tk["ringing"][f]]
    assert rings and min(rings) / L.FPS < s["lines"][0]["start"]                 # it rings before anyone speaks
    f = int((s["lines"][0]["start"] + 0.3) * L.FPS)
    assert tk["bubble"][f] == 1.0 and tk["reveal"][f] == 0                        # her first line: anonymous caller
    f = int((s["lines"][1]["start"] + 0.5) * L.FPS)
    assert tk["reveal"][f] > 0                                                    # revealed once he answers her


def test_water_is_handed_over():
    visit = {"type": "duo", "bit": "visit", "lines": [
        {"who": "marie", "say": "You have been talking for ages. Here, water."},
        {"who": "prof", "say": "Thank you, dear!"}]}
    scenes, tk, nfr = _track(visit)
    held_by = [tk["glass"][f] for f in range(nfr) if tk["glass"][f]]
    assert held_by, "the glass never appears"
    poses = set(p for p in tk["t_pose"] if p)
    assert "drink_sip" in poses and "drink_raise" in poses                      # he drinks after taking it


def test_cta_pill_paints_on_its_line():
    from PIL import Image
    im = Image.new("RGB", (L.W, L.H), (30, 52, 42))
    L.paint_cta_pill(im, "like", (L.W // 2, L.H // 2), 0.6, 2.0)
    a = np.asarray(im).astype(int)
    assert ((a[..., 0] > 180) & (a[..., 1] < 80)).sum() > 2000                    # a red pill is on screen
    im2 = Image.new("RGB", (L.W, L.H), (30, 52, 42))
    L.paint_cta_pill(im2, "like", (L.W // 2, L.H // 2), 5.0, 2.0)                 # long after the line: gone
    assert (np.asarray(im2) == np.array([30, 52, 42], 'uint8')).all()


def _reachable() -> set:
    import inspect
    got = set(choreo.GENERAL) | set(choreo.SIT)
    for _, poses in choreo.CUES + choreo.REACT_CUES:
        got |= set(poses)
    for pools in (choreo.EMOTION, choreo.REACT, choreo.P_LISTEN):
        for pool in pools.values():
            got |= set(pool)
    from production import diffshort
    src = inspect.getsource(duo) + inspect.getsource(choreo) + inspect.getsource(diffshort)   # diffshort: the Shorts' BOARD_POSE
    return got | {p for p in profpose.names() if f'"{p}"' in src}


# P20 (2026-12-19): turned face, so the front mouth cannot lip-sync them; kept in the library, not picked until a mouth fits
PARKED = {"board_point", "board_present"}


def test_all_64_new_poses_are_wired_into_a_rule():
    """The human (2026-12-08): prove every one of the 64 newer poses can be picked. Each is in a choreo pool / cue or a duo beat."""
    missing = sorted(set(profpose.new_names()) - _reachable() - PARKED)
    assert not missing, missing


def test_story_line_sits_on_the_stool_and_gets_up():
    seq = choreo.prof_line({"say": "Picture it like this. The storm is over."}, {}, 0)
    assert set(seq) <= {"sit", "sit_explain"} and all(profpose.talks(p) for p in seq)
    assert choreo.prof_react({"say": "Picture it like this."}) in ("sit_think", "sit_up")
    assert choreo.prof_react({"say": "Burnout leaves you exhausted."}) == "yawn"
    assert choreo.prof_react({"say": "Go easy on caffeine."}) in ("mug_sip", "mug_hot")


def test_desk_phone_call_and_outro_bow():
    call = {"type": "duo", "bit": "call", "phone": "desk", "lines": [
        {"who": "marie", "via": "phone", "say": "Hello! I am at the restaurant, waiting."},
        {"who": "prof", "say": "Ten more minutes, dear."}]}
    outro = {"type": "duo", "bit": "duo_outro", "lines": [{"who": "both", "say": "See you next class!"}]}
    scenes, tk, nfr = _track(call, outro)
    poses = set(p for p in tk["t_pose"] if p)
    assert {"dphone_3", "dphone_5"} <= poses and not any(p.startswith("mphone") for p in poses)
    assert {"bow_2", "wave_big"} <= poses
    take = {"type": "duo", "bit": "takeover", "lines": [{"who": "marie", "say": "Let me explain this part."},
                                                         {"who": "prof", "say": "Hey, that is my class!"}]}
    _, tk, _ = _track(take)
    assert {"stumble_1", "stumble_2", "run_4"} <= set(p for p in tk["t_pose"] if p)


def test_takeover_comeback_line_is_said_on_stage():
    """Render 2026-12-08: he said 'Hey! That was my best joke!' while still off stage. He storms back in when SHE finishes."""
    take = {"type": "duo", "bit": "takeover", "lines": [{"who": "marie", "say": "Let me explain this part, it is mine now."},
                                                         {"who": "prof", "say": "Hey! That was my best joke!"}]}
    scenes, tk, nfr = _track(take)
    l = scenes[1]["lines"][1]
    frames = range(int((l["start"] + 0.9) * L.FPS), int(l["end"] * L.FPS))
    assert all(tk["t_pose"][f] for f in frames)


def test_ringing_phone_is_drawn_with_nobody_else_on_stage():
    """Render 2026-12-08: the INCOMING CALL card never showed (duo.draw only ran when Marie or her bubble was up)."""
    import inspect
    src = inspect.getsource(L.render_frames)
    assert 'sp["ringing"][f]' in src and 'sp["glass"][f]' in src
    from PIL import Image
    im = Image.new("RGB", (L.W, L.H), (30, 52, 42))
    duo.draw_ringing(im, 1.0, 600, False, 1.0)
    assert (np.asarray(im) != np.array([30, 52, 42], "uint8")).any(-1).sum() > 20000
