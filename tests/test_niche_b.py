import json
import random
from pathlib import Path

from production import niche_a as N, niche_b as B, niches


def test_b_is_registered_and_builder_loads():
    cfg = niches.load("b")
    assert cfg["key"] == "b" and cfg["builder"] == "production.niche_b" and cfg["pairs_per_video"] == 3
    assert cfg.get("host") == "marie"
    mod = niches.builder("b")
    assert all(callable(getattr(mod, n)) for n in ("make", "plan_from", "reset"))
    assert (Path(__file__).resolve().parents[1] / cfg["skill"]).exists()
    assert "a" in niches.all_niches() and "b" in niches.all_niches()               # B is a new niche, not a replacement


def test_every_fact_is_valid_checked_sourced_and_unique():
    rows = B.bank()
    assert len(rows) >= 12                                                          # enough for a short bank test
    for f in rows:
        assert B.validate_fact(f) == [], (f["a"], f["b"], B.validate_fact(f))
    keys = [B.fact_key(f) for f in rows]
    assert len(keys) == len(set(keys))
    assert all(len(f["sources"]) >= 2 and f["checked"] is True for f in rows)
    from collections import Counter
    seen = Counter(N.slug(x) for f in rows for x in (f["a"], f["b"]))
    assert max(seen.values()) <= 4, seen.most_common(3)
    assert all(N.slug(f["a"]) != N.slug(f["b"]) for f in rows)


def test_validate_fact_rejects_unchecked_or_unsourced_or_long_copy():
    good = dict(B.bank()[0])
    assert B.validate_fact(good) == []
    assert B.validate_fact(dict(good, checked=False))
    assert B.validate_fact({k: v for k, v in good.items() if k != "checked"})
    assert B.validate_fact(dict(good, sources=["https://example.com/one"]))
    assert B.validate_fact(dict(good, sources=["https://example.com/one", "not a url"]))
    assert B.validate_fact(dict(good, truth="They are not. " + "Interest piles up on what you skip for years and years. " * 3))
    assert B.validate_fact(dict(good, belief="Paying the minimum is fine."))         # must speak to the viewer
    assert B.validate_fact(dict(good, proof=good["truth"]))                           # three different beats
    assert B.validate_fact(dict(good, b=good["a"]))


def test_every_hook_and_sign_off_is_valid():
    cfg = niches.load("b")
    rows = B.bank()
    assert len(cfg["hooks"]) >= 12 and all(B.validate_hook(h) == [] for h in cfg["hooks"])
    assert len(cfg["ctas"]) >= 12
    for c in cfg["ctas"]:
        assert B.validate_cta(c, rows) == [], (c["title"], B.validate_cta(c, rows))
    assert len({c["title"] for c in cfg["ctas"]}) == len(cfg["ctas"])
    assert B.validate_hook("Look at these {x}.")                                     # unknown token
    bad = dict(cfg["ctas"][0]); bad.pop("takeaway")
    assert "missing takeaway" in B.validate_cta(bad, rows)
    assert B.validate_cta(dict(cfg["ctas"][0], takeaway="x" * 80), rows)
    twice = dict(cfg["ctas"][0], takeaway=cfg["ctas"][0]["lines"][0][0])
    assert any("same words" in p for p in B.validate_cta(twice, rows))


def test_hook_is_filled_with_the_number_of_myths():
    assert B.fill_hook("{N} money myths you still believe.", 3) == "Three money myths you still believe."
    assert B.fill_hook("You were taught these {n} money facts wrong.", 2) == "You were taught these two money facts wrong."


def _pairs(n):
    out = []
    for f in B.bank()[:n]:
        out.append(dict(f, a_img="a.jpg", b_img="b.jpg", credits=["c"], flags=[], photo_ids=["1", "2"], key=B.fact_key(f)))
    return out


