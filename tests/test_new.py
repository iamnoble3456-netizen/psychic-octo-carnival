"""Tests for scheduler caps, audio integrity of concat, QC voice checks, Whisper-back WER, music license filter, shorts plan."""
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from audio import jamendo
from production import director
from publish import queue
from qc import ears, inspector

CONF = {
    "long": {"days": ["Tue", "Fri"], "time": "18:00"},
    "short": {"times": ["12:30"], "max_per_day": 2},
    "caps": {"max_long_per_day": 1, "max_uploads_per_day": 3, "min_gap_hours_same_kind": 6,
             "clip_reuse_days": 30, "min_lead_hours": 24, "horizon_days": 28},
}
TZ = timezone.utc


def dt(y, m, d, h=12, mi=30):
    return datetime(y, m, d, h, mi, tzinfo=TZ)


# ---------- scheduler ----------
def test_one_long_per_day_and_gap():
    ex = [{"kind": "episode", "dt": dt(2026, 12, 8, 18, 0), "clips": [1]}]
    assert "max_long_per_day" in queue.violations(ex, "episode", dt(2026, 12, 8, 20, 0), [2], CONF)


def test_short_daily_cap_and_gap():
    ex = [{"kind": "short", "dt": dt(2026, 12, 9), "clips": [1]}]
    assert "min_gap_same_kind" in queue.violations(ex, "short", dt(2026, 12, 9, 14, 0), [2], CONF)


def test_clip_reuse_blocked_within_30_days():
    ex = [{"kind": "short", "dt": dt(2026, 12, 1), "clips": [5, 6]}]
    assert "clip_reuse" in queue.violations(ex, "short", dt(2026, 12, 20), [6, 7], CONF)
    assert "clip_reuse" not in queue.violations(ex, "short", dt(2027, 1, 20), [6, 7], CONF)


def test_short_not_before_source_episode():
    ex = [{"kind": "episode", "dt": dt(2026, 12, 11, 18, 0), "clips": [9]}]
    assert "before_source_episode" in queue.violations(ex, "short", dt(2026, 12, 10), [9], CONF)


def test_plan_never_exceeds_caps_over_many_posts():
    now = dt(2026, 12, 3, 9, 0)
    pend = [{"id": i, "kind": "short", "clips": [i]} for i in range(1, 40)]
    pend += [{"id": 100 + i, "kind": "episode", "clips": [200 + i]} for i in range(5)]
    res = queue.plan([], pend, now, CONF)
    placed = [(p, d) for p, d, _ in res if d]
    by_day = {}
    for pid, d in placed:
        by_day.setdefault(d.date(), []).append(pid)
    assert all(len(v) <= CONF["caps"]["max_uploads_per_day"] for v in by_day.values())
    assert all(d >= now + timedelta(hours=24) for _, d in placed)       # lead time respected
    assert all(d <= now + timedelta(days=29) for _, d in placed)        # inside horizon


# ---------- music license policy ----------
@pytest.mark.parametrize("url,ok", [
    ("http://creativecommons.org/licenses/by/3.0/", "cc-by"),
    ("http://creativecommons.org/publicdomain/zero/1.0/", "cc0"),
    ("http://creativecommons.org/licenses/by-nc-nd/3.0/", None),
    ("http://creativecommons.org/licenses/by-sa/4.0/", None),
    ("http://creativecommons.org/licenses/by-nc/3.0/", None),
    ("", None),
])
def test_jamendo_license_filter(url, ok):
    assert jamendo._license_ok(url) == ok


# ---------- Whisper-back WER ----------
def test_wer_basics():
    assert ears._wer(["this", "goat"], ["this", "goat"]) == 0
    assert ears._wer(["this", "goat", "knows"], ["this", "boat", "knows"]) == pytest.approx(1 / 3)
    assert ears._wer(["a", "b"], []) == 1.0


def test_miss_ignores_neighbour_words_but_catches_missing():
    assert ears._miss(["that's", "the", "show"], ["that's", "the", "show", "if", "you"]) == 0
    assert ears._miss(["that's", "the", "show"], ["if", "you"]) == 1.0
    assert ears._miss(["a", "b", "c", "d"], ["a", "x", "c", "d"]) == 0.25


# ---------- audio integrity of concat (regression: 60 s silent blocks) ----------
def _tone_clip(path: Path, secs: float, freq: int):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=blue:s=320x180:d={secs}",
                    "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={secs}", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", str(path)], check=True)


