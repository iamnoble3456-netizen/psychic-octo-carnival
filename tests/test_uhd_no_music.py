"""2026-12-19 (the human): every video this app makes is 4K, in all niches, and none has background music."""
import inspect
import subprocess

from config import settings as S
from production import bgm, director, niche_a, niche_a1, niche_a2, niche_a2_long, niche_b, shorts, uhd


def test_4k_frame_keeps_the_shape():
    assert uhd.target(1080, 1920) == (2160, 3840)
    assert uhd.target(1920, 1080) == (3840, 2160)
    assert uhd.name_for("x/short.mp4").name == "short_4k.mp4"
    assert uhd.name_for("x/episode.mp4").name == "episode_4k.mp4"
    assert uhd.name_for("x/What's the difference.mp4").name == "What's the difference 4K.mp4"


def test_every_builder_writes_the_4k_copy():
    for mod in (niche_a1, niche_b, niche_a2):
        assert "N.save_4k(folder, meta)" in inspect.getsource(mod.make), mod.__name__
    assert "save_4k(folder, meta)" in inspect.getsource(niche_a.make)
    assert "uhd.upload_copy(final)" in inspect.getsource(director) and "uhd.upload_copy(final)" in inspect.getsource(shorts)
    assert inspect.signature(niche_a2_long.make).parameters["uhd"].default is True


def test_upload_needs_the_4k_copy(tmp_path):
    from publish import youtube
    (tmp_path / "description.txt").write_text("d", encoding="utf-8")
    (tmp_path / "thumbnail.jpg").write_bytes(b"x")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=1080x1920:d=0.2", str(tmp_path / "short.mp4")], check=True)
    errs = youtube.preflight(tmp_path, {"title": "t", "tags": [], "kind": "short"})
    assert any("4K" in e for e in errs)
    uhd.upload_copy(tmp_path / "short.mp4")
    assert uhd.size_of(tmp_path / "short_4k.mp4") == (2160, 3840)
    assert not youtube.preflight(tmp_path, {"title": "t", "tags": [], "kind": "short"})


def test_no_background_music_anywhere(tmp_path):
    assert S.NO_MUSIC is True
    used = bgm.make_bed(3.0, tmp_path / "bed.wav")
    assert used == [] and list(bgm.attributions(used)) == []
    r = subprocess.run(["ffmpeg", "-i", str(tmp_path / "bed.wav"), "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True)
    assert "max_volume: -91" in r.stderr or "max_volume: -inf" in r.stderr


def test_original_music_bed_is_made_here_and_sits_low(tmp_path):
    """2026-12-20: the A/B music version uses a bed made by code (no third-party rights, nothing for Content ID to match)."""
    import numpy as np
    import soundfile as sf
    from production import music_gen
    a = music_gen.render(8.0, "k1")
    assert a.shape == (int(8.0 * music_gen.SR), 2) and np.abs(a).max() <= 0.81
    assert np.array_equal(a, music_gen.render(8.0, "k1"))                     # deterministic per video
    assert not np.array_equal(a, music_gen.render(8.0, "k2"))                 # another video, another bed
    p = music_gen.make_bed(12.0, tmp_path / "bed.wav", "k1")
    x, sr = sf.read(str(p))
    assert sr == 48000 and abs(len(x) / sr - 12.0) < 0.2                 # + the room echo tail
    X = np.abs(np.fft.rfft(x.mean(1))) ** 2
    f = np.fft.rfftfreq(len(x), 1 / sr)
    assert X[(f >= 250) & (f < 1500)].sum() > 3 * X[f < 120].sum()          # chords lead, no boomy bass under speech


def test_tension_score_follows_the_loops():
    """2026-12-20: the music version must command attention: it rises at a planted question, drops then hits at the answer."""
    import numpy as np
    from production import tension_score as T
    scenes = [{"type": "question", "lines": [{"say": "a", "loop": "open:x"}, {"say": "b"}]},
              {"type": "title", "lines": [{"say": "Chapter 1. One."}]},
              {"type": "talk", "lines": [{"say": "c"}, {"say": "d", "loop": "close:x"}]}]
    tl = [{"start": 1.0, "duration": 3.0}, {"start": 4.5, "duration": 3.0}, {"start": 9.0, "duration": 2.0},
          {"start": 12.0, "duration": 3.0}, {"start": 16.0, "duration": 3.0}]
    ev = T.events_from(scenes, tl)
    assert [e["kind"] for e in ev] == ["open", "chapter", "close", "resolve"]
    k = T.tension(int(22 * T.SR), ev)
    at = lambda s: k[int(s * T.SR)]
    assert at(3.9) > at(1.1) + 0.4                     # climbs across the planted question
    assert at(15.5) < 0.1                              # the breath before the answer
    x = T.render(22.0, ev)
    rms = lambda a, b: float(np.sqrt((x[int(a * T.SR):int(b * T.SR)] ** 2).mean()))
    assert rms(15.8, 16.5) > 4 * rms(15.3, 15.6)       # the impact lands after the drop