def test_timeline_corrects_each_myth_then_takeaway_then_sign_off():
    cfg = niches.load("b")
    cta = cfg["ctas"][0]
    tl = B.timeline(_pairs(3), cfg["hooks"][0], cta)
    assert tl[0]["kind"] == "hook" and tl[0]["show"] == "ab" and tl[0]["raw_pose"] and tl[0]["text"].startswith("Three ")
    assert tl[0]["plaque"]["big"] == "3 MYTHS"
    body = tl[1:10]
    assert [x["kind"] for x in body] == ["setup", "fact", "fact"] * 3
    for i in range(3):
        belief, truth, proof = body[3 * i:3 * i + 3]
        assert [belief["plaque"]["big"], truth["plaque"]["big"], proof["plaque"]["big"]] == ["MYTH", "FACT", "FACT"]
        assert belief["plaque"]["tone"] == "red" and truth["plaque"]["tone"] == "green"
        assert belief["plaque"]["label"] == f"MYTH {i + 1} OF 3" == proof["plaque"]["label"]
        assert [belief["show"], truth["show"], proof["show"]] == ["a", "a", "ab"] and belief["pair"] == truth["pair"] == proof["pair"] == i
        assert belief["card"] and proof["card"] and not truth.get("card")
        assert truth["pose"] == "left" and proof["pose"] == "right"
        assert belief["raw_pose"] and not truth.get("raw_pose")
        assert not belief.get("marie") and not truth.get("marie") and not proof.get("marie")   # Marie is the host: no pop-in flag
    assert tl[10]["text"] == cta["takeaway"] and tl[10]["kind"] == "setup"
    outro = tl[11:]
    assert [x["kind"] for x in outro] == ["outro"] * len(cta["lines"]) == ["outro"]
    assert outro[-1]["icon"] != "subscribe" and outro[0]["title"] == cta["title"]
    assert not any(x["kind"] == "joke" for x in tl)


def test_timeline_follows_the_number_of_myths_kept():
    cfg = niches.load("b")
    tl = B.timeline(_pairs(2), cfg["hooks"][1], cfg["ctas"][1])
    assert tl[0]["text"].startswith("You were taught these two") and tl[0]["plaque"]["big"] == "2 MYTHS"
    assert tl[1]["plaque"]["label"] == "MYTH 1 OF 2" and tl[4]["plaque"]["label"] == "MYTH 2 OF 2"
    assert [x["kind"] for x in tl[:8]] == ["hook"] + ["setup", "fact", "fact"] * 2 + ["setup"]


def test_description_carries_sources_and_not_financial_advice():
    cfg = niches.load("b")
    pairs = _pairs(2)
    hook = B.fill_hook(cfg["hooks"][0], 2)
    desc = B._description(hook, pairs)
    assert "Not financial advice" in desc
    assert pairs[0]["sources"][0] in desc
    assert desc.startswith("Two money myths") or desc.startswith(hook)


