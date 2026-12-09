from production import framing as F


def _lines():
    return [dict(start=0.3, duration=1.5, kind="setup"), dict(start=4.0, duration=1.5, kind="reaction"),
            dict(start=8.0, duration=1.4, kind="closing")]


def test_edit_cuts_dead_time_and_retimes():
    prof = {"times": [i / 4 for i in range(1, 50)], "level": [0.2] * 49, "focus": (0.5, 0.5)}
    p = F.edit_plan(_lines(), 12.0, prof)
    assert p["dur"] < 12.0 and p["saved"] > 3
    starts = [l["start"] for l in p["lines"]]
    assert starts == sorted(starts) and starts[0] < 0.5
    # lines never overlap after retiming
    for a, b in zip(p["lines"], p["lines"][1:]):
        assert a["start"] + a["duration"] < b["start"]
    # a punchline keeps a longer beat than a normal gap
    g_norm = p["lines"][1]["start"] - (p["lines"][0]["start"] + 1.5)
    g_close = p["lines"][2]["start"] - (p["lines"][1]["start"] + 1.5)
    assert g_close > g_norm


def test_event_and_motion_protect_gaps():
    busy = {"times": [i / 4 for i in range(1, 50)], "level": [1.0 if (i % 8) else 20.0 for i in range(49)], "focus": (0.5, 0.5)}
    p = F.edit_plan(_lines(), 12.0, busy)
    assert len(p["keep"]) <= 2                      # nothing quiet in the middle: only lead-in/tail trimmed
    quiet = {"times": [i / 4 for i in range(1, 50)], "level": [0.1] * 49, "focus": (0.5, 0.5)}
    p2 = F.edit_plan(_lines(), 12.0, quiet, events=[2.9])   # event in the first gap keeps it
    assert p2["dur"] > F.edit_plan(_lines(), 12.0, quiet)["dur"]


def test_cuts_changes_framing_and_map_time():
    p = F.edit_plan(_lines(), 12.0, {"times": [i / 4 for i in range(1, 50)], "level": [0.1] * 49, "focus": (0.5, 0.5)})
    parts = F.split_for_cuts(p["keep"], [l["start"] for l in p["lines"]])
    assert len(parts) >= 3
    assert len({F.zoom_for(i) for i in range(len(parts))}) > 2
    assert F.map_time(p["keep"], 4.1) is not None and F.map_time(p["keep"], 3.0) is None


def test_boxes_and_crops():
    assert F.box_for(1920, 1080, 1080, 1920) == (1080, 1350)     # landscape in a Short: a 4:5 picture, not a letterbox sliver
    assert F.box_for(1920, 1080, 1920, 1080) == (1920, 1080)
    assert F.box_for(1080, 1920, 1080, 1920) == (1080, 1920)
    cw, ch, x, y = F.crop_rect(1920, 1080, 1080, 1350, 1.5, 0.95, 0.5)
    assert ch > cw and x + cw <= 1920 and x >= 0 and cw < 1080


def test_diffshort_structure():
    from production import diffshort as D
    p = dict(a="Alligator", b="Crocodile", fact_a="Alligators have a wide, rounded snout.", fact_b="While crocodiles have a narrow, pointed snout.")
    s = D.sentences(p)
    assert [x["text"] for x in s][:3] == ["This is an alligator.", "This is a crocodile.", "So what's the difference?"]
    assert s[0]["show"] == "a" and all(x["show"] == "ab" for x in s[1:])
    parts = D.chunks(p["fact_b"])
    assert all(len(x.split()) <= 5 for x in parts) and " ".join(parts) == p["fact_b"]
    assert abs(sum(D.chunk_times(parts, 3.0)) - 3.0) < 1e-6


def test_diffshort_v2_timeline_and_easing():
    from production import diffshort as D
    pairs = [dict(a="Frog", b="Toad", fact_a="Frogs are smooth.", fact_b="While toads are bumpy.", joke="One is moist.")]
    tl = D.timeline_v2(pairs, "Stop mixing these up.")
    assert [x["kind"] for x in tl] == ["hook", "setup", "setup", "setup", "fact", "fact", "joke"]
    assert abs(D.ease_out_back(0)) < 1e-9 and abs(D.ease_out_back(1) - 1) < 1e-9 and D.ease_out_back(0.7) > 1.0   # overshoots: a visible pop


