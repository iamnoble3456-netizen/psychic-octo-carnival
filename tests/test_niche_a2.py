import json
import pytest
from pathlib import Path

from production import niche_a as N, niche_a2 as A, niches


def test_a2_is_registered_next_to_a_and_a1():
    cfg = niches.load("a2")
    assert cfg["key"] == "a2" and cfg["builder"] == "production.niche_a2" and cfg["pairs_per_video"] == 7 and cfg["format"] == "ref"
    mod = niches.builder("a2")
    assert all(callable(getattr(mod, n)) for n in ("make", "plan_from", "reset"))
    assert (Path(__file__).resolve().parents[1] / cfg["skill"]).exists()
    assert {"a", "a1", "a2"} <= set(niches.all_niches())                                # a new niche, the others stay


def test_every_pair_is_valid_checked_sourced_and_unique():
    rows = A.bank()
    chars = A.characters()
    assert len(rows) >= 312
    for r in rows:
        assert A.validate_pair(r, chars) == [], (r["x"], r["y"], A.validate_pair(r, chars))
    keys = [A.pair_key(r) for r in rows]
    assert len(keys) == len(set(keys))
    assert all(len({A.registered_domain(u) for u in r["sources"]}) >= 2 for r in rows)
    assert sum(r["debate"] for r in rows) * A.niches.load("a2")["pairs_per_video"] >= len(rows)   # enough debate rows for one per video


def test_characters_allowlist_shape():
    chars = A.characters()
    for k, v in chars.items():
        assert k == k.lower() and k == v["display"].lower(), k                          # flat dict keyed by the lowercase canonical name
        assert v["type"] in A.CHAR_TYPES


def test_registered_domain_counts_sites_not_pages():
    assert A.registered_domain("https://dictionary.apa.org/envy") == "apa.org"
    assert A.registered_domain("https://www.apa.org/topics/stress") == "apa.org"
    assert A.registered_domain("https://www.nhs.uk/mental-health/") == "nhs.uk"
    assert A.registered_domain("https://www.psy.ox.ac.uk/x") == "ox.ac.uk"
    good = dict(A.bank()[0])
    assert A.validate_pair(dict(good, sources=["https://dictionary.apa.org/a", "https://www.apa.org/b"]))     # same site twice = one source


def test_validate_pair_guards():
    good = dict(A.bank()[0])
    assert A.validate_pair(good) == []
    assert A.validate_pair(dict(good, checked=False))
    assert A.validate_pair(dict(good, char_x="Some Real Celebrity"))                    # not on the allowlist
    assert A.validate_pair(dict(good, def_x="x " * 50 + "."))                             # too long
    assert A.validate_pair(dict(good, def_x="Calm and charming, with no empathy at all"))  # no end punctuation
    assert A.validate_pair(dict(good, x="Hyperintellectualism"))                         # label too wide for its card
    assert A.validate_pair(dict(good, def_y="Hot-headed and full of hate."))             # banned spoken word
    assert A.validate_pair(dict(good, char_y=good["char_x"]))                             # one character on both cards
    # a clinical disclaimer is fine in diff/note, never in the spoken lines' banned list
    assert A.validate_pair(dict(good, note="Neither is a standalone DSM-5-TR diagnosis; both fall under ASPD.")) == []


def test_a_real_person_is_never_tied_to_a_clinical_word():
    rows = {(r["x"], r["y"]): r for r in A.bank()}
    thoreau = rows[("Loneliness", "Solitude")]
    assert A.validate_pair(thoreau) == []
    bad = A.validate_pair(dict(thoreau, y="Narcissism"))
    assert any("real person" in b for b in bad)
    flagged = dict(rows[("Confidence", "Arrogance")], real_person=True, def_y="Acting like a narcissist toward everyone.")
    assert any("real person" in b for b in A.validate_pair(flagged))