def test_make_builds_with_marie_host_and_sources(monkeypatch, tmp_path):
    from production import uhd
    monkeypatch.setattr(uhd, "upload_copy", lambda src: uhd.name_for(src))   # the fake build writes no real video
    from production import diffshort as D
    from db import store
    monkeypatch.setattr(B, "BASE", tmp_path); monkeypatch.setattr(B, "USED", tmp_path / "used.json")
    small = B.bank()[:5]
    monkeypatch.setattr(B, "bank", lambda: small)
    def fake_prepare(p, img_dir, taken, log=print):
        return dict(a=p["a"], b=p["b"], a_img="a.jpg", b_img="b.jpg", fact_a=p.get("trait_a", ""), fact_b=p.get("trait_b", ""), joke="",
                    credits=[f"Photo of {p['a']} on Pexels"], flags=[], photo_ids=[f"{p['a']}1", f"{p['b']}1"], key=N.pair_key(p))
    monkeypatch.setattr(B, "prepare_pair", fake_prepare)
    seen = []
    def fake_build(name, pairs, hook, brand, music_gain, max_sec, out_dir, cta=None, timeline=None, wall=None, speeds=None, badge="VS", marie=None, host=None):
        tl = timeline(pairs, hook, cta)
        seen.append(dict(name=name, n=len(pairs), hook=hook, gain=music_gain, wall=wall, speeds=speeds, badge=badge, tl=tl, cta=cta, host=host, marie=marie))
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        (Path(out_dir) / "short.mp4").write_bytes(b"x")
        return {"path": str(Path(out_dir) / "short.mp4"), "seconds": 48.0, "qc": [], "pairs_used": len(pairs), "cta": {"title": cta["title"], "lines": []},
                "marie": []}
    monkeypatch.setattr(D, "build_v2", fake_build)
    monkeypatch.setattr(N, "_contact", lambda f: None); monkeypatch.setattr(N, "_photo_sheet", lambda f, p: None)
    before = store.conn().execute("SELECT COUNT(*) FROM posts").fetchone()[0]
    res = B.make(1, seed=3)
    v = res["videos"][0]
    assert v["status"] == "OK" and seen[0]["n"] == 3 and seen[0]["wall"] == "MONEY MYTHS" and seen[0]["badge"] is None
    assert seen[0]["host"] == "marie" and seen[0]["marie"] is None                     # Marie is the host, not a pop/tag
    assert seen[0]["speeds"]["fact"] < 1.1 and seen[0]["gain"] == 0
    meta = json.loads((tmp_path / res["date"] / "01" / "meta.json").read_text(encoding="utf-8"))
    assert meta["host"] == "marie" and "Not financial advice" in meta["description"]
    assert meta["title"].endswith("| STOP SCROLLING") and len(meta["title"]) <= 100 and "{" not in meta["hook"]
    for p in meta["pairs"]:
        assert len(p["sources"]) >= 2 and p["belief"] and p["truth"] and p["proof"]
        assert p["sources"][0] in meta["description"]
    used = json.loads((tmp_path / "used.json").read_text(encoding="utf-8"))
    assert len(used["pairs"]) == 3 and len(used["hooks"]) == 1 and used["ctas"] == [seen[0]["cta"]["title"]]
    assert "NOTE" in (tmp_path / res["date"] / "summary.md").read_text(encoding="utf-8") or "CHECK" in (tmp_path / res["date"] / "summary.md").read_text(encoding="utf-8")
    first_keys = set(used["pairs"])
    res2 = B.make(1, seed=4)
    meta2 = json.loads((tmp_path / res["date"] / "02" / "meta.json").read_text(encoding="utf-8"))
    assert res2["videos"][0]["no"] == 2 and seen[1]["n"] == len(B.bank()) - 3 == 2 and not first_keys & {p["key"] for p in meta2["pairs"]}
    res3 = B.make(1, seed=5)
    assert res3["videos"][0]["status"] == "FAILED" and "exhausted" in res3["videos"][0]["why"]
    assert store.conn().execute("SELECT COUNT(*) FROM posts").fetchone()[0] == before
    B.reset()
    assert not (tmp_path / "used.json").exists()


