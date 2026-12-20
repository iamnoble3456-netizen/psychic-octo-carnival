import json
import random
from pathlib import Path

import pytest

from production import niche_a as N, niches


def _pair(**kw):
    p = dict(a="Frog", b="Toad", fact_a="Frogs have smooth, wet skin.", fact_b="While toads have dry, bumpy skin.", joke="One is moist. One is crusty.")
    p.update(kw)
    return p


def test_niche_a_is_registered_and_builder_loads():
    cfg = niches.load("a")
    assert cfg["key"] == "a" and cfg["pairs_per_video"] == 3 and cfg["max_sec"] <= 58 and len(cfg["hooks"]) >= 8 and len(cfg["ctas"]) >= 8
    assert niches.builder("a") is N and callable(N.make)
    assert niches.load("A")["key"] == "a"
    with pytest.raises(SystemExit):
        niches.load("zzz")


def test_every_bank_pair_is_valid_and_unique():
    b = N.bank()
    assert len(b) >= 234
    assert all(N.validate_pair(p) == [] for p in b), {p["a"]: N.validate_pair(p) for p in b if N.validate_pair(p)}
    keys = [N.pair_key(p) for p in b]
    assert len(set(keys)) == len(keys)


def test_validate_pair_rejects_bad_copy():
    assert N.validate_pair(_pair()) == []
    assert N.validate_pair(_pair(b="frog"))                                       # same animal
    assert N.validate_pair(_pair(fact_b="Toads have dry, bumpy skin."))           # no 'While ' contrast beat
    assert N.validate_pair(_pair(fact_a="Frogs have smooth, wet skin and they love to sit on lily pads all day long forever."))   # too long
    assert N.validate_pair(_pair(joke="Toads are stupid."))                       # off-brand word
    assert N.validate_pair(_pair(joke="No end punctuation"))
    assert N.validate_pair({"a": "x"})                                            # missing keys


def test_pick_pairs_skips_used_and_never_repeats_an_animal():
    pool = [_pair(), _pair(a="Rabbit", b="Hare", fact_a="Rabbits are small and born blind.", fact_b="While hares are bigger and born ready to run.", joke="Hares showed up ready."),
            _pair(a="Leopard", b="Cheetah", fact_a="Leopards have rosette-shaped spots.", fact_b="While cheetahs have solid spots.", joke="Cheetah runs."),
            _pair(a="Toad", b="Newt", fact_a="Toads have dry skin.", fact_b="While newts have smooth skin.", joke="Toads are fine.")]
    used = {"pairs": [N.pair_key(pool[1])], "photos": [], "hooks": [], "videos": []}
    got = N.pick_pairs(pool, used, 3, random.Random(1))
    keys = [N.pair_key(p) for p in got]
    assert N.pair_key(pool[1]) not in keys
    names = [x for p in got for x in (N.slug(p["a"]), N.slug(p["b"]))]
    assert len(names) == len(set(names)) and len(got) == 2                       # frog/toad and toad/newt cannot both be picked


def test_hook_rotation_avoids_recent_hooks():
    hooks = [f"Hook number {i}." for i in range(10)]
    used = {"pairs": [], "photos": [], "hooks": hooks[:5], "videos": []}
    for seed in range(20):
        assert N.pick_hook(hooks, used, random.Random(seed)) in hooks[5:]


def test_title_fits_youtube_limit():
    pairs = [dict(a="Bactrian camel", b="Dromedary"), dict(a="Hedgehog", b="Porcupine"), dict(a="Alligator", b="Crocodile")]
    t = N.make_title(pairs)
    assert len(t) <= 100 and t.startswith("What's the difference?") and t.endswith("| STOP SCROLLING")


def test_photo_ranking_drops_people_other_animal_and_used_photos():
    c = lambda i, alt, w=1200: dict(id=str(i), alt=alt, photographer="x", url="u", src="s", w=w)
    cands = [c(1, "A man holding a hare"), c(2, "Two rabbits in grass"), c(3, "A brown hare running in a field"), c(4, ""), c(5, "A hare resting", 500),
             c(6, "Hare sitting on a hill")]
    got = N.rank_candidates(cands, "Hare", "Rabbit", {"6"})
    assert [x["id"] for x in got] == ["3", "4"]                                  # captioned hare first, then uncaptioned; the rest are dropped