def test_intro_lines_use_the_exact_display_name():
    chars = A.characters()
    rows = {(r["x"], r["y"]): r for r in A.bank()}
    assert A.intro(rows[("Psychopath", "Sociopath")], "y", chars) == "This is a sociopath, like the Joker."
    assert A.intro(rows[("Confidence", "Arrogance")], "x", chars) == "This is confidence, like Rocky Balboa."
    assert A.intro(rows[("Introvert", "Antisocial")], "x", chars) == "This is an introvert, like Wednesday Addams."
    assert A.intro(rows[("Introvert", "Antisocial")], "y", chars) == "This is antisocial, like the Grinch."


def test_every_hook_and_sign_off_is_valid():
    cfg = niches.load("a2")
    assert len(cfg["hooks"]) >= 12 and all(A.validate_hook(h) == [] for h in cfg["hooks"])
    assert len(cfg["ctas"]) >= 12 and all(A.validate_cta(c) == [] for c in cfg["ctas"])
    assert len({c["title"] for c in cfg["ctas"]}) == len(cfg["ctas"])
    assert A.validate_hook("Look at these {x}.")


def _pairs(rows):
    chars = A.characters()
    return [dict(a=A.label(r, "x"), b=A.label(r, "y"), x=r["x"], y=r["y"], a_img="a.jpg", b_img="b.jpg", key=A.pair_key(r), credits=["c"], flags=[],
                 photo_ids=[], say_x=A.intro(r, "x", chars), say_y=A.intro(r, "y", chars), def_x=r["def_x"], def_y=r["def_y"], diff=r["diff"],
                 debate=r["debate"], sources=r["sources"], note=r.get("note", ""), who_x="X", who_y="Y") for r in rows]


def test_timeline_signature_line_every_pair_and_debate_last():
    rows = A.bank()
    deb = next(r for r in rows if r["debate"])
    rest = [r for r in rows if not r["debate"]][:3]
    pairs = _pairs([deb] + rest)                                                          # make() puts the debate row first (it survives any cut)
    cfg = niches.load("a2")
    tl = A.timeline(pairs, cfg["hooks"][0], cfg["ctas"][0])
    assert tl[0]["kind"] == "hook" and tl[0]["text"].startswith("Four ") and tl[0]["plaque"]["big"] == "4 PAIRS"
    body = [x for x in tl[1:] if x["kind"] in ("setup", "fact")]
    assert len(body) == 4 * 5
    for k in range(4):
        say_x, say_y, catch, dx, dy = body[5 * k:5 * k + 5]
        assert say_x["text"].startswith("This is") and say_y["text"].startswith("This is")
        assert catch["text"] == A.CATCH and catch["pose"] == "shrug" and catch["plaque"]["big"] == "?"
        assert [say_x["show"], say_y["show"]] == ["a", "ab"] and dx["pose"] == "left" and dy["pose"] == "right"
    assert body[-5]["pair"] == 0 and body[-5]["plaque"]["label"] == "PAIR 4 OF 4 · YOU DECIDE"     # the debate pair is spoken last
    outro = [x for x in tl if x["kind"] in ("bell", "outro")]
    assert [x["kind"] for x in outro] == ["outro"] and outro[-1]["icon"] != "subscribe"         # one line, no begging


def test_choose_puts_debate_first_and_never_repeats_a_word_stem_or_character():
    rows = A.bank()
    for seed in range(20):
        import random
        pool = rows[:]
        random.Random(seed).shuffle(pool)
        while pool:
            chosen, pool = A.choose(pool, 4)
            if len(chosen) < 2:
                break
            if any(r["debate"] for r in chosen):
                assert chosen[0]["debate"]
            stems = [A.stem(w) for r in chosen for w in (r["x"], r["y"])]
            who = [r[k].lower() for r in chosen for k in ("char_x", "char_y")]
            assert len(stems) == len(set(stems)) and len(who) == len(set(who)), (seed, stems, who)


