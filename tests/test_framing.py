from production import framing as F


def _lines():
    return [dict(start=0.3, duration=1.5, kind="setup"), dict(start=4.0, duration=1.5, kind="reaction"),
            dict(start=8.0, duration=1.4, kind="closing")]


def test_edit_cuts_dead_time_and_retimes():
    prof = {"times": [i / 4 for i in range(1, 50)], "level": [0.2] * 49, "focus": (0.5, 0.5)}
    p = F.edit_plan(_lines(), 12.0, prof)
    assert p["dur"] < 12.0 and p["saved"] > 3
    starts = [l["start"] for l in p["lines"]]
    assert starts == sorted(starts) and starts[0] < 0.5
    # lines never overlap after retiming
    for a, b in zip(p["lines"], p["lines"][1:]):
        assert a["start"] + a["duration"] < b["start"]
    # a punchline keeps a longer beat than a normal gap
    g_norm = p["lines"][1]["start"] - (p["lines"][0]["start"] + 1.5)
    g_close = p["lines"][2]["start"] - (p["lines"][1]["start"] + 1.5)
    assert g_close > g_norm


def test_event_and_motion_protect_gaps():
    busy = {"times": [i / 4 for i in range(1, 50)], "level": [1.0 if (i % 8) else 20.0 for i in range(49)], "focus": (0.5, 0.5)}
    p = F.edit_plan(_lines(), 12.0, busy)
    assert len(p["keep"]) <= 2                      # nothing quiet in the middle: only lead-in/tail trimmed
    quiet = {"times": [i / 4 for i in range(1, 50)], "level": [0.1] * 49, "focus": (0.5, 0.5)}
    p2 = F.edit_plan(_lines(), 12.0, quiet, events=[2.9])   # event in the first gap keeps it
    assert p2["dur"] > F.edit_plan(_lines(), 12.0, quiet)["dur"]


def test_cuts_changes_framing_and_map_time():
    p = F.edit_plan(_lines(), 12.0, {"times": [i / 4 for i in range(1, 50)], "level": [0.1] * 49, "focus": (0.5, 0.5)})
    parts = F.split_for_cuts(p["keep"], [l["start"] for l in p["lines"]])
    assert len(parts) >= 3
    assert len({F.zoom_for(i) for i in range(len(parts))}) > 2
    assert F.map_time(p["keep"], 4.1) is not None and F.map_time(p["keep"], 3.0) is None


def test_boxes_and_crops():
    assert F.box_for(1920, 1080, 1080, 1920) == (1080, 1350)     # landscape in a Short: a 4:5 picture, not a letterbox sliver
    assert F.box_for(1920, 1080, 1920, 1080) == (1920, 1080)
    assert F.box_for(1080, 1920, 1080, 1920) == (1080, 1920)
    cw, ch, x, y = F.crop_rect(1920, 1080, 1080, 1350, 1.5, 0.95, 0.5)
    assert ch > cw and x + cw <= 1920 and x >= 0 and cw < 1080