def test_vision_check_verdicts(monkeypatch, tmp_path):
    from PIL import Image
    img = tmp_path / "a.jpg"
    Image.new("RGB", (800, 600), "green").save(img)
    from review import watcher
    def run(ans):
        monkeypatch.setattr(watcher, "ask", lambda *a, **k: ans)
        return N.vision_check(img, "frog", "toad", "smooth skin", "bumpy skin")
    good = run({"is_subject": True, "subject_size": "large", "trait_visible": True, "text_or_watermark": False, "person_visible": False, "closer_match": "1"})
    assert good == {"checked": True, "ok": True, "verified": True, "trait_visible": True, "size": "large", "count": None, "view": None, "framing": None, "why": "model saw the trait"}
    assert run({"is_subject": True, "subject_size": "large", "text_or_watermark": False, "person_visible": False, "closer_match": "unclear"})["verified"] is False
    assert run({"is_subject": True, "subject_size": "large", "text_or_watermark": False, "person_visible": False, "closer_match": "2"})["ok"] is False   # shows the other animal's trait
    assert run({"is_subject": True, "subject_size": "small", "text_or_watermark": False, "person_visible": False, "closer_match": "1"})["ok"] is False   # tiny in the frame
    assert run({"is_subject": False, "text_or_watermark": False, "person_visible": False, "closer_match": "1"})["ok"] is False
    assert run({"is_subject": True, "subject_size": "large", "text_or_watermark": True, "person_visible": False, "closer_match": "1"})["ok"] is False
    assert run({"is_subject": True, "subject_size": "large", "text_or_watermark": False, "person_visible": True, "closer_match": "1"})["ok"] is False
    def boom(*a, **k): raise RuntimeError("ollama down")
    monkeypatch.setattr(watcher, "ask", boom)
    r = N.vision_check(img, "frog", "toad", "a", "b")
    assert r["ok"] and not r["verified"] and not r["checked"]                    # unavailable: accepted but flagged for a human eyeball


def test_make_builds_n_videos_marks_used_and_never_queues(monkeypatch, tmp_path):
    from production import uhd
    monkeypatch.setattr(uhd, "upload_copy", lambda src: uhd.name_for(src))   # the fake build writes no real video
    from production import diffshort as D
    from db import store
    monkeypatch.setattr(N, "BASE", tmp_path); monkeypatch.setattr(N, "USED", tmp_path / "used.json")
    bank = N.bank()[:12]
    monkeypatch.setattr(N, "bank", lambda: bank)
    monkeypatch.setattr(N, "generate_pairs", lambda *a, **k: [])
    def fake_prepare(p, img_dir, taken, log=print):
        return dict(a=p["a"], b=p["b"], a_img="a.jpg", b_img="b.jpg", fact_a=p["fact_a"], fact_b=p["fact_b"], joke=p["joke"],
                    credits=["Photo by X on Pexels (u)"], flags=["check"], photo_ids=[f"{p['a']}1", f"{p['b']}1"], key=N.pair_key(p))
    monkeypatch.setattr(N, "prepare_pair", fake_prepare)
    built = []
    def fake_build(name, pairs, hook, brand, max_sec, out_dir, cta=None, marie=None, music_gain=None):
        built.append((name, [p["a"] for p in pairs], hook, max_sec, Path(out_dir), cta))
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        (Path(out_dir) / "short.mp4").write_bytes(b"x")
        return {"path": str(Path(out_dir) / "short.mp4"), "seconds": 50.0, "qc": [], "pairs_used": len(pairs), "pairs_used_list": None,
                "marie": [{"kind": "tag", "t0": 47.0, "t1": 50.0, "say": "x"}] if marie == "tag" else []}
    monkeypatch.setattr(D, "build_v2", fake_build)
    monkeypatch.setattr(N, "_contact", lambda f: None); monkeypatch.setattr(N, "_photo_sheet", lambda f, p: None)
    def posts():
        c = store.conn()
        return c.execute("SELECT COUNT(*) FROM posts").fetchone()[0]
    before = posts()
    res = N.make(3, seed=5)
    assert [v["status"] for v in res["videos"]] == ["OK"] * 3 and len(built) == 3
    assert all(len(b[1]) == 3 and b[3] == 57.5 for b in built)
    animals = [a for b in built for a in b[1]]
    assert len(animals) == len(set(animals))                                      # a pair is never reused within the batch
    used = json.loads((tmp_path / "used.json").read_text(encoding="utf-8"))
    assert len(used["pairs"]) == 9 and len(used["hooks"]) == 3
    assert len(used["ctas"]) == 3 and used["ctas"] == [b[5]["title"] for b in built] and len({b[5]["title"] for b in built}) == 3   # each video got its own sign-off
    meta1 = json.loads((tmp_path / res["date"] / "01" / "meta.json").read_text(encoding="utf-8"))
    assert meta1["marie"] == [{"kind": "tag", "t0": 47.0, "t1": 50.0, "say": "x"}]          # her moment is kept with the video
    assert meta1["cta"]["title"] == built[0][5]["title"] and "end call" in (tmp_path / res["date"] / "summary.md").read_text(encoding="utf-8")
    assert (tmp_path / res["date"] / "summary.md").exists() and (tmp_path / res["date"] / "01" / "meta.json").exists()
    assert posts() == before                                                      # review only: nothing queued
    res2 = N.make(1, seed=6)                                                      # a second run continues the numbering and uses fresh pairs
    assert res2["videos"][0]["no"] == 4 and res2["videos"][0]["status"] == "OK"
    N.reset()
    assert not (tmp_path / "used.json").exists()


