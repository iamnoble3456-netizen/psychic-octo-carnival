"""Character asset library: catalog rules, fallback resolution, offline importer, providers that skip cleanly."""
import json
import subprocess

import numpy as np
import pytest
from PIL import Image, ImageDraw

from production.assets import catalog, importer, providers
from production.assets.providers import inbox, viggle_api


@pytest.fixture
def lib(tmp_path, monkeypatch):
    """Library folders in a temp dir; the real catalog; the prof's sheet rig still visible as his legacy fallback."""
    monkeypatch.setattr(catalog, "RIG", tmp_path / "rig")
    monkeypatch.setattr(catalog, "ACTIONS", tmp_path / "actions")
    monkeypatch.setattr(importer, "RAW", tmp_path / "raw")
    monkeypatch.setattr(importer, "ref_height", lambda char: 300)
    return tmp_path


def figure(x: int, h: int = 300, size=(360, 520), arm: int = 0) -> Image.Image:
    """A green-screen 'person': dark outline, white coat, black skirt; feet on y = 470."""
    im = Image.new("RGB", size, (0, 255, 0))
    d = ImageDraw.Draw(im)
    top = 470 - h
    d.ellipse((x - 40, top, x + 40, top + 80), fill=(240, 210, 180), outline=(46, 33, 28), width=4)
    d.rectangle((x - 50, top + 80, x + 50, 470), fill=(245, 245, 245), outline=(46, 33, 28), width=4)
    d.rectangle((x - 50, top + 200, x + 50, 470), fill=(30, 30, 35), outline=(46, 33, 28), width=4)
    if arm:
        d.line((x + 50, top + 110, x + 50 + arm, top + 90), fill=(46, 33, 28), width=10)
    return im


def clip(path, frames, fps=12):
    d = path.parent / "frames"
    d.mkdir(exist_ok=True)
    for i, f in enumerate(frames):
        f.save(d / f"{i:04d}.png")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", str(fps), "-i", str(d / "%04d.png"), "-c:v", "libx264", "-crf", "12",
                    "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


# ---------------------------------------------------------------- catalog

def test_catalog_is_consistent():
    assert catalog.problems() == []


def test_every_item_of_both_characters_resolves_to_a_root_without_loops():
    cat = catalog.load()
    for ch in catalog.chars():
        for iid, it in catalog.items(ch).items():
            seen, cur = [], iid
            while cur is not None:
                assert cur not in seen
                seen.append(cur)
                cur = catalog.items(ch)[cur].get("fallback")
            assert seen[-1] in cat["roots"], (ch, iid, seen)


def test_problems_catch_bad_fallbacks():
    cat = json.loads(catalog.CATALOG.read_text(encoding="utf-8"))
    cat["items"].append({"id": "x1", "kind": "still", "uses": ["teach"], "fallback": "x2"})
    cat["items"].append({"id": "x2", "kind": "still", "uses": ["teach"], "fallback": "x1"})
    cat["items"].append({"id": "x3", "kind": "still", "uses": ["teach"], "fallback": "walk_in"})
    cat["items"].append({"id": "x4", "kind": "still", "uses": ["dance"], "fallback": "idle"})
    bad = "\n".join(catalog.problems(cat))
    assert "loop" in bad and "cannot fall back to action" in bad and "unknown use 'dance'" in bad


def test_resolve_walks_fallbacks_and_rejects_unknown_ids(lib):
    used, p = catalog.resolve("prof", "facepalm")          # not baked -> think2 (his sheet rig)
    assert used == "think2" and p.name == "think2.png"
    with pytest.raises(KeyError):
        catalog.resolve("prof", "moonwalk")
    with pytest.raises(FileNotFoundError):                 # nothing of Marie's in the temp library
        catalog.resolve("marie", "idle")
    assert catalog.check_ids("marie", ["idle", "moonwalk"]) == ["marie: 'moonwalk' is not in the pose catalog"]


def test_character_only_items():
    assert "hip_bump" in catalog.items("marie") and "hip_bump" not in catalog.items("prof")
    assert "run_back_in" in catalog.items("prof") and "run_back_in" not in catalog.items("marie")


# ---------------------------------------------------------------- importer

