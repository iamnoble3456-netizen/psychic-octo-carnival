import numpy as np

from production import duo, niche_a2_long as L, sfx_cues as X


def test_words_pick_the_sound_that_fits():
    assert X.match("Your heart is racing and your mind will not stop")[0] == "heartbeat"
    assert X.match("The clock is moving far too fast")[0] == "clock"
    assert X.match("you are typing faster than ever")[0] == "typing"
    assert X.match("A spider in the bath")[0] == "scuttle"
    assert X.match("Stress is a response to a cause") is None


def test_every_sound_is_short_clean_and_loud_enough():
    for name in X.NAMES:
        x = X.sound(name, 24000)
        assert x.dtype == np.float32 and 0.2 < len(x) / 24000 <= 3.1, name
        assert 0.9 < np.abs(x).max() <= 1.0 and np.isfinite(x).all(), name
        assert abs(x[-1]) < 0.05, f"{name} must fade out"


def test_cues_land_on_the_word_and_keep_their_distance():
    lines = [{"say": "Fine words here.", "start": 0.0},
             {"say": "Then your heart is racing.", "start": 10.0},
             {"say": "Your heart is racing again.", "start": 14.0},          # too soon after the last cue
             {"say": "Calm now.", "start": 20.0, "sfx": "bell"},              # forced by the script
             {"say": "My heart is racing.", "start": 22.0, "sfx": ""}]        # switched off by the script
    spans = {duo.vkey(lines[1]): [("Then", 0.0, 0.2), ("your", 0.3, 0.4), ("heart", 0.5, 0.8), ("is", 0.9, 1.0)]}
    cues = X.plan([{"type": "talk", "lines": lines}], spans, duo.vkey)
    assert [c["sound"] for c in cues] == ["heartbeat", "bell"]
    assert cues[0]["t"] == 10.5                                                # starts on "heart", the matched word
    assert X.plan([{"type": "outro", "lines": [{"say": "Write your answer", "start": 0.0}]}], {}, duo.vkey) == []


def test_style_two_only_for_new_scripts():
    old = L.apply_style(L.load_script("dark-traits"))
    assert L.style(old) == 1 and all("pace" not in l for s in old["scenes"] for l in s.get("lines", []))
    new = L.apply_style(L.load_script("anxiety-stress"))
    outro = [l for s in new["scenes"] if s["type"] == "outro" for l in s["lines"]]
    assert L.style(new) == 2 and outro and all(l["pace"] == L.OUTRO_PACE for l in outro)
    assert duo.vkey({"say": "Hi"}) == "Hi" and duo.vkey({"say": "Hi", "pace": 1.12}) == "Hi|pace1.12"


def test_faster_take_is_shorter_same_pitch():
    sr = 24000
    t = np.arange(sr * 2) / sr
    x = (0.5 * np.sin(2 * np.pi * 220 * t)).astype("float32")
    y = duo.tempo(x, sr, 1.12)
    assert abs(len(y) / len(x) - 1 / 1.12) < 0.02
    f = np.fft.rfftfreq(len(y), 1 / sr)[np.argmax(np.abs(np.fft.rfft(y)))]
    assert abs(f - 220) < 3
    v = duo.finish_voices([{"type": "outro", "lines": [{"say": "Bye", "pace": 1.12}]}], {"Bye": {"wav": "a.wav", "dur": 2.0, "data": x, "sr": sr}})
    assert v["Bye|pace1.12"]["derived"] and v["Bye|pace1.12"]["dur"] < 1.8 and v["Bye"]["dur"] == 2.0
