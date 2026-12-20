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
