import subprocess

from production import frame_review as fr


def _clip(path, spec):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", spec, "-t", "5", "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def test_still_opening_is_flagged_and_sheets_are_written(tmp_path):
    v = _clip(tmp_path / "still.mp4", "color=c=green:s=320x180:r=30")
    info = fr.review(v, tmp_path / "out")
    assert info["hook_motion"] < fr.HOOK_MOTION_MIN
    assert any(w.startswith("hook:") for w in info["warnings"])
    assert any("without a cut" in w for w in info["warnings"])
    for s in info["sheets"]:
        assert (tmp_path / "out" / s.split("\\")[-1].split("/")[-1]).exists()


def test_moving_opening_passes_the_hook_check(tmp_path):
    v = _clip(tmp_path / "move.mp4", "testsrc2=s=320x180:r=30")
    info = fr.review(v, tmp_path / "out")
    assert info["hook_motion"] >= fr.HOOK_MOTION_MIN
    assert not any(w.startswith("hook:") for w in info["warnings"])


def test_long_gaps():
    assert fr.long_gaps([2.0, 3.0], 10.0, 4.0) == [(3.0, 10.0)]
    assert fr.long_gaps([], 3.0, 4.0) == []
