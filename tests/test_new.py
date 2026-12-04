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