def test_failed_qc_does_not_mark_pairs_used(monkeypatch, tmp_path):
    from production import diffshort as D
    monkeypatch.setattr(N, "BASE", tmp_path); monkeypatch.setattr(N, "USED", tmp_path / "used.json")
    bank = N.bank()[:6]
    monkeypatch.setattr(N, "bank", lambda: bank)
    monkeypatch.setattr(N, "generate_pairs", lambda *a, **k: [])
    monkeypatch.setattr(N, "prepare_pair", lambda p, d, t, log=print: dict(a=p["a"], b=p["b"], a_img="a", b_img="b", fact_a=p["fact_a"], fact_b=p["fact_b"], joke=p["joke"],
                                                                         credits=[], flags=[], photo_ids=[p["a"]], key=N.pair_key(p)))
    monkeypatch.setattr(D, "build_v2", lambda name, pairs, hook, brand, max_sec, out_dir, cta=None, marie=None, music_gain=None: (Path(out_dir).mkdir(parents=True, exist_ok=True) or
                                                                                           {"path": "x", "seconds": 50.0, "pairs_used": 3, "qc": [{"check": "voice_unclear", "severity": "fail", "detail": "t=2 lost"}]}))
    monkeypatch.setattr(N, "_contact", lambda f: None); monkeypatch.setattr(N, "_photo_sheet", lambda f, p: None)
    res = N.make(1, seed=1)
    assert res["videos"][0]["status"] == "FAILED QC" and res["videos"][0]["qc_fails"] == ["t=2 lost"]
    assert N.load_used()["pairs"] == []


def test_photo_score_rewards_the_framing_that_shows_the_trait():
    body = {"verified": True, "trait_visible": True, "framing": "whole_body", "count": "one", "view": "clear"}
    head = dict(body, framing="head_closeup")
    assert N.photo_score(body, False, "body") == 7 and N.photo_score(head, False, "head") == 7
    assert N.photo_score(head, False, "body") == 3 < N.photo_score(body, False, "body")      # a head close-up hides humps, tails and wings
    assert N.photo_score(body, False, "head") == 5 < N.photo_score(head, False, "head")      # a snout or ear needs a head shot
    assert N.photo_score(body, True) == 4                                                      # black and white loses points
    assert N.photo_score(dict(body, view="cluttered"), False) == 5 and N.photo_score(dict(body, view="dark"), False) == 3
    assert N.photo_score(dict(body, count="many"), False) == 4 < N.photo_score(body, False)    # a colony loses to a single clear animal
    assert N.photo_score({"verified": False, "trait_visible": False, "framing": None}, False) == 0


def test_is_grayscale(tmp_path):
    from PIL import Image
    Image.new("RGB", (200, 150), (120, 120, 120)).save(tmp_path / "g.jpg")
    Image.new("RGB", (200, 150), (200, 90, 40)).save(tmp_path / "c.jpg")
    assert N.is_grayscale(tmp_path / "g.jpg") and not N.is_grayscale(tmp_path / "c.jpg")


def test_is_dull_catches_dark_and_murky_photos_but_not_bright_ones(tmp_path):
    from PIL import Image
    Image.new("RGB", (200, 150), (50, 42, 38)).save(tmp_path / "dark.jpg")            # very dark (the toned-monochrome dog portrait)
    Image.new("RGB", (200, 150), (95, 88, 82)).save(tmp_path / "murky.jpg")           # dark and washed out
    Image.new("RGB", (200, 150), (235, 238, 240)).save(tmp_path / "snow.jpg")         # a pale animal on snow is bright, not dull
    Image.new("RGB", (200, 150), (190, 120, 60)).save(tmp_path / "warm.jpg")
    assert N.is_dull(tmp_path / "dark.jpg") and N.is_dull(tmp_path / "murky.jpg")
    assert not N.is_dull(tmp_path / "snow.jpg") and not N.is_dull(tmp_path / "warm.jpg")