def test_import_action_keys_scales_and_keeps_raw(lib, tmp_path):
    src = clip(tmp_path / "walk.mp4", [figure(100 + 10 * i) for i in range(12)])
    d = importer.import_action("prof", "walk_in", src, {"provider": "test"})
    frames, meta = importer.load_action(d)
    assert meta["frames"] == len(frames) == 12 and meta["fps"] == pytest.approx(12, abs=0.1)
    assert (lib / "raw" / "prof" / "walk_in.mp4").exists() and (lib / "raw" / "prof" / "walk_in.json").exists()
    a0 = np.array(frames[0])
    assert a0[0, 0, 3] == 0 and a0[..., 3].max() == 255                     # green gone, figure solid
    assert (a0[..., 1].astype(int) - np.maximum(a0[..., 0], a0[..., 2]) > 40)[a0[..., 3] > 200].mean() < 0.01   # no green spill
    hs = [importer.bbox(np.array(f))[3] - importer.bbox(np.array(f))[1] for f in frames]
    assert all(abs(h - 300) <= 6 for h in hs)                               # one scale, at the character height
    feet = {importer.foot(np.array(f))[1] for f in frames}
    assert max(feet) - min(feet) <= 2                                       # feet on one baseline
    assert catalog.resolve("prof", "walk_in")[0] == "walk_in"


def test_still_from_clip_picks_the_sharp_frame(lib, tmp_path):
    frames = [figure(180, arm=60) for _ in range(9)]
    frames = [f.filter(__import__("PIL.ImageFilter", fromlist=["x"]).GaussianBlur(4)) if i != 6 else f for i, f in enumerate(frames)]
    src = clip(tmp_path / "pt.mp4", frames)
    f = importer.import_still("prof", "point_down", src, {"provider": "test"}, at=0.7)
    meta = json.loads(f.with_suffix(".json").read_text(encoding="utf-8"))
    assert meta["source"]["frame"] == 6 and not meta["approved"]
    assert catalog.resolve("prof", "point_down")[0] == "point_down"


def test_single_picture_of_a_bent_pose_is_refused(lib, tmp_path):
    p = tmp_path / "bow.png"
    figure(180).save(p)
    with pytest.raises(ValueError):
        importer.import_still("marie", "bow", p, {"provider": "test"})


def test_still_derived_from_baked_action_and_approve(lib, tmp_path):
    src = clip(tmp_path / "ph.mp4", [figure(180, arm=10 * i) for i in range(10)])
    importer.import_action("marie", "phone_pickup", src, {"provider": "test"})
    f = importer.still_from_action("marie", "phone_ear")
    assert f.exists() and catalog.status("marie")
    importer.approve("marie", "phone_ear")
    row = next(r for r in catalog.status("marie") if r["id"] == "phone_ear")
    assert row["have"] and row["approved"]


def test_keep_figure_drops_specks():
    t = np.zeros((200, 200, 4), "uint8")
    t[40:180, 60:140] = 255
    t[5:8, 5:8] = 255
    out = importer.keep_figure(t)
    assert out[6, 6, 3] == 0 and out[100, 100, 3] == 255


# ---------------------------------------------------------------- providers

def test_viggle_needs_a_key(monkeypatch):
    monkeypatch.setattr(viggle_api, "_key", lambda: None)
    assert viggle_api.available() == (False, "VIGGLE_API_KEY not set")
    names = [n for n, ok, _ in providers.report()]
    assert names[0] == "inbox" and "viggle_api" in names and not any("wan" in n or "comfy" in n for n in names)


def test_inbox_import(lib, tmp_path, monkeypatch):
    from production import assets
    monkeypatch.setattr(inbox, "INBOX", tmp_path / "inbox")
    (tmp_path / "inbox" / "marie").mkdir(parents=True)
    clip(tmp_path / "inbox" / "marie" / "nodding.mp4", [figure(180) for _ in range(6)])
    (tmp_path / "inbox" / "marie" / "nodding.json").write_text('{"by": "viggle mcp"}', encoding="utf-8")
    done = assets.import_inbox(log=lambda *a: None)
    assert len(done) == 1 and inbox.pending() == []
    assert not (tmp_path / "inbox" / "marie" / "nodding.json").exists()
    meta = json.loads((done[0] / "meta.json").read_text(encoding="utf-8"))
    assert meta["source"] == {"provider": "inbox", "by": "viggle mcp"}


def test_runtime_never_imports_providers():
    """Video builders read the library; making assets (network, GPU) stays out of the build path."""
    import pathlib
    for f in ("production/niche_a2_long.py", "production/stage.py", "production/assets/catalog.py"):
        src = pathlib.Path(f).read_text(encoding="utf-8")
        assert "providers" not in src and "viggle" not in src.lower().replace("viggle-free", "")


