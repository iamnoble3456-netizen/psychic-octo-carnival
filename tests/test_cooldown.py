from production import cooldown


def _used(*videos):
    return {"pairs": sorted({k for _, ks in videos for k in ks}), "videos": [{"date": d, "no": i + 1, "pairs": ks} for i, (d, ks) in enumerate(videos)]}


def test_a_row_is_blocked_until_the_cooldown_has_passed():
    u = _used(("2026-01-01", ["a|b", "c|d"]))
    assert cooldown.COOLDOWN_DAYS == 182
    assert cooldown.blocked(u, "2026-01-02") == {"a|b", "c|d"}
    assert cooldown.blocked(u, "2026-07-01") == {"a|b", "c|d"}                     # 181 days: still out
    assert cooldown.blocked(u, "2026-07-02") == set()                              # 182 days: back


def test_the_latest_use_counts():
    u = _used(("2026-01-01", ["a|b"]), ("2026-06-01", ["a|b"]))
    assert "a|b" in cooldown.blocked(u, "2026-08-01")


def test_a_used_row_with_no_dated_video_never_comes_back_early():
    assert cooldown.blocked({"pairs": ["old|row"], "videos": []}, "2030-01-01") == {"old|row"}


def test_rows_that_shared_a_video_are_never_put_together_again():
    u = _used(("2026-01-01", ["a|b", "c|d", "e|f"]))
    part = cooldown.partners(u)
    assert part["a|b"] == {"c|d", "e|f"}
    assert cooldown.clash("a|b", ["c|d"], part) and not cooldown.clash("a|b", ["g|h"], part)
    assert not cooldown.clash("new|row", ["a|b"], part)


def test_a2_choose_skips_old_partners():
    from production import niche_a2 as A
    rows = [dict(x=f"w{i}x", y=f"w{i}y", char_x=f"c{i}x", char_y=f"c{i}y") for i in range(4)]
    keys = [A.pair_key(r) for r in rows]
    part = cooldown.partners(_used(("2026-01-01", [keys[0], keys[1]])))
    chosen, rest = A.choose(rows, 2, part)
    assert [A.pair_key(r) for r in chosen] == [keys[0], keys[2]]                    # rows 0 and 1 met before: row 1 waits
    assert keys[1] in [A.pair_key(r) for r in rest]


def test_the_niches_use_the_cooldown_not_the_used_list():
    from pathlib import Path
    src = {n: (Path(__file__).resolve().parents[1] / "production" / f"{n}.py").read_text(encoding="utf-8") for n in ("niche_a", "niche_a1", "niche_a2")}
    for n, s in src.items():
        assert "cooldown.blocked(" in s and "cooldown.partners(" in s, n
        assert 'not in used["pairs"] and not validate' not in s, n                     # the old never-again filter is gone
