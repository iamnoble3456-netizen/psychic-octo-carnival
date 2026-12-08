import numpy as np
import pytest

from production import teacher2, visemes


def test_mapping_is_one_to_one_over_all_nine_mouths():
    assert sorted(visemes.RHUBARB_MAP) == list("ABCDEFGHX")
    assert len(set(visemes.RHUBARB_MAP.values())) == 9
    assert set(visemes.RHUBARB_MAP.values()) == set(teacher2.VISEMES)


def test_marie_draws_every_mouth_and_fv_shows_upper_teeth():
    from production import rig
    for v in teacher2.VISEMES:
        if v != "rest":
            assert rig.draw(v, 80).getbbox()
    a = np.asarray(rig.draw("fv", 80)); teeth = (a[..., :3].min(axis=2) > 235) & (a[..., 3] > 200)
    assert teeth.sum() > 40                  # the teeth are visible, not lost under the lip line


def test_frames_use_ready_cues_instead_of_word_spans():
    cues = [(0.0, 0.2, "mbp"), (0.2, 0.5, "a"), (0.5, 1.0, "fv")]
    out = visemes.frames([], [1.0] * 30, 30, segs=cues)
    assert out[1] == "mbp" and out[10] == "a" and out[25] == "fv"


@pytest.mark.skipif(not visemes.have_rhubarb(), reason="Rhubarb not installed (tools/rhubarb)")
def test_rhubarb_reads_a_recording_and_caches(tmp_path):
    sr = 16000
    t = np.arange(int(sr * 1.2)) / sr
    data = 0.3 * np.sin(2 * np.pi * 220 * t) * (t > 0.3) * (t < 0.9)
    cache = tmp_path / "c.json"
    seg = visemes.rhubarb_segments(data, sr, "ah", cache=cache)
    assert seg and cache.exists()
    assert all(v in teacher2.VISEMES for _, _, v in seg)
    assert visemes.rhubarb_segments(None, sr, cache=cache) == seg