def test_fetch_photo_takes_the_best_candidate_not_the_first(monkeypatch, tmp_path):
    from PIL import Image
    cands = [dict(id=str(i), alt="a goat", photographer=f"P{i}", url=f"u{i}", src=f"s{i}", w=1200) for i in range(4)]
    monkeypatch.setattr(N, "search_photos", lambda q, n=20: cands)
    def dl(url, dest):
        Image.new("RGB", (900, 600), (200, 90, 40)).save(dest); return True
    monkeypatch.setattr(N, "_download", dl)
    verdicts = iter([{"ok": True, "verified": False, "trait_visible": False, "framing": "partial", "why": "trait not visible"},
                     {"ok": False, "why": "animal too small in the frame"},
                     {"ok": True, "verified": True, "trait_visible": True, "framing": "whole_body", "why": "model saw the trait"},
                     {"ok": True, "verified": False, "trait_visible": False, "framing": "head_closeup", "why": "trait not visible"}])
    monkeypatch.setattr(N, "vision_check", lambda *a, **k: next(verdicts))
    dest = tmp_path / "goat.jpg"
    got = N.fetch_photo("Goat", "goat", "Sheep", "beards", "wool", dest, set(), log=lambda *a: None)
    assert got["id"] == "2" and got["verified"] and got["score"] == 7 and Path(got["file"]) == dest and dest.exists()
    assert [f.name for f in tmp_path.iterdir()] == ["goat.jpg"]                          # candidate files are cleaned up
    monkeypatch.setattr(N, "vision_check", lambda *a, **k: {"ok": False, "why": "not a goat"})
    assert N.fetch_photo("Goat", "goat", "Sheep", "a", "b", tmp_path / "x.jpg", set(), log=lambda *a: None) is None


def test_dark_photo_rule_is_off_for_niche_a_and_on_only_when_asked(monkeypatch, tmp_path):
    from PIL import Image
    monkeypatch.setattr(N, "search_photos", lambda q, n=20: [dict(id="1", alt="a goat", photographer="P", url="u", src="s", w=1200)])
    monkeypatch.setattr(N, "_download", lambda url, dest: (Image.new("RGB", (900, 600), (50, 42, 38)).save(dest), True)[1])      # a very dark photo
    monkeypatch.setattr(N, "vision_check", lambda *a, **k: {"ok": True, "verified": True, "trait_visible": True, "framing": "whole_body", "why": "model saw the trait"})
    plain = N.fetch_photo("Goat", "goat", "Sheep", "beards", "wool", tmp_path / "a.jpg", set(), log=lambda *a: None)
    assert not plain["gray"] and plain["score"] == 7 and "dark" not in plain["why"]           # Niche A scores it exactly as before
    strict = N.fetch_photo("Goat", "goat", "Sheep", "beards", "wool", tmp_path / "b.jpg", set(), log=lambda *a: None, bright=True)
    assert strict["gray"] and strict["score"] == 4 and "dark or washed out" in strict["why"]   # A1 scores it down (-3) and flags it