def test_concat_keeps_audio_everywhere(tmp_path):
    files = []
    for i, (secs, f) in enumerate([(2.0, 440), (3.0, 660), (2.5, 880)]):
        p = tmp_path / f"c{i}.mp4"
        _tone_clip(p, secs, f)
        files.append(p)
    out = tmp_path / "raw.mp4"
    director.concat(files, out)
    err = inspector._ff(["-i", str(out), "-vn", "-af", "silencedetect=n=-50dB:d=0.3", "-f", "null", "-"])
    assert "silence_start" not in err                       # audio present end to end
    total = director._dur(out)
    assert total == pytest.approx(7.5, abs=0.2)


def test_voice_quiet_flags_buried_line(tmp_path, monkeypatch):
    vols = iter([-18.0, -18.5, -17.5, -27.0])
    monkeypatch.setattr(inspector, "slot_volume", lambda *a, **k: next(vols))
    tl = [{"start": i, "duration": 1.0, "text": f"line {i}"} for i in range(4)]
    issues = inspector.voice_slots(Path("x.mp4"), tl)
    assert [i["check"] for i in issues] == ["voice_quiet"]


# ---------- SFX placement ----------
def test_sfx_resolve_rules():
    from production import sfx
    cat = {"boing": {"file": "config/sfx.json"}}      # any existing file stands in for the audio
    lines = [{"start": 1.0, "duration": 1.5}]
    cues = [{"name": "boing", "t": 1.8}, {"name": "boing", "t": 4.0}, {"name": "boing", "t": 4.5},
            {"name": "nope", "t": 5.0}, {"name": "boing", "t": 99}]
    good, problems = sfx.resolve(cues, 8.0, lines, cat)
    assert [c["t"] for c in good] == [4.0]
    assert len(problems) == 4


def test_sfx_is_mixed_into_render(tmp_path):
    from production import render
    src = tmp_path / "src.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=blue:s=320x180:d=4", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", str(src)], check=True)
    wav = tmp_path / "r" / "line0.wav"
    wav.parent.mkdir()
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", "0.5", str(wav)], check=True)
    sfx_f = tmp_path / "beep.wav"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=800:duration=0.6", str(sfx_f)], check=True)
    out = render.render_segment(str(src), 0, 4, [{"start": 0.2, "duration": 0.5, "text": "hi"}], wav.parent, "wide",
                                sfx=[{"name": "beep", "t": 2.0, "file": str(sfx_f), "gain_db": -8}])
    def vol(a, b):
        e = inspector._ff(["-ss", str(a), "-t", str(b - a), "-i", str(out), "-vn", "-af", "volumedetect", "-f", "null", "-"])
        return float(e.split("max_volume:")[1].split("dB")[0])
    assert vol(2.0, 2.5) > -30          # the effect is audible at its cue
    assert vol(3.2, 3.9) < -60          # and silent elsewhere


# ---------- guard: seal detects drift, backup contains code ----------
def test_seal_detects_change_and_backup_has_code(tmp_path, monkeypatch):
    import tools_guard
    root = tmp_path
    (root / "config").mkdir()
    (root / "production").mkdir()
    f = root / "production" / "x.py"
    f.write_text("a=1", encoding="utf-8")
    monkeypatch.setattr(tools_guard, "ROOT", root)
    monkeypatch.setattr(tools_guard, "SEAL", root / "config" / "protected.sha256")
    assert tools_guard.seal() == 1
    assert tools_guard.drift() == ([], [], [])
    f.write_text("a=2", encoding="utf-8")
    assert tools_guard.drift()[0] == ["production/x.py"]
    z = tools_guard.backup(keep=2)
    import zipfile
    assert "production/x.py" in zipfile.ZipFile(z).namelist()


# ---------- growth levels + evaluation ----------
LEVELS = {"1": {"name": "Steady", "short_times": ["12:30"], "long_days": ["Tue", "Fri"]},
          "2": {"name": "Scale", "short_times": ["12:30", "18:30"], "long_days": ["Tue", "Fri"]},
          "3": {"name": "Max", "short_times": ["12:30", "18:30"], "long_days": ["Tue", "Fri", "Sun"]}}


@pytest.mark.parametrize("lvl", [1, 2, 3])
def test_every_level_respects_hard_caps(lvl):
    conf = dict(CONF, level=lvl, levels=LEVELS)
    conf = queue.resolve_level(conf)
    now = dt(2026, 12, 3, 9, 0)
    pend = [{"id": i, "kind": "short", "clips": [i]} for i in range(1, 60)]
    pend += [{"id": 100 + i, "kind": "episode", "clips": [500 + i]} for i in range(12)]
    placed = [(p, d) for p, d, _ in queue.plan([], pend, now, conf) if d]
    by_day = {}
    for pid, d in placed:
        by_day.setdefault(d.date(), []).append(pid)
    assert all(len(v) <= 3 for v in by_day.values())
    assert all(sum(p >= 100 for p in v) <= 1 for v in by_day.values())
    assert all(sum(p < 100 for p in v) <= 2 for v in by_day.values())


