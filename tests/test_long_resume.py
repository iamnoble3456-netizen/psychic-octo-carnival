"""Long-form renders resume after a power cut (2026-12-09): finished scene chunks are kept, only changed or missing ones re-render."""
from production import niche_a2_long as L


def _spec(n_scenes=4, per=30):
    nfr = n_scenes * per
    return {"scenes": [{"type": "talk", "i": i} for i in range(n_scenes)], "total": nfr / 30, "keys": ["a"],
            "zoom": [1.0] * nfr, "scene_at": [i // per for i in range(nfr)]}, nfr, per


def test_chunk_key_is_stable_and_local():
    spec, nfr, per = _spec()
    k = lambda sp, si: L.chunk_key(sp, si, si * per, (si + 1) * per, nfr, "code")
    assert k(spec, 0) == k(spec, 0)
    far = dict(spec, scenes=[*spec["scenes"][:3], {"type": "talk", "i": 99}])          # a change in scene 3 ...
    assert k(far, 0) == k(spec, 0) and k(far, 3) != k(spec, 3)                           # ... keeps scene 0, re-renders scene 3
    near = dict(spec, scenes=[spec["scenes"][0], {"type": "talk", "i": 99}, *spec["scenes"][2:]])
    assert k(near, 0) != k(spec, 0)                                                      # a neighbour change is not trusted
    zoom = list(spec["zoom"]); zoom[3 * per + 5] = 1.2
    assert k(dict(spec, zoom=zoom), 0) == k(spec, 0) and k(dict(spec, zoom=zoom), 3) != k(spec, 3)
    assert L.chunk_key(spec, 0, 0, per, nfr, "other code") != k(spec, 0)                 # new code: render again


def test_chunk_done_needs_the_file_and_the_same_key(tmp_path):
    c = tmp_path / "c000.mp4"
    assert not L.chunk_done(c, "k")
    c.write_bytes(b"x" * 2000)
    assert not L.chunk_done(c, "k")                                                      # no key file: a chunk from an old build
    c.with_suffix(".key").write_text("k", encoding="utf-8")
    assert L.chunk_done(c, "k") and not L.chunk_done(c, "other")
    c.write_bytes(b"x" * 10)
    assert not L.chunk_done(c, "k")                                                      # a cut-off file is never trusted


def test_resume_dir_finds_the_newest_unfinished_render(tmp_path, monkeypatch):
    monkeypatch.setattr(L, "BASE", tmp_path)
    assert L.resume_dir("love") is None
    old = tmp_path / "2026-12-01" / "love" / "chunks"; old.mkdir(parents=True); (old / "c000.key").write_text("k")
    new = tmp_path / "2026-12-05" / "love" / "chunks"; new.mkdir(parents=True); (new / "c000.key").write_text("k")
    assert L.resume_dir("love") == new.parent
    (tmp_path / "voice" / "love" / "chunks").mkdir(parents=True)                         # not a date folder
    (tmp_path / "voice" / "love" / "chunks" / "c000.key").write_text("k")
    assert L.resume_dir("love") == new.parent
    (new.parent / "video.mp4").write_bytes(b"done")                                      # finished: start fresh, never overwrite it
    assert L.resume_dir("love") is None                                                  # and the older half-done folder stays alone
    assert L.resume_dir("other") is None