def test_plan_from_and_rebuild_with_explicit_pairs(monkeypatch, tmp_path):
    from production import diffshort as D
    old = tmp_path / "old"
    bank = N.bank()
    for no, idx in ((1, (0, 1, 2)), (2, (3, 4, 5))):
        d = old / f"{no:02d}"; d.mkdir(parents=True)
        (d / "meta.json").write_text(json.dumps({"pairs": [{"a": bank[i]["a"], "b": bank[i]["b"]} for i in idx]}), encoding="utf-8")
    plan = N.plan_from(old)
    assert plan == [[N.pair_key(bank[i]) for i in (0, 1, 2)], [N.pair_key(bank[i]) for i in (3, 4, 5)]]
    monkeypatch.setattr(N, "BASE", tmp_path / "new"); monkeypatch.setattr(N, "USED", tmp_path / "new" / "used.json")
    N.save_used({"pairs": [k for v in plan for k in v], "photos": ["x"], "hooks": [], "videos": []})   # even if they were used before, a plan rebuilds them
    monkeypatch.setattr(N, "generate_pairs", lambda *a, **k: [])
    monkeypatch.setattr(N, "prepare_pair", lambda p, d, t, log=print: dict(a=p["a"], b=p["b"], a_img="a", b_img="b", fact_a=p["fact_a"], fact_b=p["fact_b"], joke=p["joke"],
                                                                         credits=[], flags=[], photo_ids=[p["a"]], key=N.pair_key(p)))
    seen = []
    def fake_build(name, pairs, hook, brand, max_sec, out_dir, cta=None, marie=None, music_gain=None):
        seen.append([N.pair_key(p) for p in pairs]); Path(out_dir).mkdir(parents=True, exist_ok=True)
        return {"path": "x", "seconds": 50.0, "pairs_used": len(pairs), "qc": []}
    monkeypatch.setattr(D, "build_v2", fake_build)
    monkeypatch.setattr(N, "_contact", lambda f: None); monkeypatch.setattr(N, "_photo_sheet", lambda f, p: None)
    res = N.make(1, plan=plan, seed=3)
    assert seen == plan and len(res["videos"]) == 2                              # count follows the plan; same pairs, same order
    assert len(set(N.load_used()["pairs"])) == len(N.load_used()["pairs"])       # no duplicate entries in used.json


def test_bank_declares_a_valid_framing_for_each_animal():
    b = N.bank()
    assert all(p.get("sa", "body") in ("body", "head") and p.get("sb", "body") in ("body", "head") for p in b)
    assert any(p.get("sa") == "head" for p in b) and any(p.get("sb") == "head" for p in b)


def test_a_failed_photo_never_pulls_in_a_pair_planned_for_another_video(monkeypatch, tmp_path):
    from production import diffshort as D
    bank = N.bank()
    monkeypatch.setattr(N, "bank", lambda: bank[:12])
    monkeypatch.setattr(N, "BASE", tmp_path); monkeypatch.setattr(N, "USED", tmp_path / "used.json")
    monkeypatch.setattr(N, "generate_pairs", lambda *a, **k: [])
    keys = [N.pair_key(p) for p in bank[:12]]
    plan = [keys[0:3], keys[3:6]]
    broken = keys[1]                                                              # no photo for this pair
    monkeypatch.setattr(N, "prepare_pair", lambda p, d, t, log=print: None if N.pair_key(p) == broken else dict(
        a=p["a"], b=p["b"], a_img="a", b_img="b", fact_a=p["fact_a"], fact_b=p["fact_b"], joke=p["joke"], credits=[], flags=[], photo_ids=[p["a"]], key=N.pair_key(p)))
    seen = []
    def fake_build(name, pairs, hook, brand, max_sec, out_dir, cta=None, marie=None, music_gain=None):
        seen.append([N.pair_key(p) for p in pairs]); Path(out_dir).mkdir(parents=True, exist_ok=True)
        return {"path": "x", "seconds": 50.0, "pairs_used": len(pairs), "qc": []}
    monkeypatch.setattr(D, "build_v2", fake_build)
    monkeypatch.setattr(N, "_contact", lambda f: None); monkeypatch.setattr(N, "_photo_sheet", lambda f, p: None)
    N.make(2, plan=plan, seed=1)
    flat = [k for v in seen for k in v]
    assert len(flat) == len(set(flat)) == 6 and broken not in flat                 # no pair twice across the batch
    assert not (set(seen[0]) & set(keys[3:6]))                                     # the replacement came from outside every plan


def test_pexels_search_retries_after_a_timeout(monkeypatch):
    import requests
    calls = []
    class R:
        def raise_for_status(self): pass
        def json(self): return {"photos": [{"id": 1, "alt": "a goat", "photographer": "P", "url": "u", "src": {"large": "s"}, "width": 1200}]}
    def fake_get(*a, **k):
        calls.append(1)
        if len(calls) < 3:
            raise requests.ConnectTimeout("slow")
        return R()
    monkeypatch.setattr(N.requests, "get", fake_get); monkeypatch.setattr(N.time, "sleep", lambda s: None)
    monkeypatch.setattr(N.S, "key", lambda k: "key")
    got = N.search_photos("goat")
    assert len(calls) == 3 and got[0]["id"] == "1"
    calls.clear()
    monkeypatch.setattr(N.requests, "get", lambda *a, **k: (_ for _ in ()).throw(requests.ConnectTimeout("down")))
    import pytest
    with pytest.raises(requests.RequestException):
        N.search_photos("goat")