def test_card_chip_fits_every_character_and_renders(tmp_path):
    from PIL import Image
    from production import a2_art
    for v in A.characters().values():
        assert a2_art.chip_size(v["display"]) is not None, v["display"]
    out = a2_art.make_card("the Joker", "💥", None, tmp_path / "c.jpg")
    im = Image.open(out)
    assert im.size == (a2_art.CARD_W, a2_art.CARD_H)
    assert abs(im.width / im.height - 406 / 346) < 0.01                                  # same shape as the board's photo slot: nothing is cropped


def test_art_prompts_draw_the_trait_never_the_character():
    good = dict(A.bank()[0])
    assert A.validate_pair(dict(good, art_x="the Joker laughing on a staircase")) != []          # names a character
    assert A.validate_pair(dict(good, art_y="a figure holding a sign that says RAGE")) != []      # asks for text
    assert A.validate_pair(dict(good, art_x="a close-up face of an angry man")) != []             # a face, no 'figure'
    assert A.validate_pair(dict(good, art_x="a figure " + "very " * 60 + "calm.")) != []          # too long
    assert A.validate_pair(dict(good, art_x="a figure lifting an oscar statuette")) != []         # trademark
    assert A.validate_pair({k: v for k, v in good.items() if k != "art_y"}) != []


def test_generated_art_card_and_prepare_pair_fallbacks(monkeypatch, tmp_path):
    from PIL import Image
    from production import a2_art, a2_gen as G
    art = tmp_path / "art.png"
    Image.new("RGB", (G.W, G.H), (30, 50, 40)).save(art)
    im = Image.open(a2_art.make_card("the Joker", "💥", None, tmp_path / "c.jpg", art=art))
    assert im.size == (a2_art.CARD_W, a2_art.CARD_H)
    p, chars = A.bank()[0], A.characters()
    arts = {(A.pair_key(p), "x"): [art], (A.pair_key(p), "y"): [art]}
    verdict = {"x": True, "y": False}
    monkeypatch.setattr(G, "screen_art", lambda path, term, subject: {"ok": verdict["x" if term == p["x"] else "y"], "checked": True, "why": "t"})
    monkeypatch.setattr(A, "fetch_scene", lambda *a, **k: None)
    out = A.prepare_pair(p, tmp_path / "img", set(), chars, log=lambda *a: None, arts=arts)
    assert G.LICENSE in out["credits"] and Path(out["a_img"]).exists() and (tmp_path / "img" / "psychopath_art.png").exists()
    assert any("no drawing passed" in f for f in out["flags"]) and any("chalk card" in f for f in out["flags"])   # y fell back twice
    out = A.prepare_pair(p, tmp_path / "img2", set(), chars, log=lambda *a: None, arts={})                      # ComfyUI off: old path
    assert not any("drawing" in f for f in out["flags"])


def test_art_is_generated_once_per_card_and_the_gpu_is_freed(monkeypatch, tmp_path):
    from production import a2_gen as G
    calls, freed = [], []
    monkeypatch.setattr(A, "ART_DIR", tmp_path)
    monkeypatch.setattr(G, "available", lambda: (True, ""))
    monkeypatch.setattr(G, "generate", lambda subject, dest, attempt=0, size=None, style="chalk": calls.append((subject, attempt)) or Path(dest))
    monkeypatch.setattr(G, "free", lambda: freed.append(1))
    rows = A.bank()[:2]
    arts = A.draw_arts(rows, log=lambda *a: None)
    assert len(calls) == 2 * 2 * A.ART_TRIES and len(arts) == 4 and freed == [1]
    assert len({str(p) for v in arts.values() for p in v}) == 2 * 2 * A.ART_TRIES             # distinct cache files
    monkeypatch.setattr(G, "available", lambda: (False, "ComfyUI not reachable"))
    monkeypatch.setattr(G, "ensure_running", lambda log=print, wait=0: (False, "ComfyUI not reachable"))
    with pytest.raises(G.ComfyUnavailable):                     # 2026-12-08: never a silent switch to photos
        A.draw_arts(rows, log=lambda *a: None)
    monkeypatch.setattr(G, "ALLOW_PHOTOS", True)                # only with --allow-photos
    assert A.draw_arts(rows, log=lambda *a: None) == {}
    w = G.workflow(G.prompt_for(rows[0]["art_x"]), 7)
    assert w["1"]["inputs"]["unet_name"] == G.MODEL and "no text" in w["5"]["inputs"]["text"]
    assert G.seed_for("a", 0) == G.seed_for("a", 0) != G.seed_for("a", 1)