# ---------------------------------------------------------------- Marie's drawn-mouth rig

def test_marie_mouths_change_only_the_mouth():
    from production import rig
    r = rig.rig("marie")
    found = [p for p, e in r["poses"].items() if e["mouth"]]
    assert "idle" in found and len(found) >= 10                          # hand-over-mouth poses may have none
    base = np.array(rig.compose("marie", "idle", "rest"))
    x0, y0, x1, y1 = r["poses"]["idle"]["mouth"]
    w = x1 - x0
    for v in ("a", "o", "mbp", "ee"):
        out = np.array(rig.compose("marie", "idle", v))
        assert out.shape == base.shape
        diff = np.abs(out.astype(int) - base.astype(int)).sum(axis=2) > 12
        ys, xs = np.where(diff)
        assert diff.sum() > 50, v
        assert xs.min() >= x0 - w * 0.5 and xs.max() <= x1 + w * 0.5, v       # nothing outside the mouth area moves
        assert ys.min() >= y0 - w * 0.4 and ys.max() <= y1 + w * 0.6, v


def test_open_mouth_is_dark_inside():
    from production import rig
    m = np.array(rig.draw("a", 90))
    dark = (m[..., 3] > 200) & (m[..., :3].sum(axis=2) < 260)
    assert dark.sum() > 300 and np.array(rig.draw("mbp", 90))[..., 3].sum() < m[..., 3].sum()


def test_prof_rig_unchanged_path():
    """The prof keeps his own drawn mouth chart through teacher2 (old videos rebuild identically)."""
    from production import rig, teacher2
    a = np.array(rig.compose("prof", "idle", "a"))
    b = np.array(teacher2.compose("idle", "a"))
    assert (a == b).all()


def test_sheet_plan_is_consistent_and_prompts_are_complete():
    import json
    from production.assets import sheets
    cat = sheets.load()
    assert sheets.problems(cat) == []
    p = sheets.prompt(sheets.sheet("P08", cat), cat)
    assert "#00FF00" in p and "answering" in p and "no logos" in p and "sprite sheet" in p
    acts = json.loads((sheets.S.ROOT / "config" / "duo_activities.json").read_text(encoding="utf-8"))
    ids = {s["id"] for s in cat["sheets"]}
    assert len({a["id"] for a in acts["activities"]}) == len(acts["activities"])
    for a in acts["activities"]:
        assert set(a["sheets"]) <= ids, a["id"]


def test_no_green_things_on_green_screen_sheets():
    """Anything green is keyed out with the background (M12's green flask came out empty): no frame may ask for it."""
    import re
    from production.assets import sheets
    cat = sheets.load()
    for s in cat["sheets"]:
        for fid, desc in s["frames"]:
            assert not re.search(r"\bgreen\b", desc, re.I), f"{s['id']}/{fid} asks for something green"
    assert "Nothing in the figures or objects is green" in sheets.prompt(sheets.sheet("M12", cat))


def test_redo_sheets_say_why_and_keep_bonus_poses():
    """A sheet sent back shows the reason on its own page; good poses from the old take stay in the catalog."""
    from production.assets import catalog, sheets
    cat = sheets.load()
    assert not sheets.problems(cat)
    red = next(s for s in cat["sheets"] if s.get("missing"))                  # any sheet still waiting for a figure
    assert red["status"].startswith("redo: ")
    page = sheets.sheet_md(red, cat)
    fid = next(iter(red["missing"]))
    assert "Do not make this sheet again" in page and f"`{fid}`" in page
    assert all("ear" in d.lower() for _, d in sheets.sheet("M08", cat)["frames"])   # the phone in all 5
    items = {it["id"] for it in catalog.load()["items"]}
    assert {"talk_hands", "late_tap", "phone_2", "phone_5"} <= items
    assert "**REDO**" in sheets.index_md(cat)


def test_take_only_chosen_figures_from_a_redo(tmp_path, monkeypatch):
    """--only imports just the named figures of another take; the rest of the sheet is untouched; a wrong id is refused."""
    import pytest
    from production.assets import sheets
    with pytest.raises(ValueError):
        sheets.import_sheet("M03", path=sheets.INBOX / "M03.png", only=["no_such_pose"])
    saved = []
    from production.assets import importer
    monkeypatch.setattr(importer, "save_still", lambda char, fid, *a, **k: saved.append(fid) or tmp_path / f"{fid}.png")
    monkeypatch.setattr(importer, "keep_raw", lambda *a, **k: tmp_path / "raw.png")
    sheets.import_sheet("M03", path=sheets.INBOX / "redo" / "M03_v2.png", only=["laugh"], log=lambda *a: None)
    assert saved == ["laugh"]


