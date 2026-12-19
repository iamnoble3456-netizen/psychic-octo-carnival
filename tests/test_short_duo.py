"""2026-12-08: the Shorts get the long videos' teacher (81 poses, blended mouth, poses by the words) and a brief Marie
(production/short_duo.py): a sceptical pop-in over the first myth (a1) or a dry end tag (a, a2) on about one Short in two."""
import numpy as np
import pytest
from PIL import Image

from production import choreo, diffshort as D, profpose, short_duo, teacher


def test_every_pose_draws_in_a_short_at_idles_scale_and_feet():
    """Any of the 81 poses can be drawn; every pose stands where idle stands (no pose shrinks to fit its canvas)."""
    for p in profpose.names():
        sp, sh, (fx, fy) = teacher._v2(p, "rest", False, 1100, 0.0)
        k = 1100 / teacher._idle_ref()[1]
        assert sp.height == round(profpose.img(p).height * k), p
    idle, _, _ = teacher._v2("idle", "rest", False, 1100, 0.0)
    im = Image.new("RGB", (1080, 1920), (30, 60, 45))
    teacher.draw2(im, "idle", "rest", False, 440, 2.0, 1.0, 1.0, 0.0, 1920)
    xs = np.where((np.abs(np.asarray(im).astype(int) - [30, 60, 45]).sum(-1) > 60).any(0))[0]
    assert abs((xs.min() + xs.max()) / 2 - 440) < 60                                    # idle still centred where it was


def test_short_mouth_is_blended():
    assert teacher.SHORT_BLEND
    pose = "explain"
    a = np.asarray(profpose.composed(pose, "a", True)).astype(int)
    raw = np.asarray(profpose.composed(pose, "a", False)).astype(int)
    assert a.shape == raw.shape and (np.abs(a - raw).max(-1) > 30).any()


def _line(text, kind="setup", start=1.0, dur=4.0, pose="explain"):
    return dict(text=text, kind=kind, start=start, end=start + dur, pose=pose)


def test_short_poses_follow_the_words_and_always_lip_sync():
    cur = _line("Three things people get wrong about owls.", kind="hook", pose="shock")
    lt = [cur, _line("Next.", start=6.0)]
    seen = {D.short_pose(cur, lt, cur["start"] + x, "shock", False)[0] for x in np.arange(0, 4.0, 0.1)}
    assert "shock" in seen and len(seen) >= 3                                           # opens on the shock, then moves
    for x in np.arange(0.7, 4.0, 0.1):
        assert profpose.talks(D.short_pose(cur, lt, cur["start"] + x, "shock", False)[0])


def test_pointing_line_keeps_pointing_every_other_beat():
    cur = _line("This one has the longer ears.", kind="fact", pose="point", dur=5.0)
    lt = [cur, _line("Next.", start=7.0)]
    beats = [D.short_pose(cur, lt, cur["start"] + choreo.CADENCE * (b + 0.5), "point", True) for b in range(4)]
    assert beats[0] == ("point", True) and beats[2] == ("point", True) and beats[1][0] != "point"


def test_pause_after_a_line_gets_a_reaction():
    cur = _line("Burnout leaves you exhausted.", dur=2.0)
    lt = [cur, _line("Next.", start=cur["end"] + 1.0)]
    assert D.short_pose(cur, lt, cur["end"] + 0.4, "explain", False)[0] == "yawn"


def test_pop_window_is_two_to_four_seconds():
    for dur in (0.8, 2.5, 6.0):
        t0, t1 = short_duo.pop_window({"start": 5.0, "end": 5.0 + dur, "next": 5.2 + dur})
        assert 2.0 <= t1 - t0 <= 4.0 and t0 > 5.0


def test_pop_is_silent_and_slides():
    plan = [{"kind": "pop", "t0": 1.0, "t1": 3.5}]
    assert short_duo.state(0.9, plan) is None and short_duo.state(3.6, plan) is None
    st = short_duo.state(2.0, plan, "a")
    assert st["vis"] == "rest" and st["slide"] == 1.0 and st["pose"] in short_duo.POP_POSES
    assert short_duo.state(3.0, plan)["pose"] == "facepalm"


def test_tag_she_talks_he_reacts():
    plan = [{"kind": "tag", "t0": 9.5, "t1": 13.0, "say": "Ten points to the professor. Maybe eight.", "say_t0": 10.0, "say_t1": 12.4}]
    st = short_duo.state(10.5, plan, "a")
    assert st["vis"] == "a" and st["pose"] in choreo._marie_talks()
    assert short_duo.prof_reacts(10.2, plan) in choreo.P_LISTEN["caught"]
    assert short_duo.prof_reacts(9.0, plan) is None


def test_tag_rotation_and_one_in_two(monkeypatch, tmp_path):
    monkeypatch.setattr(short_duo, "USED", tmp_path / "used.json")
    got = [short_duo.pick_tag(f"v{i}") for i in range(6)]
    assert len(set(got)) == 6                                                           # no repeat in the recent half
    share = sum(short_duo.want_tag(f"niche_a_2026-12-{d:02d}_{n:02d}") for d in range(1, 29) for n in range(1, 6)) / 140
    assert 0.35 < share < 0.65


def test_marie_drawn_on_the_right_at_his_scale():
    im = Image.new("RGB", (1080, 1920), (30, 60, 45))
    short_duo.draw(im, {"pose": "arms_crossed", "vis": "rest", "slide": 1.0, "age": 1.0}, 1920, 2.0)
    m = (np.abs(np.asarray(im).astype(int) - [30, 60, 45]).sum(-1) > 60)
    ys, xs = np.where(m)
    assert xs.mean() > 700 and ys.min() > 1100                                          # right side, below the captions
    off = Image.new("RGB", (1080, 1920), (30, 60, 45))
    short_duo.draw(off, {"pose": "arms_crossed", "vis": "rest", "slide": 0.0, "age": 0.0}, 1920, 2.0)
    assert (np.abs(np.asarray(off).astype(int) - [30, 60, 45]).sum(-1) > 60).sum() < m.sum() * 0.2   # slid off the edge


def test_niches_ask_for_the_right_marie():
    import inspect
    from production import niche_a, niche_a1, niche_a2
    assert 'marie="pop"' in inspect.getsource(niche_a1) and 'marie="tag"' in inspect.getsource(niche_a)
    assert 'marie=None if ref else "tag"' in inspect.getsource(niche_a2)        # the reference format has no Marie tag
    tl = niche_a1.timeline([{"belief": "b1", "truth": "t1", "proof": "p1", "a": "Owl", "b": "Hawk"}, {"belief": "b2", "truth": "t2", "proof": "p2", "a": "Bat", "b": "Bird"}], "Hook {n}", {})
    assert [x.get("marie") for x in tl if x.get("marie")] == ["pop"]                     # only the first myth


def test_he_steps_aside_for_her_tag():
    """Render 2026-12-08: during the sign-off he stands centred (wave) and her tag overlapped him; her line uses his usual spot."""
    import inspect
    src = inspect.getsource(D.build_v2)
    assert 'who="marie", show="", pose="idle"' in src
    assert D.teacher_x("idle", False) <= D.teacher_x("wave", False) - 80