def test_series_header_and_debate_last():
    from production import diffshort as D
    rows = A.bank()
    deb = next(r for r in rows if r["debate"])
    others = [r for r in rows if not r["debate"]][:2]
    pairs = [dict(r, a=A.label(r, "x"), b=A.label(r, "y"), say_x="x.", say_y="y.") for r in [deb] + others]
    tl = A.timeline(pairs, "Three pairs.", None)
    labels = [it["plaque"]["label"] for it in tl if it["kind"] in ("setup", "fact")]
    assert labels[0] == "PAIR 1 OF 3" and labels[5] == "PAIR 2 OF 3" and labels[-1] == "PAIR 3 OF 3 · YOU DECIDE"
    assert A.series_problems(pairs, tl) == []
    assert A.series_problems(pairs[1:], A.timeline(pairs[1:], "x", None)) == ["the final pair is not a debate row"]
    for n in range(2, 6):                                                                  # the longest label fits the plaque (600 px, 34 px font)
        assert D._font_cached(34).getlength(A.header(n, n, True)) <= 560


def test_caption_switches_follow_the_spoken_words(monkeypatch):
    from production import a2_sync, diffshort as D
    text = "Feeling exposed and judged, and wanting to hide."
    pieces, est = D.caption_plan(text, 4.0, D.CAP_SIZES)
    assert len(pieces) == 2
    # the voice says the second piece's first word at 2.9 s, later than the character estimate
    words = [w for p in pieces for w in p.split()]
    k = len(pieces[0].split())
    heard = [(a2_sync._norm(w), (i * 2.8 / k) if i < k else 2.9 + (i - k) * 0.1) for i, w in enumerate(words)]
    monkeypatch.setattr(a2_sync, "word_starts", lambda data, sr: heard)
    a2_sync.report.clear()
    got, secs = a2_sync.align(text, None, 24000, 4.0, D.CAP_SIZES)
    assert got == pieces and abs(sum(secs) - 4.0) < 1e-6
    assert abs(secs[0] - (2.9 - a2_sync.LEAD)) < 1e-6 and a2_sync.report[-1]["ok"]
    heard_bad = [("nothing", 0.1), ("matches", 0.5)]                                      # cannot match: falls back to the estimate, reported
    monkeypatch.setattr(a2_sync, "word_starts", lambda data, sr: heard_bad)
    got, secs = a2_sync.align(text, None, 24000, 4.0, D.CAP_SIZES)
    assert abs(secs[0] - est[0]) < 1e-6 and not a2_sync.report[-1]["ok"]
    assert a2_sync.align("Short line.", None, 24000, 2.0, D.CAP_SIZES) == (["Short line."], [2.0])   # one piece: nothing to time