def test_walk_frames_one_and_three_must_differ():
    """No loop exemption: a walk whose figure 3 copies figure 1 is flagged (M06 v3: 0.95)."""
    from production.assets import sheets
    info = sheets.inspect("M06", sheets.INBOX / "redo" / "M06_v3.png")
    assert any("figures 1 and 3" in p for p in info["problems"])


def test_prompts_work_pasted_alone_in_one_go():
    """The human pastes the prompt into Nano Banana Pro on Viggle and attaches nothing, and cannot keep regenerating: every prompt
    describes the character in words, quotes no speech (the model wrote 'Hello!' on M08), asks for nothing green or see-through,
    and every stride pair is told apart by what is visible, not by left/right of the body."""
    import re
    from production.assets import sheets
    cat = sheets.load()
    for s in cat["sheets"]:
        p = sheets.prompt(s, cat)
        page = sheets.sheet_md(s, cat)
        assert "attach" not in p.lower(), s["id"]
        assert "Nothing. Paste only the prompt" in page, s["id"]
        assert not re.search(r"'[A-Za-z][^']*[!?.]'", p), (s["id"], "quoted speech")
        assert "regenerat" not in page.lower() and "generate again" not in page.lower(), s["id"]
        assert "never see-through" in p and "No speech bubbles" in p
    prof = sheets.prompt(sheets.sheet("P01", cat), cat)
    assert "BALD on top" in prof and "THICK dark-brown frames" in prof and "two buttons" in prof
    for sid in ("M06", "P07"):
        fr = dict(sheets.sheet(sid, cat)["frames"])
        assert "NEAR arm swings BACK" in fr["walk_1"] and "crosses IN FRONT" in fr["walk_3"]
    for sid in ("M07", "P14"):
        fr = dict(sheets.sheet(sid, cat)["frames"])
        assert "crosses IN FRONT" in fr["run_3"]
    run_4 = dict(sheets.sheet("M07", cat)["frames"])["run_4"]
    assert "touch her lips" in run_4 and "NOT at her ear" in run_4   # the look-back failed 4 takes: she now looks ahead


