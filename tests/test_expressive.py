import json

import numpy as np
import soundfile as sf

from commentary import expressive as X


def test_emotions_and_tags():
    assert X.params("excited")[0] > X.params("calm")[0] and X.params("nope") == X.DEFAULT
    assert X.text_for({"say": "Hi.", "act": "[sigh]"}) == "[sigh] Hi."
    assert X.text_for({"say": "Hi.", "act": "[dance]"}) == "Hi."
    lines = [{"say": "word " * 70 + "."}, {"say": "a.", "act": "[laugh]"}, {"say": "b.", "act": "[laugh]"}]
    assert any("at most one per 30 s" in b for b in X.validate_tags(lines))
    assert X.validate_tags([{"say": "x.", "act": "[dance]"}]) and X.validate_tags([{"say": "x.", "emotion": "angry"}])


def _wav(p, secs=1.0):
    sf.write(str(p), (0.2 * np.sin(np.arange(int(24000 * secs)) * 0.05)).astype("float32"), 24000)


def test_reroll_then_kokoro_fallback_and_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(X, "available", lambda: True)
    monkeypatch.setattr(X, "reference", lambda: tmp_path / "ref.wav")
    batches = []

    def fake_batch(jobs, out_dir, log=print):
        batches.append([j["id"] for j in jobs])
        out_dir.mkdir(parents=True, exist_ok=True)
        for j in jobs:
            _wav(out_dir / f"{j['id']}.wav")
        return {"done": [j["id"] for j in jobs], "failed": {}}
    monkeypatch.setattr(X, "run_batch", fake_batch)
    monkeypatch.setattr(X, "heard_ok", lambda text, wav: "good" in text)      # the 'bad' line never comes out clean
    from commentary import voice
    monkeypatch.setattr(voice, "synth", lambda text, out, speed=None: _wav(out))
    lines = [{"say": "A good line.", "emotion": "warm"}, {"say": "A bad line.", "emotion": "calm"}]
    r = X.synth_lines(lines, tmp_path / "v", log=lambda *a: None)
    assert r["A good line."]["engine"] == "chatterbox" and r["A bad line."]["engine"] == "kokoro"
    assert len(batches) == X.TRIES and len(batches[0]) == 2 and len(batches[1]) == 1     # only the failing line is re-rolled
    batches.clear()
    r2 = X.synth_lines(lines, tmp_path / "v", log=lambda *a: None)                         # cached: no new takes
    assert not batches and r2 == r


def test_trim_silence(tmp_path):
    x = np.concatenate([np.zeros(24000), 0.3 * np.ones(12000), np.zeros(24000)]).astype("float32")
    sf.write(str(tmp_path / "a.wav"), x, 24000)
    X.trim_silence(tmp_path / "a.wav", tmp_path / "b.wav")
    assert sf.info(str(tmp_path / "b.wav")).duration < 1.0


def test_pace_slows_fast_takes_only(tmp_path):
    p = tmp_path / "a.wav"
    _wav(p, 2.0)
    assert X.pace(p, "one two three four five six seven eight nine ten") < 1.0          # 10 words in 2 s = 300 wpm
    assert sf.info(str(p)).duration > 2.4
    q = tmp_path / "b.wav"
    _wav(q, 4.0)
    assert X.pace(q, "one two three four five six") == 1.0                              # 90 wpm: untouched


def test_ear_check_forgives_digits_and_homophones_but_not_missing_words():
    assert X.heard_miss("Between fifty and seventy-five percent of cases affect males.", "between 50 and 75% of cases affect males.") == 0
    assert X.heard_miss("Bonn also links them to different roots.", "Bond also links them to different routes.") == 0
    assert X.heard_miss("Bonn also links them to different roots.", "also them to") > 0.4
    assert X.heard_miss("A cat sat.", "A hat sat.") > 0                          # short words must match exactly