def test_level_changes_times_not_caps():
    c1 = queue.resolve_level(dict(CONF, level=1, levels=LEVELS))
    c3 = queue.resolve_level(dict(CONF, level=3, levels=LEVELS))
    assert c1["short"]["times"] == ["12:30"] and c3["short"]["times"] == ["12:30", "18:30"]
    assert c3["long"]["days"] == ["Tue", "Fri", "Sun"]
    assert c1["caps"] == c3["caps"]


def _posts(now, pct, views_w1=100, views_w2=100, likes=0.05, comments=0.004, n=4):
    out = []
    for wk, v in ((1, views_w1), (0, views_w2)):
        for i in range(n):
            out.append({"kind": "short", "published": now - timedelta(days=3.5 + 7 * wk, hours=i), "views": v + i,
                        "likes": int((v + i) * likes), "comments": int((v + i) * comments), "avg_view_pct": pct, "subs_gained": 2})
    return out


def test_growth_promote_hold_demote_and_guards():
    from publish import growth
    now = dt(2026, 12, 20, 12, 0)
    good = _posts(now, 80)
    for i in (0, 1, -1, -2):                                       # 2 outliers per week so >=30 % beat the median 1.5x
        good[i]["views"] = 900
        good[i]["likes"], good[i]["comments"] = 45, 4
    assert growth.evaluate(good, 1, 20, now)["recommendation"] == "promote"
    assert growth.evaluate(good, 3, 20, now)["recommendation"] == "hold"           # already at max level
    assert growth.evaluate(_posts(now, 55), 1, 20, now)["recommendation"] == "hold"
    bad = _posts(now, 40, views_w1=200, views_w2=80)
    assert growth.evaluate(bad, 2, 20, now)["recommendation"] == "demote"
    assert growth.evaluate(bad, 1, 20, now)["recommendation"] == "hold"            # cannot go below level 1
    assert growth.evaluate(good[:3], 1, 20, now)["recommendation"] == "insufficient_data"
    assert growth.evaluate(good, 2, 3, now)["recommendation"] == "demote"          # supply guard overrides engagement
    nodata = [dict(p, avg_view_pct=None) for p in good]
    assert growth.evaluate(nodata, 1, 20, now)["recommendation"] == "hold"


def test_runway_and_tags():
    from publish import growth
    conf = queue.resolve_level(dict(CONF, level=1, levels=LEVELS))
    assert growth.runway_days(conf, 14, 4, 0) == 14            # 14 Shorts at 1/day, 4 episodes at 2/week -> Shorts run out first
    assert growth.runway_days(conf, 14, 0, 0) == 0             # no episode left -> 0 days
    t = growth.tag("Goat wants the high leaves. You want shortcuts.", "short", 12)
    assert t["animal"] == "goat" and t["style"] == "roast"


def test_fit_description_stays_under_youtube_limit():
    from production import packaging
    chapters = "\n".join(f"{i}:00 Round {i} - " + "A very long animal description here " * 3 for i in range(45))
    credits = "\n".join(f"- Video by Person{i} on Pexels (https://www.pexels.com/video/some-long-slug-{i}/)" for i in range(43))
    body = f"intro\n\nChapters:\n{chapters}\n\nClip credits:\n{credits}\n\nMusic credits:\n- \"Song\" by Artist (CC-BY)\n\nPinned comment: hi"
    out = packaging.fit_description(body)
    assert len(out.encode()) <= 4900
    assert "Music credits:" in out and "CC-BY" in out        # attribution is never dropped
    assert "0:00 Round 0" in out and "44:00 Round 44" in out  # every chapter timestamp survives


def test_new_episodes_skip_clips_already_posted(tmp_path, monkeypatch):
    import json as _j
    import sqlite3
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE posts(kind TEXT, clip_ids TEXT, state TEXT)")
    c.executemany("INSERT INTO posts VALUES(?,?,?)", [("episode", _j.dumps([1, 2]), "SCHEDULED"), ("episode", _j.dumps([3]), "FAILED"),
                                                      ("short", _j.dumps([9]), "POSTED")])
    assert director.used_in_posts(c, "episode") == {1, 2}          # FAILED posts do not block reuse
    assert director.used_in_posts(c, "short") == {9}