def test_caption_switch_snaps_to_the_end_of_the_comma_pause():
    import numpy as np
    from production import a2_sync
    sr = 24000
    tone = lambda s: (0.3 * np.sin(np.arange(int(s * sr)) * 0.05)).astype("float32")
    gap = lambda s: np.zeros(int(s * sr), dtype="float32")
    # speech 1.0 s, a 0.06 s plosive gap, speech 0.5 s, a 0.30 s comma pause, speech 1.0 s -> the voice resumes at 1.86 s
    x = np.concatenate([tone(1.0), gap(0.06), tone(0.5), gap(0.30), tone(1.0)])
    ons = a2_sync.onsets(x, sr)
    assert [round(t, 2) for t, _ in ons] == [1.06, 1.86]
    assert abs(a2_sync.snap(1.5, ons, punct=True) - 1.86) < 0.011             # Whisper hears the word 0.36 s early: the pause end wins
    assert a2_sync.snap(1.0, ons, punct=False) == 1.0                         # the plosive gap is not a pause
    assert a2_sync.snap(0.3, ons, punct=True) == 0.3                          # nothing near: keep the heard time


def _patch(monkeypatch, tmp_path, build):
    from production import diffshort as D
    monkeypatch.setattr(A, "BASE", tmp_path); monkeypatch.setattr(A, "USED", tmp_path / "used.json")
    monkeypatch.setattr(A, "draw_arts", lambda rows, log=print: {})                    # never touch the real ComfyUI in tests
    def fake_prepare(p, img_dir, taken, chars, log=print, arts=None):
        return dict(a=A.label(p, "x"), b=A.label(p, "y"), a_img="a.jpg", b_img="b.jpg", key=A.pair_key(p), credits=[f"Photo for {p['x']} on Pexels"],
                    flags=[], photo_ids=[f"{p['x']}1", f"{p['y']}1"])
    monkeypatch.setattr(A, "prepare_pair", fake_prepare)
    monkeypatch.setattr(D, "build_v2", build)
    monkeypatch.setattr(N, "_contact", lambda f: None); monkeypatch.setattr(N, "_photo_sheet", lambda f, p: None)


def test_make_builds_with_sources_debate_last_and_marks_pairs_used(monkeypatch, tmp_path):
    from db import store
    seen = []
    def fake_build(name, pairs, hook, brand, music_gain, max_sec, out_dir, cta=None, timeline=None, wall=None, speeds=None, badge="VS", align=None, marie=None):
        tl = timeline(pairs, hook, cta)
        seen.append(dict(n=len(pairs), wall=wall, speeds=speeds, tl=tl, cta=cta, pairs=pairs, gain=music_gain))
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        return {"path": "x", "seconds": 55.0, "qc": [], "pairs_used": len(pairs), "cta": {"title": cta["title"], "lines": []}}
    _patch(monkeypatch, tmp_path, fake_build)
    before = store.conn().execute("SELECT COUNT(*) FROM posts").fetchone()[0]
    res = A.make(1, seed=3)
    v = res["videos"][0]
    assert v["status"] == "OK" and seen[0]["n"] == A.niches.load("a2")["pairs_per_video"] and seen[0]["wall"] == "WHAT'S THE DIFFERENCE?"
    assert seen[0]["pairs"][0]["debate"]
    assert seen[0]["gain"] == 0                                                      # reference format: no background music
    meta = json.loads((tmp_path / res["date"] / "01" / "meta.json").read_text(encoding="utf-8"))
    assert meta["marie"] == []                                                       # a solo Short says so
    assert meta["pairs"][-1]["debate"] and len(meta["title"]) <= 100 and meta["category"] == "Education"
    assert meta["pinned_comment"] and "wrong" in meta["pinned_comment"]
    for p in meta["pairs"]:
        assert p["sources"][0] in meta["description"]
    assert "not diagnoses" in meta["description"]
    used = json.loads((tmp_path / "used.json").read_text(encoding="utf-8"))
    assert len(used["pairs"]) == A.niches.load("a2")["pairs_per_video"] and len(used["hooks"]) == 1
    res2 = A.make(1, seed=4)
    meta2 = json.loads((tmp_path / res["date"] / "02" / "meta.json").read_text(encoding="utf-8"))
    assert not set(used["pairs"]) & {p["key"] for p in meta2["pairs"]}
    assert store.conn().execute("SELECT COUNT(*) FROM posts").fetchone()[0] == before    # review only: nothing queued