# ---- teacher host: lip-sync, poses, outro
def test_mouth_states_follow_loudness_with_hysteresis():
    from production import teacher as T
    st = T.mouth_states([0.0, 0.3, 0.9, 0.5, 0.45, 0.1, 0.0])
    assert st[0] == "closed" and st[2] == "open"
    assert st[3] == "open" and st[4] == "open"      # 0.5 and 0.45 stay open (above open_off) instead of flickering
    assert st[-1] == "closed"
    assert set(st) <= set(T.MOUTHS)


def test_levels_silence_is_closed_and_speech_opens():
    import numpy as np
    from production import teacher as T
    sr = 24000
    tone = (np.sin(np.arange(sr) * 0.3) * np.r_[np.zeros(sr // 2), np.ones(sr - sr // 2)]).astype("float32")
    st = T.mouth_states(T.levels(tone, sr, 30))
    assert st[2] == "closed" and st[-3] == "open"


def test_pose_for_maps_beats():
    from production import teacher as T
    assert T.pose_for("hook", "shrug") == ("shock", False)
    assert T.pose_for("joke", "shrug") == ("shock", False)
    assert T.pose_for("setup", "left") == ("point", True)
    assert T.pose_for("setup", "right") == ("point", False)
    assert T.pose_for("setup", "shrug") == ("shrug", False)
    assert T.pose_for("outro", "wave") == ("wave", False)
    assert set(T.POSES) == {"idle", "point", "shrug", "explain", "shock", "wave"}


def test_identity_art_is_cut_and_transparent():
    from production import identity, teacher as T
    from config import settings as S
    for pose in T.POSES:
        for m in ("closed", "open"):
            assert (S.ROOT / "assets" / "teacher" / f"{pose}_{m}.png").exists(), (pose, m)
    sp = T.sprite("point", "open", True, 300)
    assert sp.mode == "RGBA" and sp.height == 300 and sp.getpixel((2, 2))[3] == 0     # background keyed out
    assert T.sprite("idle", "half", False, 200).size == T.sprite("idle", "open", False, 200).size
    bg = identity.Image.open(S.ROOT / "assets" / "classroom_bg.png")
    assert bg.size == (1080, 1920)
    assert T.bell_image(10, 120).width == T.bell_image(10, 120).height


def test_outro_is_last_one_line_no_silent_bell_no_begging():
    from production import diffshort as D
    pairs = [dict(a="Frog", b="Toad", fact_a="x.", fact_b="y.", joke="z.")] * 2
    tl = D.timeline_v2(pairs, "Hook.", outro=True)
    assert tl[-1]["kind"] == "outro" and tl[-2]["kind"] == "joke"                  # 2026-12-09: one sign-off line, the bell rings under it
    assert "present" in tl[-1]["text"].lower() and "subscribe" not in tl[-1]["text"].lower()
    assert all(s["kind"] not in ("bell", "outro") for s in D.timeline_v2(pairs, "Hook."))


def test_school_bell_registered():
    import json
    from config import settings as S
    cat = json.loads((S.ROOT / "config" / "sfx.json").read_text(encoding="utf-8"))
    assert "school_bell" in cat


# ---- series fixes: right-hand pointing, chibi outro, captions, placeholder slot
def test_teacher_walks_toward_the_card_he_points_at():
    from production import diffshort as D, teacher as T
    left = D.teacher_x(*T.pose_for("setup", "left"))
    right = D.teacher_x(*T.pose_for("setup", "right"))
    assert T.pose_for("setup", "right") == ("point", False) and T.pose_for("setup", "left") == ("point", True)
    assert right > D.teacher_x("idle", False) > left - 100 and right - left > 200
    assert D.teacher_x("wave", False) == 540


def test_outro_keeps_the_waving_pose_after_the_bell():
    from production import diffshort as D, teacher as T
    pairs = [dict(a="Frog", b="Toad", fact_a="x.", fact_b="y.", joke="z.")]
    tl = D.timeline_v2(pairs, "Hook.", outro=True)
    outro = [s for s in tl if s["kind"] == "outro"]
    assert len(outro) == 1 and all(T.pose_for("outro", s["pose"]) == ("wave", False) for s in outro)


def test_custom_sign_off_fills_names_count_and_icons():
    from production import diffshort as D
    cta = {"title": "PICK ONE!", "keys": ["pick"], "lines": [["{a} or {b}? Comment it. Out of {n}.", "comment"]]}
    pairs = [dict(a="Frog", b="Toad", fact_a="x.", fact_b="y.", joke="z."), dict(a="Wolf", b="Coyote", fact_a="x.", fact_b="y.", joke="z.")]
    tail = D.timeline_v2(pairs, "Hook.", outro=True, cta=cta)[-1:]
    assert [s["icon"] for s in tail] == ["comment"] and tail[0]["title"] == "PICK ONE!" and tail[0]["oi"] == 1
    assert tail[0]["text"] == "Wolf or Coyote? Comment it. Out of two."          # names of the last pair, count of the pairs kept
    assert D.timeline_v2(pairs[:1], "Hook.", outro=True, cta=cta)[-1]["text"] == "Frog or Toad? Comment it. Out of one."
    default = D.timeline_v2(pairs, "Hook.", outro=True)                             # no cta given = the classic sign-off
    assert [s["text"] for s in default[-1:]] == [t for t, _ in D.OUTRO] and default[-1]["icon"] == "comment"


def test_sign_off_seconds_counts_from_the_first_sign_off_item():
    from production import diffshort as D
    lt = [dict(kind="hook", start=0.0), dict(kind="joke", start=10.0), dict(kind="outro", start=20.0)]
    assert D.sign_off_sec(lt, 23.1) == 3.1 and D.sign_off_sec(lt[:2], 23.1) == 0.0
    assert D.CTA_MAX_SEC <= 5.0


def test_sign_off_pills_render_for_every_icon(tmp_path):
    from PIL import Image
    from production import diffshort as D, teacher
    teacher.prerender()

    def job(icon, age, kind="outro"):
        return dict(t=40 + age, tx=540, walk=1.0, lvl=0.0, brand="B", a="Wolf", b="Coyote", a_img="x", b_img="x", slot_t0={}, both=False, kind=kind,
                    caption="Comment which pair fooled you.", chunk_t0=40.0, pose="wave", mirror=False, progress=0.5, focus=None, prev_focus=None,
                    item_t0=40.0, oi=1, mouth="closed", title="PICK ONE!", icon=icon, keys=[], cta_names=["Wolf"], out=str(tmp_path / f"{icon}_{age}.jpg"))

    def count(im, rgb, box=(0, 700, 1080, 840), tol=24):
        import numpy as np
        px = np.asarray(im.crop(box).convert("RGB")).astype(int)
        return int((np.abs(px - np.array(rgb)).max(axis=2) <= tol).sum())

    frames = {i: Image.open(D.render_frame_v2(job(i, 1.0))) for i in D.CTA_ICONS}
    assert count(frames["subscribe"], D.RED) > 6000 and count(frames["comment"], D.YELLOW) > 6000      # the pills are really on the board
    assert count(frames["comment"], D.RED) < 500 and count(frames["subscribe"], D.YELLOW) < 500
    assert len({frames[i].tobytes() for i in frames}) == len(frames)                                  # each icon draws something different
    pop = Image.open(D.render_frame_v2(job("subscribe", 0.05)))
    assert count(pop, D.RED) < count(frames["subscribe"], D.RED)                                      # it pops in, it does not just appear
    assert D._pill_layer("SUBSCRIBE", D.RED, "white", -16).width == D._pill_layer("SUBSCRIBE", D.RED, "white", 16).width   # the bell swings inside a fixed slot


def test_captions_two_lines_no_orphans():
    from production import diffshort as D
    texts = ["Hare: ready on day one. Rabbit: still figuring it out.", "One is moist. One is crusty. Choose your fighter.",
             "Subscribe, and come back tomorrow, or it's detention for everyone.", "While crocodiles have a narrow, pointed snout.",
             "You've mixed these up. Stop.", "Either way, do not pet them.", "Goat has opinions. Sheep just follows."]
    for t in texts:
        sizes = D.HOOK_SIZES if t.startswith("You've") else D.CAP_SIZES
        parts, times = D.caption_plan(t, 3.0, sizes)
        assert abs(sum(times) - 3.0) < 1e-6 and " ".join(parts).split() == t.split()
        for p in parts:
            size, lines = D.layout(p, sizes)
            assert 1 <= len(lines) <= 2
            assert all(D._tw(ln, size) <= D.CAP_W for ln in lines)
            if len(lines) == 2:                                     # no lone word on a line, no line ending on a weak word
                assert all(len(ln.split()) >= 2 for ln in lines), lines
                assert lines[0].split()[-1].strip(".,").upper() not in D._WEAK_END, lines
    assert D.caption_plan("One.", 1.0)[0] == ["One."]


def test_short_beats_are_not_split_rapid_fire():
    from production import diffshort as D
    parts, times = D.caption_plan("This is an alligator.", 1.5)
    assert parts == ["This is an alligator."]
    parts, times = D.caption_plan("Hare: ready on day one. Rabbit: still figuring it out.", 3.4)
    assert all(t >= 1.0 for t in times)


def test_placeholder_frame():
    from production import diffshort as D
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (500, 400), "black")
    D._dashed_round_rect(ImageDraw.Draw(im), (20, 20, 480, 380))
    assert im.getbbox() is not None and im.getpixel((250, 200)) == (0, 0, 0)


# ---- character rig: mouth patch, motion, upscaler gate
def test_mouth_patch_changes_nothing_outside_the_box():
    import json
    import numpy as np
    from PIL import Image
    from production import identity as I, teacher as T
    rig = json.loads((I.OUT / "teacher" / "rig.json").read_text(encoding="utf-8"))
    for pose in T.POSES:
        c = np.asarray(T._load(pose, "closed")).astype(int)
        o = np.asarray(T._load(pose, "open")).astype(int)
        x0, y0, x1, y1 = [v * I.SCALE for v in rig[pose]["box"]]
        reach = int(3 * 2.5 * I.SCALE) + 2                       # the seam is feathered, so allow its blur radius around the box
        diff = np.abs(c - o).sum(-1) > 0
        ys, xs = np.nonzero(diff)
        assert len(ys), f"{pose}: open mouth is identical to closed"
        assert ys.min() >= y0 - reach and ys.max() <= y1 + reach, pose
        assert xs.min() >= x0 - reach and xs.max() <= x1 + reach, pose
        assert not diff[: max(y0 - reach, 0)].any() and not diff[:, : max(x0 - reach, 0)].any(), pose


def test_mouth_box_covers_the_open_jaw():
    import numpy as np
    from production import identity as I
    closed = np.zeros((288, 304, 4), "uint8")
    opened = closed.copy()
    opened[..., 3] = 255
    opened[135:152, 140:180, :3] = (150, 40, 80)                  # dark red cavity reaching row 151
    x0, y0, x1, y1 = I.mouth_box(closed, opened)
    assert y1 >= 151 + 8 and y1 >= 156 and x0 <= 130 and x1 >= 190   # the jaw line below the cavity stays inside the patch
    out = I.patch_mouth(closed, opened, (x0, y0, x1, y1), feather=2.0)
    assert (out[: y0 - 10] == closed[: y0 - 10]).all() and (out[y1 + 10:] == closed[y1 + 10:]).all()
    assert (out[140:150, 150:170] == opened[140:150, 150:170]).all()   # inside the box the open mouth shows fully


def test_teacher_motion_entrance_punch_hop_and_bob():
    from production import teacher as T
    s0, dy0 = T.motion(0.0, 5.0, 0.0, 0.0, "idle")
    assert 0.98 < s0 < 1.02 and abs(dy0) < 1                    # 2026-12-09: already standing on frame 0 (no grow-in)
    s1, dy1 = T.motion(T.ENTRANCE_SEC + 1.0, 5.0, 0.0, 0.0, "idle")
    assert 0.98 < s1 < 1.02 and abs(dy1) < 1                    # settles on the full size
    t = T.ENTRANCE_SEC + 1.0
    punch, _ = T.motion(t, 0.0, 0.0, 0.0, "idle")
    shock, _ = T.motion(t, 0.0, 0.0, 0.0, "shock")
    calm, _ = T.motion(t, 1.0, 0.0, 0.0, "idle")
    assert punch > calm * 1.04 and shock > punch               # a pose change lands with a punch, bigger on shock
    _, still = T.motion(t, 1.0, 0.0, 0.0, "point")
    _, hop = T.motion(t, 1.0, 0.5, 0.0, "point")
    _, loud = T.motion(t, 1.0, 0.0, 1.0, "point")
    assert hop < still - 15 and loud < still                   # hops mid-walk, lifts on loud syllables


def test_no_chibi_pose_anywhere():
    from production import diffshort as D, identity as I, teacher as T
    assert "chibi" not in T.POSES and not hasattr(I, "build_chibi")
    assert not list((I.OUT / "teacher").glob("chibi*")) and "chibi" not in set(D.OUTRO)


def test_upscaler_model_is_checksum_gated(tmp_path, monkeypatch):
    from production import upscaler as U
    fake = tmp_path / "model.onnx"
    monkeypatch.setattr(U, "MODEL", fake)
    assert U.model_ok() is False                               # missing
    fake.write_bytes(b"not a model")
    assert U.model_ok() is False                               # wrong size / hash: never loaded


def test_despeckle_repairs_a_dot_on_the_white_collar_only():
    import numpy as np
    from production import identity as I
    t = np.full((560, 400, 4), 255, "uint8")
    t[480:483, 200:203, :3] = (130, 130, 130)                    # stray grey dot on flat white
    t[490:493, 300:303, :3] = (250, 250, 250)
    t[:, 330:, :3] = (150, 100, 70); t[500:503, 350:353, :3] = (20, 20, 20)   # dark dot on a brown (non-white) area
    out = I.despeckle(t, (100, 127, 380, 540))
    assert out[481, 201, :3].min() > 240                         # the dot is gone
    assert out[501, 351, :3].max() < 40                          # patterned / non-white areas are left alone


# ---- card focus, zoom, loudness
def test_focus_weights_enlarge_the_card_being_discussed():
    from production import diffshort as D
    assert D.focus_of({"kind": "fact", "pose": "left"}) == "a" and D.focus_of({"kind": "fact", "pose": "right"}) == "b"
    assert D.focus_of({"kind": "setup", "pose": "left"}) is None and D.focus_of({"kind": "joke", "pose": "shrug"}) is None
    w0 = D.focus_weights("a", None, 0.0); w1 = D.focus_weights("a", None, 1.0)
    assert w0["a"] == 0 and w1["a"] == 1 and w1["b"] == 0 and w1["cap"] == 1
    sw = D.focus_weights("b", "a", 0.1)                                   # A shrinks while B grows, the caption stays down
    assert 0 < sw["a"] < 1 and 0 < sw["b"] < 1 and sw["cap"] == 1
    end = D.focus_weights(None, "b", 1.0)
    assert end["a"] == end["b"] == end["cap"] == 0


def test_photo_zoom_crops_in_and_keeps_size(tmp_path):
    from PIL import Image
    from production import diffshort as D
    src = tmp_path / "p.jpg"
    im = Image.new("RGB", (800, 600), (0, 0, 0)); im.paste((255, 255, 255), (300, 200, 500, 400)); im.save(src)
    a, _ = D._rounded_photo(str(src), 400, 300, zoom=1.0)
    b, _ = D._rounded_photo(str(src), 400, 300, zoom=1.5)
    assert a.size == b.size == (400, 300)
    white = lambda x: int((x.convert("L").point(lambda v: 255 if v > 200 else 0)).getbbox()[2] - (x.convert("L").point(lambda v: 255 if v > 200 else 0)).getbbox()[0])
    assert white(b) > white(a)                                            # pushed in: the centre grows


def test_loudness_parse_and_chain():
    from production import loudness as L
    txt = """Integrated loudness:
  I:         -17.2 LUFS
  Threshold: -27.3 LUFS

True peak:
  Peak:        -2.6 dBFS
"""
    assert L.parse_ebur128(txt) == {"lufs": -17.2, "peak": -2.6}
    c = L.chain(8.0, -2.0)
    assert "volume=8.00dB" in c and "alimiter=limit=0.794" in c and c.index("acompressor") < c.index("volume") < c.index("alimiter")
    import pytest
    with pytest.raises(ValueError):
        L.parse_ebur128("nothing")


def test_loudness_fit_reaches_target(tmp_path):
    import subprocess
    from production import loudness as L
    f = tmp_path / "t.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=64x64:d=4", "-f", "lavfi", "-i", "sine=f=300:d=4",
                    "-af", "volume=-24dB", "-shortest", "-c:v", "libx264", "-c:a", "aac", str(f)], check=True)
    before = L.measure(f)
    out = L.fit(f)
    after = L.measure(f)
    assert before["lufs"] < -20 and abs(after["lufs"] - L.TARGET) <= 1.0 and after["peak"] <= -1.0 and out["lufs"] == after["lufs"]
    assert not list(tmp_path.glob("*.pre.mp4")) and not list(tmp_path.glob("*.fit.mp4"))


def test_teacher_is_already_standing_on_frame_0():
    from production import teacher as T
    scale, dy = T.motion(0.0, 0.0, 1.0, 0.0, "idle")                                 # 2026-12-09: no grow-in, no rise from below
    assert abs(scale - 1.0) < 0.02 and abs(dy) < 1.0