def test_wrong_figures_are_noted_and_made_together(tmp_path, monkeypatch):
    """A wrong figure is not made again on its own sheet (each try costs a credit): it is noted, and `assets redo` puts all the
    noted figures on as few combined sheets as fit, one sheet's figures together (the steps of a walk must differ side by side)."""
    import json
    from production.assets import sheets
    cat = sheets.load()
    monkeypatch.setattr(sheets, "REDO_FILE", tmp_path / "redo.json")
    noted = sheets.missing(cat)
    assert ("M09", "marie", "tray_walk_3") in noted
    plan = sheets.plan_redo(cat)
    noted = sheets.missing(cat, now=True)                                       # figures held for later wait
    assert sum(len(b["figures"]) for b in plan) == len(noted)
    for ch in {c for _, c, _ in noted}:                                         # the fewest sheets, per character
        n = sum(1 for _, c, _ in noted if c == ch)
        assert sum(1 for b in plan if b["char"] == ch) == -(-n // sheets.PER_REDO)
    assert all(len(b["figures"]) <= sheets.PER_REDO for b in plan)
    from collections import Counter
    big = Counter(sid for sid, _, _ in noted).most_common(1)[0][0]             # the sheet with the most noted figures
    group = [b["id"] for b in plan for sid, _ in b["figures"] if sid == big]
    assert len(set(group)) == 1                                                # one sheet's figures together
    assert json.loads((tmp_path / "redo.json").read_text())["batches"] == plan
    src, fid = plan[0]["figures"][0]                                           # any planned figure
    bid = plan[0]["id"]
    s = sheets.sheet(bid, cat)
    p = sheets.prompt(s, cat)
    assert s["batch"] and s["origin"][fid] == src
    assert "NOT one movement" in p and dict(sheets.sheet(src, cat)["frames"])[fid][:40] in p
    assert "attach" not in p.lower() and "never see-through" in p
    page = sheets.sheet_md(s, cat)
    assert "redo/" + bid + ".png" in page and "last time" in page
    assert "Do not make this sheet again" in sheets.sheet_md(sheets.sheet(src, cat), cat)
    assert "Noted for the combined redo" in sheets.index_md(cat) and bid in sheets.index_md(cat)


def test_a_noted_figure_must_stand_alone():
    """On a combined sheet the figure numbers change, so a noted figure may not say 'figure 1'; every note says why."""
    from production.assets import sheets
    cat = sheets.load()
    s = sheets.sheet("M11", cat)
    s["missing"] = {"bow_3": {"why": "shallow"}}
    s["frames"] = [[f, d + " As low as in figure 1." if f == "bow_3" else d] for f, d in s["frames"]]
    assert any("another figure by number" in b for b in sheets.problems(cat))
    s["missing"] = {"bow_3": {}}
    assert any("needs" in b for b in sheets.problems(cat))


def test_importing_a_combined_sheet_marks_figures_made(tmp_path, monkeypatch):
    """A figure taken from a combined sheet is no longer missing on its own sheet; the last one makes that sheet done."""
    import json, shutil
    from production.assets import importer, sheets
    f = tmp_path / "sheets.json"
    cat = json.loads(sheets.FILE.read_text(encoding="utf-8"))           # the three figures noted, whatever the live data says
    for s in cat["sheets"]:
        fid = {"M07": "run_4", "M10": "bump", "M11": "bow_3"}.get(s["id"])
        if fid:
            s["missing"], s["status"] = {fid: {"why": "test"}}, "redo: test"
    f.write_text(json.dumps(cat), encoding="utf-8")
    monkeypatch.setattr(sheets, "FILE", f)
    monkeypatch.setattr(sheets, "REDO_FILE", tmp_path / "redo.json")
    sheets.REDO_FILE.write_text(json.dumps({"batches": [{"id": "R9", "char": "marie",
                                                          "figures": [["M07", "run_4"], ["M10", "bump"], ["M11", "bow_3"]]}]}))
    monkeypatch.setattr(importer, "save_still", lambda char, fid, *a, **k: tmp_path / f"{fid}.png")
    monkeypatch.setattr(importer, "keep_raw", lambda *a, **k: tmp_path / "raw.png")
    monkeypatch.setattr(sheets, "split", lambda img, n, **k: [np.zeros((300, 120, 4), "uint8") + 255] * n)
    monkeypatch.setattr(sheets, "_bake", lambda s, fid, *a, **k: tmp_path / f"{fid}.png")
    from PIL import Image
    pic = sheets.INBOX / "redo" / "R9_test.png"
    Image.new("RGB", (64, 36), (0, 255, 0)).save(tmp_path / "R9.png")
    monkeypatch.setattr(sheets, "INBOX", tmp_path)
    sheets.import_sheet("R9", path=tmp_path / "R9.png", only=["run_4", "bow_3"], log=lambda *a: None)
    cat = sheets.load()
    m07, m10, m11 = (sheets.sheet(x, cat) for x in ("M07", "M10", "M11"))
    assert m07["status"] == "done" and "missing" not in m07 and m07["takes"]["run_4"] == "R9.png"
    assert m11["status"] == "done"
    assert "bump" in m10["missing"] and m10["status"].startswith("redo: ")
    assert sheets.batch_sheet("R9", cat)["status"] == ""
    assert not pic.exists()


def test_keep_loose_sheets_keep_their_loose_bits_when_baked(tmp_path, monkeypatch):
    """M12's flask bubbles are separate shapes: the cut keeps them for keep_loose sheets, and the bake must not drop them again."""
    from production.assets import sheets
    got = {}
    monkeypatch.setattr(importer, "save_still", lambda char, fid, t, *a, **k: got.setdefault(fid, t) is None or tmp_path / "x.png")
    t = np.zeros((400, 200, 4), "uint8")
    t[100:390, 40:160] = (240, 240, 240, 255)                       # the figure
    t[20:44, 150:174] = (150, 60, 200, 255)                          # a bubble, apart from it
    for loose in (False, True):
        sheets._bake({"char": "marie", "keep_loose": loose}, f"f{loose}", t.copy(), 1.0, {}, None, log=lambda *a: None)
    def bubble(a):
        return a[: a.shape[0] // 6, ..., 3].max()
    assert bubble(got["fTrue"]) > 200 and bubble(got["fFalse"]) < 50


def test_pinholes_in_the_drawing_are_filled_not_inked():
    """A few half-keyed pixels inside her hair (M14 yawn) were baked into a dark square; a real gap stays open."""
    from production.assets import sheets
    t = np.zeros((200, 200, 4), "uint8")
    t[20:180, 20:180] = (240, 240, 240, 255)
    t[60:62, 60:62, 3] = 90                                          # pinhole
    t[100:140, 100:140] = (42, 46, 20, 0)                            # a real gap (1600 px): the keyed screen shows, dark
    f = sheets.fill_pinholes(t)
    assert (f[60:62, 60:62, 3] == 255).all() and (f[60:62, 60:62, :3] == 240).all()
    assert (f[100:140, 100:140, 3] == 0).all()


def test_pick_figures_from_a_sheet_where_others_fused(tmp_path, monkeypatch):
    """P03: figures 3-5 touched and fused into one shape; --pick takes figures 1 and 2 from their own shapes."""
    from production.assets import sheets
    saved = []
    monkeypatch.setattr(importer, "save_still", lambda char, fid, *a, **k: saved.append(fid) or tmp_path / f"{fid}.png")
    monkeypatch.setattr(importer, "keep_raw", lambda *a, **k: tmp_path / "raw.png")
    sheets.import_sheet("P03", pick={"think": 1, "think2": 2}, log=lambda *a: None)
    assert saved == ["think", "think2"]
    with pytest.raises(ValueError):
        sheets.import_sheet("P03", pick={"think": 9}, log=lambda *a: None)
    assert "wide strip of empty green" in sheets.prompt(sheets.sheet("P03"))


def test_figures_held_for_later_stay_off_the_next_combined_sheets(tmp_path, monkeypatch):
    """The human had 7 credits left: the important figures go first, the rest wait (marked "later")."""
    from production.assets import sheets
    monkeypatch.setattr(sheets, "REDO_FILE", tmp_path / "redo.json")
    cat = sheets.load()
    held = {(sid, fid) for sid, _, fid in sheets.missing(cat) if sheets.sheet(sid, cat)["missing"][fid].get("later")}
    assert held and len(sheets.missing(cat, now=True)) == len(sheets.missing(cat)) - len(held)
    planned = {tuple(f) for b in sheets.plan_redo(cat) for f in b["figures"]}
    assert planned and not planned & held
    for b in sheets.redo_batches():                      # a view shared by every figure is said once, in the rules
        s = sheets.batch_sheet(b["id"], cat)
        if s["one_view"]:
            assert sum(sheets.prompt(s, cat).count(v) for v in sheets.VIEW_SHORT.values() if v) == 1


def test_green_cast_spots_inside_the_drawing_are_recoloured_but_not_his_highlights():
    """R1 laugh: a gap between hand and trousers kept a screen cast. A green-cast spot inside the drawing takes the colour around
    it; a khaki highlight (his trousers) is left alone unless a recorded touch-up box covers it; the outer edge is never touched."""
    from production.assets import sheets
    t = np.zeros((60, 60, 4), "uint8")
    t[5:55, 5:55] = (60, 40, 30, 255)
    t[20:23, 20:23] = (80, 110, 40, 255)                             # green cast inside
    t[30:33, 30:40] = (150, 140, 95, 255)                            # khaki highlight
    f = sheets.green_cast_spots(t)
    assert (f[21, 21, :3] == (60, 40, 30)).all() and (f[31, 35, :3] == (150, 140, 95)).all()
    f = sheets.green_cast_spots(t, khaki_boxes=[[28, 28, 42, 35]])
    assert (f[31, 35, :3] == (60, 40, 30)).all()
    assert "prof/laugh" in sheets.load()["touchups"]


def test_a_figure_facing_the_wrong_way_is_mirrored_on_import(tmp_path, monkeypatch):
    """R3 bow_2 faced left: --flip mirrors it (the human agreed); a wrong id is refused."""
    from production.assets import sheets
    got = {}
    monkeypatch.setattr(sheets, "_bake", lambda s, fid, t, *a, **k: got.update({fid: t}) or tmp_path / f"{fid}.png")
    monkeypatch.setattr(sheets, "_mark_made", lambda *a, **k: None)
    monkeypatch.setattr(importer, "keep_raw", lambda *a, **k: tmp_path / "raw.png")
    sheets.import_sheet("P06", only=["steeple"], log=lambda *a: None)
    plain = got.pop("steeple")
    sheets.import_sheet("P06", only=["steeple"], flip={"steeple"}, log=lambda *a: None)
    assert (got["steeple"] == plain[:, ::-1]).all()
    with pytest.raises(ValueError):
        sheets.import_sheet("P06", flip={"no_such_pose"}, log=lambda *a: None)