def test_bank_runs_out_honestly_and_failed_qc_keeps_pairs(monkeypatch, tmp_path):
    def bad_build(name, pairs, hook, brand, music_gain, max_sec, out_dir, cta=None, timeline=None, wall=None, speeds=None, badge="VS", align=None, marie=None):
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        return {"path": "x", "seconds": 50.0, "qc": [{"severity": "fail", "detail": "voice unclear"}], "pairs_used": len(pairs), "cta": {}}
    _patch(monkeypatch, tmp_path, bad_build)
    res = A.make(1, seed=1)
    assert res["videos"][0]["status"] == "FAILED QC" and not (tmp_path / "used.json").exists()
    monkeypatch.setattr(A, "bank", lambda: [])
    res = A.make(1, seed=1)
    assert res["videos"][0]["status"] == "FAILED" and "exhausted" in res["videos"][0]["why"]


def test_plan_from_reuses_the_same_pairs(monkeypatch, tmp_path):
    def ok_build(name, pairs, hook, brand, music_gain, max_sec, out_dir, cta=None, timeline=None, wall=None, speeds=None, badge="VS", align=None, marie=None):
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        return {"path": "x", "seconds": 40.0, "qc": [], "pairs_used": len(pairs), "cta": {}}
    _patch(monkeypatch, tmp_path / "new", ok_build)
    first = A.make(1, seed=1)
    plan = A.plan_from(Path(first["summary"]).parent)
    assert len(plan) == 1 and len(plan[0]) == A.niches.load("a2")["pairs_per_video"]
    monkeypatch.setattr(A, "BASE", tmp_path / "again"); monkeypatch.setattr(A, "USED", tmp_path / "again" / "used.json")
    second = A.make(1, seed=9, plan=plan)
    assert sorted(A.plan_from(Path(second["summary"]).parent)[0]) == sorted(plan[0])


def test_reference_format_has_no_hook_no_signoff_one_sentence_per_pair():
    """The reference Short (65 s, 7 pairs): frame 0 is 'This is a X.', then Y, 'So what's the difference?', ONE sentence; nothing else."""
    chars = A.characters()
    rows = {(r["x"], r["y"]): r for r in A.bank()}
    r = rows[("Psychopath", "Sociopath")]
    assert A.intro(r, "x", chars, like=False) == "This is a psychopath." and A.intro(r, "y", chars, like=False) == "This is a sociopath."
    pairs = [dict(r, key=A.pair_key(r), a="Psychopath", b="Sociopath", say_x="This is a psychopath.", say_y="This is a sociopath.", debate=False)]
    tl = A.timeline_ref(pairs, "ignored", None)
    assert [x["kind"] for x in tl] == ["setup", "setup", "setup", "fact", "fact"]           # no hook, no outro
    assert [x["show"] for x in tl] == ["a", "ab", "ab", "ab", "ab"] and tl[2]["text"] == A.CATCH
    assert tl[3]["text"].startswith("Psychopaths are usually") and tl[4]["text"].startswith("while sociopaths")   # one sentence, split at ", while"
    from production import diffshort as D
    assert D.focus_of(tl[3]) == "a" and D.focus_of(tl[4]) == "b"                         # card A is up for its half, then card B pops up
    for k in ("psychopath|sociopath", "egoist|narcissist", "arrogance|confidence", "manipulation|persuasion", "love|obsession",
              "fear|respect", "antisocial|introvert"):
        assert ", while " in A.one_sentence({"key": k, "def_x": "a.", "def_y": "b."})


