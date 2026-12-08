import numpy as np

from production import eyes


def test_blink_track_timing():
    tr = eyes.blink_track(30 * 60, 30, seed=3)
    starts = [i for i in range(1, len(tr)) if tr[i] > 0 and tr[i - 1] == 0]
    gaps = np.diff(starts) / 30
    assert 10 <= len(starts) <= 30                         # a blink every 2.5-5 s (plus some doubles) in a minute
    assert gaps.min() >= 0.15 and gaps.max() <= 5.1
    assert set(tr) <= {0.0, 0.5, 1.0}
    assert eyes.blink_track(100, 30, seed=3) == eyes.blink_track(100, 30, seed=3)


def test_lids_only_touch_the_eyes_and_skip_shut_eyes():
    for ch in ("prof", "marie"):
        assert eyes.lid(ch, "idle", 0.0) is None
        lay = eyes.lid(ch, "idle", 1.0)
        a = np.asarray(lay.getchannel("A"))
        ys, xs = np.nonzero(a > 10)
        H = eyes._img(ch, "idle").height
        assert len(ys) > 200 and ys.max() < 0.4 * H        # in the head, nowhere else
        (b0, _), (b1, _) = eyes.find(ch, "idle")
        assert b0[2] < b1[0]                                 # two eyes, left then right
    for ch, shut in eyes.NO_BLINK.items():
        for pose in list(shut)[:5]:
            assert eyes.lid(ch, pose, 1.0) is None


def test_nod_track_dips_on_long_words_only():
    from production import niche_a2_long as L
    scenes = [{"lines": [{"say": "a b", "start": 1.0}]}]
    from production import duo
    spans = {duo.vkey(scenes[0]["lines"][0]): [("hi", 0.0, 0.2), ("psychopath", 0.5, 1.0)]}
    prof, marie = L.nod_track(scenes, spans, 120)
    assert max(prof[30:44]) == 0.0                         # "hi" (short): no nod
    assert 0 < max(prof[45:56]) <= L.NOD_PX                # "psychopath" at 1.5 s: a dip
    assert max(marie) == 0.0


def test_cap_hot_track_lights_the_word_being_said():
    from production import duo, niche_a2_long as L
    l = {"say": "envy wants what you have", "start": 1.0, "pieces": ["envy wants", "what you have"]}
    scenes = [{"lines": [l]}]
    spans = {duo.vkey(l): [("envy", 0.0, 0.3), ("wants", 0.3, 0.6), ("what", 0.7, 0.9), ("you", 0.9, 1.0), ("have", 1.0, 1.3)]}
    cap = [""] * 90
    for f in range(30, 90):
        cap[f] = "envy wants" if f < 30 + 21 else "what you have"
    hot = L.cap_hot_track(scenes, spans, cap, 90)
    assert hot[31][0] == 0 and hot[41][0] == 1          # envy, then wants
    assert hot[52][0] == 0 and hot[62][0] == 2          # what (first of the 2nd piece), then have
    assert hot[10] == (-1, 0.0)


def test_caption_draws_with_a_hot_word():
    from PIL import Image
    from production import niche_a2_long as L
    a, b = Image.new("RGB", (1920, 1080)), Image.new("RGB", (1920, 1080))
    L.caption(a, "envy wants what you have", True, ())
    L.caption(b, "envy wants what you have", True, (), hot=1, hot_age=0.05)
    assert a.tobytes() != b.tobytes()


def test_captions_hot_and_in_piece():
    from production import captions as C
    sp = [("a", 0.0, 0.2), ("b", 0.2, 0.4), ("c", 0.5, 0.7)]
    assert C.hot(sp, 3, -0.1) == (-1, 0.0)
    assert C.hot(sp, 3, 0.3) == (1, 0.2)
    assert C.hot(sp, 3, 1.2) == (-1, 0.0)                  # a pause after the last word
    assert C.hot(sp, 5, 0.6)[0] == 4                        # Whisper heard fewer words: stretched over the script
    assert C.in_piece(3, 1, ["one two", "three four five"]) == 1
    assert C.in_piece(0, 1, ["one two", "three four five"]) == -1