# ---------------- novelty guard, bumper + music rotation ----------------
def _posts_db(rows):
    import json as _j
    import sqlite3
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE posts(id INTEGER PRIMARY KEY, kind TEXT, folder TEXT, title TEXT, clip_ids TEXT, state TEXT, scheduled_at TEXT)")
    for i, (kind, folder, title, clips, state) in enumerate(rows, 1):
        c.execute("INSERT INTO posts VALUES(?,?,?,?,?,?,NULL)", (i, kind, folder, title, _j.dumps(clips), state))
    return c


def test_used_in_posts_any_kind():
    c = _posts_db([("episode", "e1", "t", [1, 2], "SCHEDULED"), ("short", "s1", "t", [9], "POSTED"), ("short", "s2", "t", [5], "FAILED")])
    assert director.used_in_posts(c, "any") == {1, 2, 9}


def test_novelty_blocks_clip_reuse_across_kinds(tmp_path):
    from production import novelty
    c = _posts_db([("episode", str(tmp_path / "e1"), "Ep one", [1, 2, 3], "POSTED")])
    res = novelty.check(c, [3, 4], ["fresh line here today"], folder=str(tmp_path / "s_new"), window_days=30)
    assert res["fail"] and "[3]" in res["fail"][0]
    assert not novelty.check(c, [4, 5], ["fresh line here today"], folder=str(tmp_path / "s_new"), window_days=30)["fail"]
    # a video never conflicts with itself
    assert not novelty.check(c, [3], [], folder=str(tmp_path / "e1"), window_days=30)["fail"]


def test_novelty_flags_repeated_lines_and_hook(tmp_path):
    import json as _j
    from production import novelty
    f = tmp_path / "e1"
    f.mkdir()
    (f / "lines.json").write_text(_j.dumps({"lines": ["This goat knows your secret.", "Subscribe, or the goat tells everyone."]}))
    c = _posts_db([("episode", str(f), "Ep one", [1], "POSTED")])
    res = novelty.check(c, [], ["This goat knows your secret."], hook="This goat knows your secret.", folder="other", window_days=30)
    assert res["fail"] and "hook identical" in res["fail"][0]
    w = novelty.check(c, [], ["Honestly, subscribe, or the goat tells everyone."], folder="other", window_days=30)["warn"]
    assert w                                    # a 4-word run is shared with an earlier video
    assert not novelty.check(c, [], ["Totally different words appear here."], folder="other", window_days=30)["warn"]


def test_bumper_rotation_never_repeats_before_pool_exhausted():
    from production import bumpers
    hist, seen = [], []
    for _ in range(8):
        i = bumpers.order_by_recency(8, hist)[0]
        seen.append(i)
        hist.append(i)
    assert sorted(seen) == list(range(8))
    # after a full cycle the least recently used comes back first
    assert bumpers.order_by_recency(8, hist)[0] == seen[0]


def test_bumper_pool_valid():
    from production import bumpers
    for n in bumpers.KINDS:
        p = bumpers.pool(n)
        assert len(p) >= 5
        texts = [v["lines"][0]["text"] for v in p]
        assert len(set(texts)) == len(texts)          # every variant opens differently


def test_music_rotation_changes_opening_track():
    from production import bgm
    ts = [(Path(f"t{i}.mp3"), 100.0) for i in range(5)]
    first = bgm.order_tracks(ts, [])[0][0].name
    second = bgm.order_tracks(ts, [first])[0][0].name
    assert first != second
    assert bgm.order_tracks(ts, ["t0.mp3", "t1.mp3", "t2.mp3", "t3.mp3", "t4.mp3"])[0][0].name == "t0.mp3"


# ---------------- formats, sourcing, trending ----------------
def _cand(i, score):
    return {"row": {"id": i}, "score": score, "cat": "x", "dur": 5, "summary": "s"}


def test_ranking_order_counts_down_to_winner():
    from production import formats
    fmt = formats.load("ranking")
    out = formats.order([_cand(1, 9), _cand(2, 3), _cand(3, 6)], fmt, {}, lambda c: c)
    assert [x["row"]["id"] for x in out] == [2, 3, 1]                      # worst first, best last
    out = formats.order([_cand(1, 9), _cand(2, 3)], fmt, {"ranking": {"scores": {"1": 1}}}, lambda c: c)
    assert [x["row"]["id"] for x in out] == [1, 2]                         # the brief's own score wins


