import json
import random
from pathlib import Path

from production import niche_a as N, niche_a1 as A, niches


def test_a1_is_registered_and_builder_loads():
    cfg = niches.load("a1")
    assert cfg["key"] == "a1" and cfg["builder"] == "production.niche_a1" and cfg["pairs_per_video"] == 3
    mod = niches.builder("a1")
    assert all(callable(getattr(mod, n)) for n in ("make", "plan_from", "reset"))
    assert (Path(__file__).resolve().parents[1] / cfg["skill"]).exists()
    assert "a" in niches.all_niches() and "a1" in niches.all_niches()               # A1 is a variant of A, not a replacement


def test_every_fact_is_valid_checked_sourced_and_unique():
    rows = A.bank()
    assert len(rows) >= 234                                                          # 3 videos a week for 26 weeks (6-month cooldown = a year), 3 myths each
    for f in rows:
        assert A.validate_fact(f) == [], (f["a"], f["b"], A.validate_fact(f))
    keys = [A.fact_key(f) for f in rows]
    assert len(keys) == len(set(keys))
    assert all(len(f["sources"]) >= 2 and f["checked"] is True for f in rows)
    from collections import Counter
    seen = Counter(N.slug(x) for f in rows for x in (f["a"], f["b"]))
    assert max(seen.values()) <= 4, seen.most_common(3)                              # an animal may return, but not so often that videos feel repetitive
    assert all(N.slug(f["a"]) != N.slug(f["b"]) for f in rows)


def test_validate_fact_rejects_unchecked_or_unsourced_or_long_copy():
    good = dict(A.bank()[0])
    assert A.validate_fact(good) == []
    assert A.validate_fact(dict(good, checked=False))
    assert A.validate_fact({k: v for k, v in good.items() if k != "checked"})
    assert A.validate_fact(dict(good, sources=["https://example.com/one"]))
    assert A.validate_fact(dict(good, sources=["https://example.com/one", "not a url"]))
    assert A.validate_fact(dict(good, truth="They are not. " + "Their closest living relatives are birds and so on. " * 3))
    assert A.validate_fact(dict(good, belief="Crocodiles are giant lizards."))        # must speak to the viewer
    assert A.validate_fact(dict(good, proof=good["truth"]))                            # three different beats
    assert A.validate_fact(dict(good, truth="They are not. The blood of birds."))      # off-brand word
    assert A.validate_fact(dict(good, b=good["a"]))


def test_every_hook_and_sign_off_is_valid():
    cfg = niches.load("a1")
    rows = A.bank()
    assert len(cfg["hooks"]) >= 12 and all(A.validate_hook(h) == [] for h in cfg["hooks"])
    assert len(cfg["ctas"]) >= 12                                                      # enough that a 39-video run does not repeat them back to back
    for c in cfg["ctas"]:
        assert A.validate_cta(c, rows) == [], (c["title"], A.validate_cta(c, rows))
    assert len({c["title"] for c in cfg["ctas"]}) == len(cfg["ctas"])
    assert A.validate_hook("Look at these {x}.")                                       # unknown token
    bad = dict(cfg["ctas"][0]); bad.pop("takeaway")
    assert "missing takeaway" in A.validate_cta(bad, rows)
    assert A.validate_cta(dict(cfg["ctas"][0], takeaway="x" * 80), rows)
    twice = dict(cfg["ctas"][0], takeaway=cfg["ctas"][0]["lines"][0][0])          # same opening words as its one sign-off line
    assert any("same words" in p for p in A.validate_cta(twice, rows))               # never say the same opening twice in a row


def test_hook_is_filled_with_the_number_of_myths():
    assert A.fill_hook("{N} things you believe about animals are wrong.", 3) == "Three things you believe about animals are wrong."
    assert A.fill_hook("You were taught {n} animal facts wrong.", 2) == "You were taught two animal facts wrong."


def _pairs(n):
    out = []
    for f in A.bank()[:n]:
        out.append(dict(f, a_img="a.jpg", b_img="b.jpg", credits=["c"], flags=[], photo_ids=["1", "2"], key=A.fact_key(f)))
    return out