def test_reference_format_points_with_the_turned_pose_and_writes_4k():
    """2026-12-19 (the human): he cannot face the front while pointing; the Short must come in 4K quality."""
    from production import diffshort as D, profpose
    assert D.BOARD_POSE == "board_glance" and profpose.has(D.BOARD_POSE) and profpose.talks(D.BOARD_POSE)   # turned body, lip-synced face
    assert not profpose.talks("board_point") and not profpose.talks("board_present")                     # turned faces: no pasted mouth
    r = next(r for r in A.bank() if (r["x"], r["y"]) == ("Psychopath", "Sociopath"))
    pairs = [dict(r, key=A.pair_key(r), a="Psychopath", b="Sociopath", say_x="This is a psychopath.", say_y="This is a sociopath.")]
    tl = A.timeline_ref(pairs, "", None)
    assert [x.get("stick", False) for x in tl] == [True, True, False, True, True]          # every line about a card points at it
    assert [x["pose"] for x in tl if x.get("stick")] == ["left", "right", "left", "right"]
    import inspect; assert "N.save_4k(folder, meta)" in inspect.getsource(A.make)                    # 4K copy for every Short


def test_a_character_card_never_falls_back_to_a_stranger_photo(tmp_path, monkeypatch):
    """2026-12-19: the vision check read Draco's tie crest as a logo and the card became a stock photo of a real man labelled Draco."""
    from production import a2_art, a2_gen
    monkeypatch.setattr(a2_gen, "screen_character", lambda c, who: {"checked": True, "ok": False, "why": "a logo"})
    monkeypatch.setattr(a2_art, "still_for", lambda who: None)
    monkeypatch.setattr(a2_art, "make_still_card", lambda src, dst: dst)
    monkeypatch.setattr(A, "pick_photo", lambda *a, **k: (_ for _ in ()).throw(AssertionError("photo used")), raising=False)
    r = next(r for r in A.bank() if (r["x"], r["y"]) == ("Confidence", "Arrogance"))
    p = dict(r, key=A.pair_key(r))
    arts = {(A.pair_key(r), "yc"): [tmp_path / "draco.png"], (A.pair_key(r), "xc"): [tmp_path / "rocky.png"]}
    out = A.prepare_pair(p, tmp_path, set(), A.characters(), log=lambda *_: None, arts=arts)
    assert out["a_img"].endswith("_card.jpg") and out["b_img"].endswith("_card.jpg")
    assert any("eyeball it" in f for f in out["flags"])


def test_a_named_character_never_becomes_a_stock_photo(tmp_path, monkeypatch):
    """2026-12-21: no cartoon of McGonagall passed, so a stock photo of real students was labelled with that name. Icon card instead."""
    from production import a2_art, a2_gen, niche_a2 as A
    r = A.bank()[0]
    monkeypatch.setattr(a2_art, "still_for", lambda who: None)
    monkeypatch.setattr(a2_gen, "screen_character", lambda c, who: {"checked": True, "ok": False, "why": "does not look like the character"})
    monkeypatch.setattr(A, "fetch_scene", lambda *a, **k: (_ for _ in ()).throw(AssertionError("a stock photo was fetched")))
    photos = []
    monkeypatch.setattr(a2_art, "make_card", lambda who, icon, photo, dest, art=None: photos.append(photo) or dest)
    arts = {(A.pair_key(r), s + "c"): [tmp_path / "x.png"] for s in "xy"}
    p = A.prepare_pair(r, tmp_path, set(), A.characters(), lambda *a: None, arts=arts)
    assert photos == [None, None] and p["photo_ids"] == []
    assert all("clearer look" in f for f in p["flags"])


def test_reference_format_always_pops_the_second_card():
    """2026-12-22: pairs without a hand-written sentence kept card A up while B was explained. Every bank pair must point at A, then B."""
    from production import niche_a2 as A
    for r in A.bank():
        p = dict(r, key=A.pair_key(r), a=r["x"], b=r["y"], say_x="This is x.", say_y="This is y.")
        facts = [i for i in A.timeline_ref([p], "") if i["kind"] == "fact"]
        assert [f["pose"] for f in facts] == ["left", "right"], A.pair_key(r)