def test_cards_and_audio_policy():
    from production import formats
    assert formats.card_text("rank", 0, 3, 4.5) == "#3  4.5/10" and formats.card_text("rank", 2, 3) == "#1"
    cards = formats.make_cards("rank", [5.0, 12.0], [4.0, 9.0], [3, 8])
    assert [c["text"] for c in cards] == ["#2  3/10", "#1  8/10"] and cards[0]["dur"] == 3.5
    assert formats.make_cards("none", [1.0], [3.0], [5]) == []
    a = formats.audio_policy({"audio": {"music": "none"}}, formats.load("ranking"))
    assert a["original"] == "keep" and a["music_gain"] == 0
    assert formats.audio_policy({}, formats.load("roast"))["original"] == "duck"        # default untouched
    with pytest.raises(SystemExit):
        formats.audio_policy({"audio": {"music": "loud"}}, formats.load("roast"))


def test_source_prefilter_and_query_plan():
    from ingestion import queries
    assert queries.ok_meta(12, 1080, "a-goat-on-a-hill")[0]
    assert not queries.ok_meta(3, 1080, "goat")[0]                            # too short
    assert not queries.ok_meta(12, 720, "goat")[0]                            # low resolution
    assert not queries.ok_meta(12, 1080, "a-woman-feeding-a-goat")[0]         # people
    assert queries.ok_meta(12, 1080, "a-german-goat")[0]                      # 'man' inside a word is fine
    assert queries.species_of("pexels cute rabbit 123") == "rabbit"
    plan = queries.plan_queries(["pexels goat funny 1"] * 5 + ["pexels duck x 2"], {("fox", "funny")}, k=3)
    assert plan[0][0].split()[0] != "goat" and not any(q.startswith("fox funny") for q, _ in plan)


def test_yield_by_source():
    import sqlite3
    from ingestion import queries
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE ingest_log(id INTEGER PRIMARY KEY, ts REAL, source TEXT, query TEXT, page INTEGER, found INTEGER, new INTEGER, verified INTEGER, held INTEGER)")
    queries.log(c, "pexels", "fox funny", 1, 4, 4, 4, 0)
    queries.log(c, "youtube", "fox funny", 1, 2, 2, 0, 2)
    y = {r["source"]: r for r in queries.yield_by_source(c)}
    assert y["pexels"]["verified_share"] == 1.0 and y["youtube"]["verified_share"] == 0.0
    assert ("fox", "funny") in queries.done_pairs(c)


def test_trending_helpers():
    from datetime import datetime, timezone
    from ingestion import trending
    assert trending.iso_seconds("PT1M5S") == 65 and trending.iso_seconds("PT45S") == 45
    age, per_day = trending.velocity(1000, "2026-12-01T00:00:00Z", datetime(2026, 12, 3, tzinfo=timezone.utc))
    assert round(age) == 2 and round(per_day) == 500


def test_keep_audio_mode_keeps_original_sound_louder(tmp_path):
    from production import render
    src = tmp_path / "src.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=blue:s=320x180:d=4", "-f", "lavfi", "-i",
                    "sine=frequency=440:duration=4", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(src)], check=True)
    rd = tmp_path / "r"
    rd.mkdir()
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=200:duration=0.8", "-ar", "24000", str(rd / "line0.wav")], check=True)
    lines = [{"start": 0.2, "duration": 0.8, "text": "hi"}]
    duck = render.render_segment(str(src), 0, 4, lines, rd, "wide")
    keep = render.render_segment(str(src), 0, 4, lines, rd, "wide", audio="keep")
    assert keep.name.endswith("_keep.mp4") and keep != duck and duck.exists()
    def mean(p):
        e = inspector._ff(["-ss", "2.0", "-t", "1.5", "-i", str(p), "-vn", "-af", "volumedetect", "-f", "null", "-"])
        return float(e.split("mean_volume:")[1].split("dB")[0])
    assert mean(keep) > mean(duck) + 4          # the clip's own sound stays clearly audible


def test_india_ban_and_raw_filter():
    from ingestion import trending as t
    assert t.is_indian("Funny bhai video") and t.is_indian("x", country="IN") and t.is_indian("नमस्ते")
    assert t.is_indian("clip", lang="hi") and t.is_indian("Delhi street fail") and t.is_indian("x", channel="Desi Vines")
    assert not t.is_indian("Raccoon breaks into a kitchen", "caught on security camera", ["funny"], "Local News 4", "US", "en")
    assert "IN" not in t.REGIONS
    assert t.looks_edited("POV: your boss 💀 #funny #fyp") and not t.looks_edited("Doorbell camera catches a delivery mishap")
