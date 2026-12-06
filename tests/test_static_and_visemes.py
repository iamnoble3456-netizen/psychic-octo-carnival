import numpy as np

from production import visemes as V
from qc import static


def test_still_run_finds_a_frozen_stretch_and_passes_changes():
    rng = np.random.default_rng(0)
    base = rng.integers(0, 255, (108, 192), dtype="uint8")
    frozen = np.stack([base] * 20)                                          # 5 s at 4 fps, nothing changes
    lively = np.stack([np.roll(base, 8 * i, axis=1) for i in range(20)])    # something moves every sample
    runs = static.still_runs(np.concatenate([lively, frozen, lively]))
    assert abs(runs[0][1] - 5.0) < 0.3
    assert static.still_runs(lively)[0][1] <= 0.5


def test_sounds_map_to_mouths():
    s = [v for v, _ in V.sounds("map")]
    assert s[0] == "mbp" and "a" in s
    assert [v for v, _ in V.sounds("value")][0] == "fv"
    assert V.sounds("") == ()


def test_frames_follow_words_and_rest_in_silence():
    spans = [("mama", 0.10, 0.50), ("see", 1.00, 1.30)]
    lv = [1.0] * 18 + [0.0] * 12 + [1.0] * 10                                # quiet between the words
    v = V.frames(spans, lv, fps=30)
    assert len(v) == 40
    assert "mbp" in v[3:16] and "a" in v[3:16]
    assert all(x == "rest" for x in v[18:29])
    assert "ee" in v[30:40]


def test_smooth_drops_single_frame_flicker_but_keeps_lip_closures():
    assert V.smooth(["a", "a", "e", "a", "a"]) == ["a"] * 5
    assert V.smooth(["a", "a", "mbp", "a", "a"]) == ["a", "a", "mbp", "a", "a"]


def test_held_stick_ends_on_target_from_both_sides():
    from PIL import Image
    from production import stage as G
    for side, aim in (("L", (1100, 450)), ("L", (1000, 760)), ("L", (1000, 200)), ("R", (800, 500))):
        im = Image.new("RGB", (1920, 1080))
        mirror, cx = side == "R", G.SIDE_CX[side]
        pose, flip = G.best_grip(mirror, cx, aim)
        e = G.draw_grip(im, pose, flip, mirror, cx, 1.0, 0.0, aim, 1.0, 0.0)
        assert abs(e[0] - aim[0]) < 2 and abs(e[1] - aim[1]) < 2, (side, aim, e)
        al = G.to_local(pose, mirror, cx, aim)
        w, res, _ = G.grip_plan(pose, flip, al)
        assert abs(w) <= G.WRIST_MAX and res < 25, (side, aim, w, res)     # the fist lines up with the stick


def test_old_pointing_hand_is_removed_whole_and_the_cuff_stays():
    from production import stage as G, teacher2 as T2
    for pose, tip in (("point", (554, 401)), ("point_up", (510, 225))):
        a = np.array(G._body_nohand_hi(pose))
        x, y = tip
        assert a[y - 6:y + 7, x - 6:x + 7, 3].max() < 30, pose                    # no fingertip left behind
        cx, cy = (round(v) for v in G.ARMS[pose]["cuff"])
        assert a[cy, cx, 3] > 200, pose                                             # the drawn cuff is kept
        full = np.array(T2._pose_img(pose))
        assert (a[..., 3] > 0).sum() > 0.93 * (full[..., 3] > 0).sum()             # only the hand went


def test_polish_inks_the_light_fringe():
    from PIL import Image
    from production import teacher2 as T2
    im = np.zeros((60, 60, 4), "uint8")
    im[10:50, 10:50] = (230, 220, 200, 255)                                         # light shape, no outline
    out = np.array(T2.polish(Image.fromarray(im, "RGBA")))
    assert out[30, 10, :3].mean() < 80 and out[30, 30, :3].mean() > 200              # edge inked, inside untouched