def test_make_never_puts_one_topic_twice_in_a_video(monkeypatch, tmp_path):
    from production import diffshort as D
    monkeypatch.setattr(B, "BASE", tmp_path); monkeypatch.setattr(B, "USED", tmp_path / "used.json")
    base = dict(B.bank()[0])
    names = [("Minimum payment", "Full balance"), ("Credit score", "Credit report"), ("20% down", "FHA loan"),
             ("Tax refund", "Tax bill"), ("Start investing", "Brokerage"), ("Debit card", "Credit card"),
             ("Carry a balance", "Pay in full"), ("401k match", "Retirement plan"), ("Emergency fund", "Credit card debt")]
    rows = [dict(base, a=a, b=b) for a, b in names]
    assert all(B.validate_fact(r) == [] for r in rows)
    monkeypatch.setattr(B, "bank", lambda: rows)
    monkeypatch.setattr(B, "prepare_pair", lambda p, d, t, log=print: dict(a=p["a"], b=p["b"], a_img="a", b_img="b", fact_a="", fact_b="", joke="", credits=[],
                                                                            flags=[], photo_ids=[f"{p['a']}1", f"{p['b']}1"], key=N.pair_key(p)))
    def ok_build(name, pairs, hook, brand, music_gain, max_sec, out_dir, cta=None, timeline=None, wall=None, speeds=None, badge="VS", marie=None, host=None):
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        return {"path": "x", "seconds": 40.0, "qc": [], "pairs_used": len(pairs), "cta": {}}
    monkeypatch.setattr(D, "build_v2", ok_build)
    monkeypatch.setattr(N, "_contact", lambda f: None); monkeypatch.setattr(N, "_photo_sheet", lambda f, p: None)
    for seed in range(6):
        B.reset()
        res = B.make(3, seed=seed)
        for v in res["videos"]:
            meta = json.loads((Path(v["folder"]) / "meta.json").read_text(encoding="utf-8")) if v["status"] == "OK" else {"pairs": []}
            topics = [N.slug(x) for p in meta["pairs"] for x in (p["a"], p["b"])]
            assert len(topics) == len(set(topics)), (seed, topics)


def test_failed_qc_does_not_use_up_the_facts(monkeypatch, tmp_path):
    from production import diffshort as D
    monkeypatch.setattr(B, "BASE", tmp_path); monkeypatch.setattr(B, "USED", tmp_path / "used.json")
    monkeypatch.setattr(B, "prepare_pair", lambda p, d, t, log=print: dict(a=p["a"], b=p["b"], a_img="a", b_img="b", fact_a="", fact_b="", joke="", credits=[],
                                                                            flags=[], photo_ids=[f"{p['a']}1"], key=N.pair_key(p)))
    def bad_build(name, pairs, hook, brand, music_gain, max_sec, out_dir, cta=None, timeline=None, wall=None, speeds=None, badge="VS", marie=None, host=None):
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        return {"path": "x", "seconds": 50.0, "qc": [{"severity": "fail", "detail": "voice unclear"}], "pairs_used": len(pairs), "cta": {}}
    monkeypatch.setattr(D, "build_v2", bad_build)
    monkeypatch.setattr(N, "_contact", lambda f: None); monkeypatch.setattr(N, "_photo_sheet", lambda f, p: None)
    res = B.make(1, seed=1)
    assert res["videos"][0]["status"] == "FAILED QC" and res["videos"][0]["qc_fails"] == ["voice unclear"]
    assert not (tmp_path / "used.json").exists()


def test_plan_from_reuses_the_same_facts(monkeypatch, tmp_path):
    from production import diffshort as D
    monkeypatch.setattr(B, "BASE", tmp_path / "new"); monkeypatch.setattr(B, "USED", tmp_path / "new" / "used.json")
    monkeypatch.setattr(B, "prepare_pair", lambda p, d, t, log=print: dict(a=p["a"], b=p["b"], a_img="a", b_img="b", fact_a="", fact_b="", joke="", credits=[],
                                                                            flags=[], photo_ids=[f"{p['a']}1"], key=N.pair_key(p)))
    def ok_build(name, pairs, hook, brand, music_gain, max_sec, out_dir, cta=None, timeline=None, wall=None, speeds=None, badge="VS", marie=None, host=None):
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        return {"path": "x", "seconds": 40.0, "qc": [], "pairs_used": len(pairs), "cta": {}}
    monkeypatch.setattr(D, "build_v2", ok_build)
    monkeypatch.setattr(N, "_contact", lambda f: None); monkeypatch.setattr(N, "_photo_sheet", lambda f, p: None)
    first = B.make(1, seed=1)
    old = Path(first["summary"]).parent
    plan = B.plan_from(old)
    assert len(plan) == 1 and len(plan[0]) == 3
    monkeypatch.setattr(B, "BASE", tmp_path / "again"); monkeypatch.setattr(B, "USED", tmp_path / "again" / "used.json")
    second = B.make(1, seed=9, plan=plan)
    assert B.plan_from(Path(second["summary"]).parent) == plan