def test_timeline_corrects_each_myth_then_takeaway_then_sign_off():
    cfg = niches.load("a1")
    cta = cfg["ctas"][0]
    tl = A.timeline(_pairs(3), cfg["hooks"][0], cta)
    assert tl[0]["kind"] == "hook" and tl[0]["show"] == "" and tl[0]["raw_pose"] and tl[0]["text"].startswith("Three ")
    assert tl[0]["plaque"]["big"] == "3 MYTHS"
    body = tl[1:10]
    assert [x["kind"] for x in body] == ["setup", "fact", "fact"] * 3
    for i in range(3):
        belief, truth, proof = body[3 * i:3 * i + 3]
        assert [belief["plaque"]["big"], truth["plaque"]["big"], proof["plaque"]["big"]] == ["MYTH", "FACT", "FACT"]
        assert belief["plaque"]["tone"] == "red" and truth["plaque"]["tone"] == "green"
        assert belief["plaque"]["label"] == f"MYTH {i + 1} OF 3" == proof["plaque"]["label"]
        assert [belief["show"], truth["show"], proof["show"]] == ["a", "a", "ab"] and belief["pair"] == truth["pair"] == proof["pair"] == i
        assert belief["card"] and proof["card"] and not truth.get("card")             # photo A pops in with the myth, photo B with the proof
        assert truth["pose"] == "left" and proof["pose"] == "right"                    # the card being discussed grows (focus)
        assert belief["raw_pose"] and not truth.get("raw_pose")
    assert tl[10]["text"] == cta["takeaway"] and tl[10]["kind"] == "setup"
    outro = tl[11:]
    assert [x["kind"] for x in outro] == ["outro"] * len(cta["lines"]) == ["outro"]        # one sign-off line, no silent bell beat
    assert outro[-1]["icon"] != "subscribe" and outro[0]["title"] == cta["title"]
    assert not any(x["kind"] == "joke" for x in tl)                                    # serious: no jokes, no rimshot


def test_timeline_follows_the_number_of_myths_kept():
    cfg = niches.load("a1")
    tl = A.timeline(_pairs(2), cfg["hooks"][1], cfg["ctas"][1])
    assert tl[0]["text"].startswith("You were taught two") and tl[0]["plaque"]["big"] == "2 MYTHS"
    assert tl[1]["plaque"]["label"] == "MYTH 1 OF 2" and tl[4]["plaque"]["label"] == "MYTH 2 OF 2"
    assert [x["kind"] for x in tl[:8]] == ["hook"] + ["setup", "fact", "fact"] * 2 + ["setup"]