# ---- the sign-off: every video gets its own call to action
def _cta(**kw):
    c = {"title": "HOMEWORK TIME!", "keys": ["homework"],
         "lines": [["Homework: comment which pair fooled you.", "comment"]]}
    c.update(kw)
    return c


def test_every_configured_cta_is_valid_unique_and_fits_with_every_bank_name():
    ctas = niches.load("a")["ctas"]
    assert all(N.validate_cta(c) == [] for c in ctas), {c["title"]: N.validate_cta(c) for c in ctas if N.validate_cta(c)}
    assert len({c["title"] for c in ctas}) == len(ctas)
    assert len({tuple(t for t, _ in c["lines"]) for c in ctas}) == len(ctas)
    assert {ic for c in ctas for _, ic in c["lines"]} >= {"bell", "comment", "share", "replay"}     # variety, not one shape
    assert not any(ic == "subscribe" or "subscribe" in t.lower() for c in ctas for t, ic in c["lines"])   # 2026-12-09: no begging


def test_validate_cta_rejects_bad_sign_offs():
    assert N.validate_cta(_cta()) == []
    assert N.validate_cta(_cta(title="THIS TITLE IS FAR TOO LONG!"))
    assert N.validate_cta(_cta(lines=[["Hi.", "bell"], ["Comment.", "comment"]]))                       # exactly one line
    assert N.validate_cta(_cta(lines=[["Subscribe for more.", "comment"]]))                             # begging: no subscribe ask
    assert N.validate_cta(_cta(lines=[["Comment now, please.", "comment"]]))                            # begging: no please
    assert N.validate_cta(_cta(lines=[["Comment, or I call your parents.", "comment"]]))                # begging: no threats
    assert N.validate_cta(_cta(lines=[["Tap the pill.", "subscribe"]]))                                 # no subscribe pill either
    assert N.validate_cta(_cta(lines=[["Hi.", "party"]]))                                               # unknown icon
    assert N.validate_cta(_cta(lines=[["Hi {who}.", "bell"]]))                                          # unknown token
    assert N.validate_cta(_cta(lines=[["You are stupid.", "bell"]]))                                    # off-brand word
    assert N.validate_cta(_cta(lines=[["No punctuation", "bell"]]))
    assert N.validate_cta(_cta(lines=[["Comment " + "words " * 12 + "now.", "comment"]]))              # too long to say in 3 s


def test_cta_rotation_avoids_recent_sign_offs(monkeypatch, tmp_path):
    monkeypatch.setattr(N, "USED", tmp_path / "none.json")
    assert N.load_used()["ctas"] == []                                                                  # an older used.json without ctas still loads
    ctas = [_cta(title=f"TITLE {i}!") for i in range(10)]
    used = {"pairs": [], "photos": [], "hooks": [], "ctas": [c["title"] for c in ctas[:5]], "videos": []}
    for seed in range(20):
        assert N.pick_cta(ctas, used, random.Random(seed))["title"] in {c["title"] for c in ctas[5:]}


def test_failed_qc_does_not_mark_the_sign_off_used(monkeypatch, tmp_path):
    from production import diffshort as D
    monkeypatch.setattr(N, "BASE", tmp_path); monkeypatch.setattr(N, "USED", tmp_path / "used.json")
    bank = N.bank()[:6]
    monkeypatch.setattr(N, "bank", lambda: bank)
    monkeypatch.setattr(N, "generate_pairs", lambda *a, **k: [])
    monkeypatch.setattr(N, "prepare_pair", lambda p, d, t, log=print: dict(a=p["a"], b=p["b"], a_img="a", b_img="b", fact_a=p["fact_a"], fact_b=p["fact_b"], joke=p["joke"],
                                                                         credits=[], flags=[], photo_ids=[p["a"]], key=N.pair_key(p)))
    monkeypatch.setattr(D, "build_v2", lambda name, pairs, hook, brand, max_sec, out_dir, cta=None, marie=None, music_gain=None: (Path(out_dir).mkdir(parents=True, exist_ok=True) or
                                                                                                      {"path": "x", "seconds": 50.0, "pairs_used": 3, "qc": [{"check": "voice_unclear", "severity": "fail", "detail": "x"}]}))
    monkeypatch.setattr(N, "_contact", lambda f: None); monkeypatch.setattr(N, "_photo_sheet", lambda f, p: None)
    N.make(1, seed=1)
    assert N.load_used()["ctas"] == []