def test_plaque_is_red_for_myth_and_green_for_fact():
    from PIL import Image
    from production import diffshort as D
    def paint(tone, big):
        im = Image.new("RGB", (D.W, D.H), (200, 200, 200))
        D._plaque(im, {"plaque": dict(label="MYTH 1 OF 3", big=big, tone=tone, pop=True), "t": 5.0, "item_t0": 1.0})
        return im.getpixel((D.W // 2 - 260, 290))
    red, green = paint("red", "MYTH"), paint("green", "FACT")
    assert red[0] > red[1] + 30 and green[1] > green[0] + 10 and red != green
    assert paint("gold", "3 MYTHS") == green                                          # the neutral board is the same chalk green


def test_make_builds_with_sources_and_marks_facts_used(monkeypatch, tmp_path):
    from production import uhd
    monkeypatch.setattr(uhd, "upload_copy", lambda src: uhd.name_for(src))   # the fake build writes no real video
    from production import diffshort as D
    from db import store
    monkeypatch.setattr(A, "BASE", tmp_path); monkeypatch.setattr(A, "USED", tmp_path / "used.json")
    small = A.bank()[:5]                                                                    # five different animals: video 1 takes 3, video 2 takes the last 2
    monkeypatch.setattr(A, "bank", lambda: small)
    asked_bright = []
    def fake_prepare(p, img_dir, taken, log=print):
        asked_bright.append(p.get("bright"))
        return dict(a=p["a"], b=p["b"], a_img="a.jpg", b_img="b.jpg", fact_a="", fact_b="", joke="", credits=[f"Photo of {p['a']} on Pexels"],
                    flags=[], photo_ids=[f"{p['a']}1", f"{p['b']}1"], key=N.pair_key(p))
    monkeypatch.setattr(N, "prepare_pair", fake_prepare)
    seen = []
    def fake_build(name, pairs, hook, brand, music_gain, max_sec, out_dir, cta=None, timeline=None, wall=None, speeds=None, badge="VS", marie=None):
        tl = timeline(pairs, hook, cta)
        seen.append(dict(name=name, n=len(pairs), hook=hook, gain=music_gain, wall=wall, speeds=speeds, badge=badge, tl=tl, cta=cta))
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        (Path(out_dir) / "short.mp4").write_bytes(b"x")
        return {"path": str(Path(out_dir) / "short.mp4"), "seconds": 48.0, "qc": [], "pairs_used": len(pairs), "cta": {"title": cta["title"], "lines": []},
                "marie": [{"kind": marie, "t0": 3.7, "t1": 6.0}]}
    monkeypatch.setattr(D, "build_v2", fake_build)
    monkeypatch.setattr(N, "_contact", lambda f: None); monkeypatch.setattr(N, "_photo_sheet", lambda f, p: None)
    before = store.conn().execute("SELECT COUNT(*) FROM posts").fetchone()[0]
    res = A.make(1, seed=3)
    v = res["videos"][0]
    assert v["status"] == "OK" and seen[0]["n"] == 3 and seen[0]["wall"] == "MYTH OR FACT?" and seen[0]["badge"] is None
    assert asked_bright and all(asked_bright)                                               # only A1 asks for the stricter, brighter photo screen
    assert seen[0]["speeds"]["fact"] < 1.1 and seen[0]["gain"] <= 0.25                     # calmer voice, quieter music than Niche A
    meta = json.loads((tmp_path / res["date"] / "01" / "meta.json").read_text(encoding="utf-8"))
    assert meta["marie"] == [{"kind": "pop", "t0": 3.7, "t1": 6.0}]                   # her pop-in is kept with the video
    assert meta["title"].endswith("| STOP SCROLLING") and len(meta["title"]) <= 100 and "{" not in meta["hook"] and meta["hook"] in meta["description"]
    for p in meta["pairs"]:
        assert len(p["sources"]) >= 2 and p["belief"] and p["truth"] and p["proof"]
        assert p["sources"][0] in meta["description"]                                      # the sources travel with the video
    used = json.loads((tmp_path / "used.json").read_text(encoding="utf-8"))
    assert len(used["pairs"]) == 3 and len(used["hooks"]) == 1 and used["ctas"] == [seen[0]["cta"]["title"]]
    assert "NOTE" in (tmp_path / res["date"] / "summary.md").read_text(encoding="utf-8")        # wording caveats of a row reach the human
    first_keys = set(used["pairs"])
    res2 = A.make(1, seed=4)                                                              # the next video takes the remaining facts, never a used one
    meta2 = json.loads((tmp_path / res["date"] / "02" / "meta.json").read_text(encoding="utf-8"))
    assert res2["videos"][0]["no"] == 2 and seen[1]["n"] == len(A.bank()) - 3 == 2 and not first_keys & {p["key"] for p in meta2["pairs"]}
    res3 = A.make(1, seed=5)                                                              # the bank is exhausted: it says so instead of inventing facts
    assert res3["videos"][0]["status"] == "FAILED" and "exhausted" in res3["videos"][0]["why"]
    assert store.conn().execute("SELECT COUNT(*) FROM posts").fetchone()[0] == before    # review only: nothing queued
    A.reset()
    assert not (tmp_path / "used.json").exists()


def test_make_never_puts_one_animal_twice_in_a_video(monkeypatch, tmp_path):
    from production import diffshort as D
    monkeypatch.setattr(A, "BASE", tmp_path); monkeypatch.setattr(A, "USED", tmp_path / "used.json")
    base = dict(A.bank()[0])
    names = [("Lion", "Tiger"), ("Lion", "Cheetah"), ("Tiger", "Leopard"), ("Cheetah", "Leopard"), ("Zebra", "Horse"), ("Cow", "Deer"),
             ("Horse", "Cow"), ("Deer", "Lion"), ("Leopard", "Zebra")]
    rows = [dict(base, a=a, b=b) for a, b in names]
    assert all(A.validate_fact(r) == [] for r in rows)
    monkeypatch.setattr(A, "bank", lambda: rows)
    monkeypatch.setattr(N, "prepare_pair", lambda p, d, t, log=print: dict(a=p["a"], b=p["b"], a_img="a", b_img="b", fact_a="", fact_b="", joke="", credits=[],
                                                                           flags=[], photo_ids=[f"{p['a']}1", f"{p['b']}1"], key=N.pair_key(p)))
    def ok_build(name, pairs, hook, brand, music_gain, max_sec, out_dir, cta=None, timeline=None, wall=None, speeds=None, badge="VS", marie=None):
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        return {"path": "x", "seconds": 40.0, "qc": [], "pairs_used": len(pairs), "cta": {}}
    monkeypatch.setattr(D, "build_v2", ok_build)
    monkeypatch.setattr(N, "_contact", lambda f: None); monkeypatch.setattr(N, "_photo_sheet", lambda f, p: None)
    for seed in range(6):
        A.reset()
        res = A.make(3, seed=seed)
        for v in res["videos"]:
            meta = json.loads((Path(v["folder"]) / "meta.json").read_text(encoding="utf-8")) if v["status"] == "OK" else {"pairs": []}
            animals = [N.slug(x) for p in meta["pairs"] for x in (p["a"], p["b"])]
            assert len(animals) == len(set(animals)), (seed, animals)                        # an animal may return in another video, never inside one


def test_failed_qc_does_not_use_up_the_facts(monkeypatch, tmp_path):
    from production import diffshort as D
    monkeypatch.setattr(A, "BASE", tmp_path); monkeypatch.setattr(A, "USED", tmp_path / "used.json")
    monkeypatch.setattr(N, "prepare_pair", lambda p, d, t, log=print: dict(a=p["a"], b=p["b"], a_img="a", b_img="b", fact_a="", fact_b="", joke="", credits=[],
                                                                           flags=[], photo_ids=[f"{p['a']}1"], key=N.pair_key(p)))
    def bad_build(name, pairs, hook, brand, music_gain, max_sec, out_dir, cta=None, timeline=None, wall=None, speeds=None, badge="VS", marie=None):
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        return {"path": "x", "seconds": 50.0, "qc": [{"severity": "fail", "detail": "voice unclear"}], "pairs_used": len(pairs), "cta": {}}
    monkeypatch.setattr(D, "build_v2", bad_build)
    monkeypatch.setattr(N, "_contact", lambda f: None); monkeypatch.setattr(N, "_photo_sheet", lambda f, p: None)
    res = A.make(1, seed=1)
    assert res["videos"][0]["status"] == "FAILED QC" and res["videos"][0]["qc_fails"] == ["voice unclear"]
    assert not (tmp_path / "used.json").exists()


def test_plan_from_reuses_the_same_facts(monkeypatch, tmp_path):
    from production import diffshort as D
    monkeypatch.setattr(A, "BASE", tmp_path / "new"); monkeypatch.setattr(A, "USED", tmp_path / "new" / "used.json")
    monkeypatch.setattr(N, "prepare_pair", lambda p, d, t, log=print: dict(a=p["a"], b=p["b"], a_img="a", b_img="b", fact_a="", fact_b="", joke="", credits=[],
                                                                           flags=[], photo_ids=[f"{p['a']}1"], key=N.pair_key(p)))
    def ok_build(name, pairs, hook, brand, music_gain, max_sec, out_dir, cta=None, timeline=None, wall=None, speeds=None, badge="VS", marie=None):
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        return {"path": "x", "seconds": 40.0, "qc": [], "pairs_used": len(pairs), "cta": {}}
    monkeypatch.setattr(D, "build_v2", ok_build)
    monkeypatch.setattr(N, "_contact", lambda f: None); monkeypatch.setattr(N, "_photo_sheet", lambda f, p: None)
    first = A.make(1, seed=1)
    old = Path(first["summary"]).parent
    plan = A.plan_from(old)
    assert len(plan) == 1 and len(plan[0]) == 3
    monkeypatch.setattr(A, "BASE", tmp_path / "again"); monkeypatch.setattr(A, "USED", tmp_path / "again" / "used.json")
    second = A.make(1, seed=9, plan=plan)
    assert A.plan_from(Path(second["summary"]).parent) == plan
