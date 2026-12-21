"""stopscroll CLI. Run: .venv\\Scripts\\python cli.py <command>"""
import argparse
import json
import sys
from pathlib import Path

from config import settings as S
from db import store
from ingestion import sources


def cmd_ingest(a):
    from ingestion import queries
    c = store.conn()
    if a.plan or not a.query:
        titles = [r["title"] or "" for r in c.execute("SELECT title FROM clips WHERE state NOT IN ('REJECTED')")]
        print("next best queries (least-represented species first):")
        for q, why in queries.plan_queries(titles, queries.done_pairs(c), k=a.n if a.plan else 8):
            print(f"  {q:<28}  ({why})")
        return
    names = list(sources.ADAPTERS) if a.source == "all" else [a.source]
    for name in names:
        found = new = ver = held = 0
        try:
            for cand in sources.ADAPTERS[name](a.query, a.n, page=a.page, portrait=a.portrait):
                found += 1
                try:
                    cid, res = sources.fetch(c, cand)
                except Exception as e:  # keep going on one bad clip
                    cid, res = None, f"error: {e}"
                new += res in ("RIGHTS_VERIFIED", "RIGHTS_HOLD")
                ver += res == "RIGHTS_VERIFIED"
                held += res == "RIGHTS_HOLD"
                print(f"[{name}] {cand['title'][:60]!r} -> id={cid} {res}")
        except Exception as e:
            print(f"[{name}] source failed: {e}")
        queries.log(c, name, a.query, a.page, found, new, ver, held)


def cmd_triage(a):
    """Cheap measurements before the human-judgement step: too short, near-static, people/brand words. Prints keep/reject."""
    from ingestion import queries
    c = store.conn()
    rows = [c.execute("SELECT * FROM clips WHERE id=?", (i,)).fetchone() for i in a.ids] if a.ids else \
        c.execute("SELECT * FROM clips WHERE state='RIGHTS_VERIFIED' ORDER BY id").fetchall()
    for r in rows:
        verdict, why = queries.triage(r)
        print(f"#{r['id']:<4}{verdict:<7}{r['duration']:>6.1f}s  {why:<28} {r['title'][:50]}")


def cmd_status(a):
    c = store.conn()
    print("clips by state:")
    for r in c.execute("SELECT state, COUNT(*) n FROM clips GROUP BY state"):
        print(f"  {r['state']:<18}{r['n']}")
    try:
        from publish import queue
        d, info = queue.supply_days()
        print(f"content runway: ~{d:.0f} days at the current level {info}")
    except Exception:
        pass
    from ingestion import queries
    for y in queries.yield_by_source(c):
        print(f"  ingest yield {y['source']:<8} queries={y['q']} found={y['found']} kept={y['new']} verified={y['ver']} held={y['held']} verified_share={y['verified_share']}")
    for r in c.execute("SELECT id,source,state,round(duration,1) d,title FROM clips ORDER BY id DESC LIMIT 15"):
        print(f"  #{r['id']:<3}{r['source']:<8}{r['state']:<16}{r['d']}s  {r['title'][:50]}")


def cmd_release(a):
    """Human-only: release a RIGHTS_HOLD clip after reviewing attribution."""
    c = store.conn()
    store.set_state(c, a.id, "RIGHTS_VERIFIED", "released by human")
    print("released", a.id)


def cmd_prep(a):
    from prep import tasks
    print("task ready:", tasks.make_task(a.id))


def cmd_next(a):
    import json
    ts = sorted(S.TASKS_PENDING.glob("*/task.json"))
    if not ts:
        print("No pending tasks. Run: ingest / prep <id>."); return
    t = json.loads(ts[0].read_text(encoding="utf-8"))
    print(f"NEXT TASK: {ts[0].parent}\nFollow skill: {t['skill']}\nWrite result to: {t['write_result_to']}\nThen run: cli.py validate {t['clip_id']}")


def cmd_validate(a):
    from prep import tasks
    rp = S.TASKS_DONE / f"{a.id:04d}_analyze" / "result.json"
    errs = tasks.validate_analyze(rp)
    c = store.conn()
    if errs:
        print("INVALID:", *errs, sep="\n - "); return
    ok = json.loads(rp.read_text(encoding="utf-8"))["safety"]["ok"]
    if ok:
        store.set_state(c, a.id, "ANALYZED"); print("OK -> ANALYZED")
        import shutil; shutil.rmtree(S.TASKS_PENDING / f"{a.id:04d}_analyze", ignore_errors=True)
    else:
        store.set_state(c, a.id, "REJECTED", "safety flags"); print("Rejected for safety")


def cmd_write(a):
    from commentary import voice
    print("task ready:", voice.make_write_task(a.id, a.prev or ""))


def cmd_voice(a):
    from commentary import voice
    probs = voice.voice_clip(a.id)
    if probs:
        print("TIMING PROBLEMS (edit result.json and rerun):", *probs, sep="\n - ")
    else:
        print("OK -> VOICED")


def cmd_render(a):
    from production import render
    print("rendered:", render.render_clip(a.id, a.layout))


def cmd_shorts(a):
    from production import shorts
    plans = shorts.plan(a.count)
    if a.clips:
        from production import director
        c = store.conn()
        byid = {x["row"]["id"]: x for x in director.load_candidates(c)}
        plans = [[byid[i] for i in a.clips]]
    for p in plans:
        shorts.make_short(p)


def cmd_audio(a):
    if a.source == "jamendo":
        from audio import jamendo, score
        recs = jamendo.fetch(a.query, a.n)
        for r in recs:
            print(f"bgm {r['license']} {r['duration']}s {r['path']}")
        for name, v in score.score_all()[:10]:
            print(f"  score {v['score']:.2f} bpm {v['bpm']} steady {v['steadiness_db']} {name}")
        return
    from audio import freesound
    for r in freesound.fetch(a.query, a.kind, a.n):
        print(f"{r['kind']} {r['license']} {r['duration']:.0f}s {r['path']}")


def cmd_qc(a):
    from qc import inspector
    iss = inspector.qc_clip(a.id)
    for i in iss:
        print(f"[{i['severity']}] {i['check']}: {i['detail']}")
    print("QC_PASSED" if not any(i["severity"] == "fail" for i in iss) else "QC FAILED (see logs/agent_inbox.jsonl)")


def cmd_package(a):
    from production import packaging
    pkg = packaging.repackage(a.folder)
    print(json.dumps(pkg, indent=2, ensure_ascii=False))


def cmd_queue(a):
    from publish import queue
    if a.action == "add":
        for f in a.args:
            print("queued id", queue.add(f))
    for r in queue.rows():
        print(f"#{r['id']:<3}{r['kind']:<8}{r['state']:<10}{(r['scheduled_at'] or '-')[:16]:<17}{r['title'][:60]}")


def cmd_approve(a):
    from publish import queue
    for i in a.ids:
        queue.approve(i)
        print("approved", i)


def cmd_schedule(a):
    from publish import queue
    print(*queue.schedule(dry_run=a.dry_run), sep=chr(10))
    if a.dry_run:
        print("(dry run - nothing saved)")


def cmd_post(a):
    """Upload SCHEDULED posts that are due within --ahead days (private + publishAt). Human-approved only."""
    import json
    from datetime import datetime
    from publish import queue, youtube
    for r in queue.due_for_upload(a.ahead):
        meta = json.loads((__import__("pathlib").Path(r["folder"]) / "packaging.json").read_text(encoding="utf-8"))
        if a.dry_run:
            print("would upload", r["id"], r["title"][:60], r["scheduled_at"]); continue
        try:
            vid = youtube.upload(r["folder"], meta, datetime.fromisoformat(r["scheduled_at"]))
            queue.set_state(r["id"], "POSTED", youtube_id=vid)
            print("uploaded", r["id"], "->", vid, "(private, publishes", r["scheduled_at"], ")")
        except BaseException as e:
            queue.set_state(r["id"], "FAILED", error=str(e)[:300]); print("FAILED", r["id"], str(e)[:200])


def cmd_ship(a):
    """After the human says 'approve' in chat: queue -> approve -> schedule -> upload, in one go (caps still enforced).
    Default targets: the newest episode + the newest N shorts that passed QC and are not queued yet."""
    import json
    from pathlib import Path
    from publish import queue, youtube
    from qc import inspector
    if not a.dry_run and not youtube.TOKEN.exists():
        raise SystemExit("YouTube login missing: run cli.py auth first (human signs in once)")
    rep = json.loads(inspector.REPORT.read_text(encoding="utf-8")) if inspector.REPORT.exists() else {}
    if a.folders:
        folders = [Path(f).resolve() for f in a.folders]
    else:
        eps = sorted((S.WORK / "episodes").glob("ep_*"))[-1:]
        shs = sorted((S.WORK / "shorts").glob("short_*"))[-a.shorts:] if a.shorts else []
        folders = eps + shs
    ids = []
    for f in folders:
        key = ("episode:" if f.name.startswith("ep_") else "short:") + f.name
        if not (rep.get(key) or {}).get("passed"):
            print("skip (QC not passed):", f.name); continue
        if not (f / "packaging.json").exists():
            print("skip (no packaging):", f.name); continue
        from production import novelty
        info = json.loads((f / ("episode.json" if f.name.startswith("ep_") else "short.json")).read_text(encoding="utf-8"))
        lj = f / "lines.json"
        nov = novelty.check(store.conn(), info["clips"], json.loads(lj.read_text(encoding="utf-8"))["lines"] if lj.exists() else [],
                            folder=str(f))
        for w in nov["warn"]:
            print("  [novelty warn]", f.name, w)
        if nov["fail"]:
            print("skip (NOT UNIQUE):", f.name, "; ".join(nov["fail"])); continue
        if a.dry_run:
            print("would queue + approve + schedule + upload:", f.name); continue   # a dry run changes nothing
        row = next((r for r in queue.rows() if Path(r["folder"]).name == f.name), None)
        if row and row["state"] != "DRAFT":
            print("already", row["state"], f.name); continue
        ids.append(row["id"] if row else queue.add(str(f)))
    for i in ids:
        queue.approve(i)
    if a.dry_run:
        return
    for line in queue.schedule(dry_run=a.dry_run):
        print(line)
    if a.dry_run:
        return
    a.ahead = a.ahead
    cmd_post(a)


def cmd_publish_now(a):
    """Upload the given folders PUBLIC immediately. Only after the human says so in chat. Daily caps still apply."""
    import json
    from datetime import datetime
    from pathlib import Path
    from publish import queue, youtube
    from qc import inspector
    rep = json.loads(inspector.REPORT.read_text(encoding="utf-8")) if inspector.REPORT.exists() else {}
    now = datetime.now().astimezone()
    for f in [Path(x).resolve() for x in a.folders]:
        key = ("episode:" if f.name.startswith("ep_") else "short:") + f.name
        if not (rep.get(key) or {}).get("passed"):
            print("skip (QC not passed):", f.name); continue
        row = next((r for r in queue.rows() if Path(r["folder"]).name == f.name), None)
        pid = row["id"] if row else queue.add(str(f))
        clips = json.loads((f / ("episode.json" if f.name.startswith("ep_") else "short.json")).read_text(encoding="utf-8"))["clips"]
        kind = "episode" if f.name.startswith("ep_") else "short"
        why = queue.violations(queue._existing(), kind, now, clips, queue.cfg())
        why = [w for w in why if w != "min_gap_same_kind" or not a.allow_gap]
        if why:
            print("NOT posted", f.name, "-", ", ".join(why)); continue
        meta = json.loads((f / "packaging.json").read_text(encoding="utf-8"))
        if a.dry_run:
            print("would publish NOW:", meta["title"]); continue
        queue.set_state(pid, "SCHEDULED", scheduled_at=now.isoformat())
        try:
            vid = youtube.upload(str(f), meta, None)
            queue.set_state(pid, "POSTED", youtube_id=vid)
            print("PUBLIC now:", meta["title"][:60], "https://youtu.be/" + vid)
        except BaseException as e:
            queue.set_state(pid, "FAILED", error=str(e)[:300]); print("FAILED", f.name, str(e)[:200])


def cmd_auth(a):
    from publish import youtube
    youtube.credentials(analytics=a.analytics); print("YouTube authorized (token saved in config/secrets, not shown).")


def cmd_export_queue(a):
    """Fallback if API upload is blocked: one checklist per scheduled post for manual scheduling in YouTube Studio."""
    import json
    from pathlib import Path
    from publish import queue
    out = S.WORK / "upload_checklist"; out.mkdir(parents=True, exist_ok=True)
    for r in queue.rows(("SCHEDULED", "APPROVED")):
        meta = json.loads((Path(r["folder"]) / "packaging.json").read_text(encoding="utf-8"))
        txt = chr(10).join([f"WHEN: {r['scheduled_at']}", f"TITLE: {meta['title']}", f"FOLDER: {r['folder']}",
                            "FILES: video + thumbnail.jpg", "DESCRIPTION: copy description.txt", "TAGS: " + ", ".join(meta["tags"]),
                            "PINNED COMMENT: " + meta["pinned_comment"], "Visibility: Schedule (not Public now)"])
        (out / f"{r['id']:03d}_{r['kind']}.txt").write_text(txt, encoding="utf-8")
    print("checklists in", out)


def cmd_doctor(a):
    import tools_guard
    raise SystemExit(1 if tools_guard.doctor(run_tests=a.tests) else 0)


def cmd_seal(a):
    import tools_guard
    print(f"sealed {tools_guard.seal()} protected files -> config/protected.sha256")


def cmd_backup(a):
    import tools_guard
    print("backup:", tools_guard.backup())


def cmd_clean(a):
    """Move all but the newest --keep episode/short folders to work/_trash (never deletes)."""
    import shutil
    trash = S.WORK / "_trash"; trash.mkdir(exist_ok=True)
    for kind in ("episodes", "shorts"):
        base = S.WORK / kind
        dirs = sorted([d for d in base.glob("*") if d.is_dir()], key=lambda d: d.name)
        from publish import queue
        queued = {r["folder"] for r in queue.rows()}
        for d in dirs[:-a.keep] if a.keep else dirs:
            if str(d.resolve()) in queued:
                continue
            shutil.move(str(d), str(trash / f"{kind}_{d.name}")); print("moved", d.name)


def cmd_review_held(a):
    c = store.conn()
    for r in c.execute("SELECT id,source,license,title,url FROM clips WHERE state='RIGHTS_HOLD'"):
        print(f"#{r['id']} {r['license']} {r['title'][:50]}  {r['url']}  -> cli.py release {r['id']} after you verify")


def cmd_mine(a):
    from ingestion import miner
    for cid, state, what in miner.mine(a.video, a.license, a.attribution, a.url, n=a.n, probe=a.probe):
        print(f"clip {cid} {state}: {what}")


def cmd_watch(a):
    from review import watcher
    ids = a.ids or [r["id"] for r in store.conn().execute("SELECT id FROM clips WHERE state IN ('QC_PASSED','EPISODE_ASSEMBLED') ORDER BY id")]
    for i in ids:
        rep = watcher.watch_clip(i)
        print(f"clip {i}: checked {rep['checked']} mismatch {rep['mismatch']}")
        for r in rep["results"]:
            if r["verdict"] in ("no", "shifted", "early"):
                print(f"   {r['verdict']} claimed {r['t']:.1f} seen {r.get('seen_t')}: {r['claim'][:60]}")


def cmd_listen(a):
    from review import omni
    ids = a.ids or [r["id"] for r in store.conn().execute("SELECT id FROM clips WHERE state IN ('QC_PASSED','EPISODE_ASSEMBLED') ORDER BY id")]
    for rep in omni.listen(ids):
        if rep.get("silent"):
            print(f"clip {rep['clip_id']}: no real audio (silent track)"); continue
        if rep.get("error"):
            print(f"clip {rep['clip_id']}: ERROR {rep['error']}"); continue
        print(f"clip {rep['clip_id']}: mood={rep.get('mood')} speech={rep.get('has_speech')} ({rep.get('seconds')}s)")
        for s in rep.get("sounds", []):
            print(f"   t={s.get('t')} comedy={s.get('comedy')} OK(measured) {s.get('what')}")
        for s in rep.get("unverified_dropped", []):
            print(f"   dropped (not measurable): t={s.get('t')} {s.get('what')}")


def cmd_make(a):
    """Build a video from a brief (format, clips, audio policy, hook/CTA lines). No brief = the default roast episode."""
    from production import director, formats
    brief = formats.load_brief(a.brief)
    if a.format:
        brief["format"] = a.format
    print("episode:", director.assemble(max_clips=a.max_clips, brief=brief or None))


def cmd_niche(a):
    """"I need 5 niche a" -> `niche a --count 5`: builds that many review videos of the named niche. Never queues or publishes."""
    from production import niches
    if a.key == "list":
        for k, v in niches.all_niches().items():
            print(f"niche {k}: {v['title']}")
        return
    cfg = niches.load(a.key)
    mod = niches.builder(a.key)
    if a.reset:
        mod.reset(); print(f"niche {a.key}: used pairs/photos/hooks/end calls forgotten"); return
    if a.key == "a2":                                           # ComfyUI is started on demand; photos only when asked for
        from production import a2_gen
        a2_gen.ALLOW_PHOTOS = bool(getattr(a, "allow_photos", False))
    if getattr(a, "long", None):
        if a.key != "a2":
            raise SystemExit("--long is only for niche a2")
        from production import niche_a2_long
        if getattr(a, "music", False):                                # the A/B twin with an original music bed (2026-12-20)
            done = niche_a2_long.newest_done(a.long)
            if done is None:
                niche_a2_long.make(a.long, uhd=True)
                done = niche_a2_long.newest_done(a.long)
            r = niche_a2_long.with_music(done)
            print(f"niche a2 long {a.long} with music: {r['status']} -> {r['folder']}")
            for d in r["qc_fails"]:
                print(f"  check: QC FAIL: {d}")
            print("review only: nothing queued or published")
            return
        r = niche_a2_long.make(a.long, uhd=True)                      # 4K always (2026-12-19); --4k kept as a no-op
        print(f"niche a2 long {a.long}: {r['status']} {r['seconds']} s ({r['wpm']} wpm) -> {r['folder']}")
        for c in r["chapters"]:
            print(f"  {c['t']} {c['title']}")
        for f in r["flags"] + [f"QC FAIL: {d}" for d in r["qc_fails"]]:
            print(f"  check: {f}")
        print("review only: nothing queued or published")
        return
    if a.count < 1 or a.count > 20:
        raise SystemExit("--count must be 1-20")
    plan = mod.plan_from(Path(a.like)) if a.like else None
    mg = 0.0 if getattr(a, "no_music", False) else None
    res = mod.make(a.count, plan=plan, music_gain=mg, hook=getattr(a, "hook", None))
    print(f"niche {cfg['key']}: {len(res['videos'])} video(s) -> {res['summary']}")
    for v in res["videos"]:
        print(f"  {v['no']:02d} {v['status']:9s} {v.get('seconds', '-')} s  {v.get('title', v.get('why', ''))}")
        if v.get("file"):
            print(f"       file: {Path(v['folder']) / v['file']}")
        for f in v.get("flags", []) + [f"QC FAIL: {d}" for d in v.get("qc_fails", [])]:
            print(f"      check: {f}")
    print("review only: nothing queued or published")


def cmd_trending(a):
    """Read-only discovery of worldwide trending / forgotten-viral shorts; --fetch downloads chosen ids into RIGHTS_HOLD."""
    from ingestion import trending
    if a.fetch:
        c = store.conn()
        cands = trending.cached()
        for vid in a.fetch:
            cand = cands.get(vid) or {"id": vid, "title": vid, "channel": "unknown", "url": f"https://www.youtube.com/watch?v={vid}", "license": ""}
            cid, res = trending.to_hold(c, cand)
            print(vid, "->", (cid, res), trending.screen(c, cid) if (a.screen and cid and res == "RIGHTS_HOLD") else "")
        return
    for x in trending.discover(a.regions or None, a.per, raw_only=not a.any, charts=not a.no_charts):
        print(f"{x['id']}  {x['views']:>10,} views  {x['age_days']:>5}d  {x['per_day']:>9,}/day  {x['seconds']:>2}s  {x['region']:<6} {x['why']:<20} {x['title'][:55]}")


def cmd_assemble(a):
    from production import director
    print("episode:", director.assemble(max_clips=a.max_clips, rebuild=a.rebuild))


def cmd_metrics(a):
    from publish import analytics
    for line in analytics.pull():
        print(line)


def cmd_report(a):
    """Weekly growth report + RECOMMENDATION only. Changing the level needs the human's 'approve' in chat."""
    from datetime import datetime, timedelta
    from publish import analytics, growth, queue
    conf = queue.cfg()
    lat = analytics.latest()
    now = datetime.now().astimezone()
    posts = []
    for r in queue.rows(("POSTED",)):
        m = lat.get(r["id"])
        if not m or not r["scheduled_at"]:
            continue
        pub = datetime.fromisoformat(r["scheduled_at"])
        if now - pub < timedelta(hours=72):
            continue
        posts.append({"kind": r["kind"], "published": pub, "title": r["title"], "views": m["views"], "likes": m["likes"], "comments": m["comments"],
                      "avg_view_pct": m["avg_view_pct"], "subs_gained": m["subs_gained"], "tags": growth.tag(r["title"], r["kind"], pub.hour)})
    days, info = queue.supply_days()
    ev = growth.evaluate(posts, conf["level"], days, now)
    path = growth.write_report(S.WORK / "reports" / f"week_{now:%Y%m%d}.md", conf["level"], ev, posts, days)
    print(f"{ev['recommendation'].upper()}: " + "; ".join(ev["reasons"]))
    print("report:", path, "| runway", f"{days:.0f} days", info)


def cmd_level(a):
    """Show the posting level, or set it. SET ONLY AFTER THE HUMAN WROTE 'approve' IN CHAT."""
    import json
    from publish import queue
    raw = json.loads(queue.CFG_PATH.read_text(encoding="utf-8"))
    if a.n is None:
        lv = raw["levels"][str(raw["level"])]
        c = queue.cfg()
        print(f"level {raw['level']} ({lv['name']}): Shorts at {', '.join(c['short']['times'])} daily; long on {', '.join(c['long']['days'])} {c['long']['time']}")
        return
    if str(a.n) not in raw["levels"]:
        raise SystemExit("level must be one of " + ", ".join(raw["levels"]))
    raw["level"] = a.n
    queue.CFG_PATH.write_text(json.dumps(raw, indent=2), encoding="utf-8")
    print("level set to", a.n, "- run: cli.py schedule --dry-run")


def cmd_assets(a):
    """Character pose/action library (config/pose_catalog.json). Makes and bakes assets only; video builds read local files."""
    from production import assets
    from production.assets import catalog, importer, providers
    chars = [a.char] if a.char else catalog.chars()
    if a.action == "status":
        for ch in chars:
            rows = catalog.status(ch)
            have = sum(r["have"] for r in rows)
            print(f"{ch}: {have}/{len(rows)} baked, {sum(r['approved'] for r in rows)} approved")
            for r in rows:
                mark = "ok " if r["have"] else ("-> " if r["uses"] else "!! ")
                print(f"  {mark}{r['kind']:6} {r['id']:16} {'' if r['have'] else (r['uses'] or 'NOTHING ON DISK')}"
                      f"{'  approved' if r['approved'] else ''}")
    elif a.action == "check":
        bad = catalog.problems()
        print("\n".join(bad) if bad else "catalog OK")
        if bad:
            raise SystemExit(1)
    elif a.action == "providers":
        for name, ok, why in providers.report():
            print(f"  {'yes' if ok else 'no '} {name:11} {why}")
    elif a.action == "take":                                          # a Nano Banana sheet the human sent: check, cut, bake
        from production.assets import sheets
        take = Path(a.file) if a.file else None                      # --file another take, --only figure ids from it
        only = [x for x in (a.only or "").split(",") if x] or None
        pick = {f: int(n) for f, n in (x.split("=") for x in (a.pick or "").split(",") if x)} or None   # fused figures
        for sid in [a.char, *a.ids]:
            info = sheets.inspect(sid, take)
            print(sid, {k: v for k, v in info.items() if k != "crops"})
            if info["problems"] and not (a.force or pick):
                raise SystemExit(f"{sid}: not imported ({'; '.join(info['problems'])}); --force to import anyway")
            flip = {x for x in (a.flip or "").split(",") if x}                  # right pose, facing the wrong way
            sheets.import_sheet(sid, path=take, only=only, pick=pick, flip=flip)
            print("preview:", sheets.preview(sid, path=take) if take else sheets.preview(sid))
    elif a.action == "prompts":
        from production.assets import sheets
        bad = sheets.problems()
        if bad:
            raise SystemExit(chr(10).join(bad))
        print("wrote", sheets.write_doc())
    elif a.action == "redo":                                          # all sheets sent: put every noted wrong figure on combined sheets
        from production.assets import sheets
        open_ = [b["id"] for b in sheets.redo_batches() if sheets.batch_sheet(b["id"])["status"] != "done"]
        if open_ and not a.force:
            raise SystemExit(f"combined sheets {open_} are still being made (their ids would change); --force to plan again")
        for b in sheets.plan_redo():
            print(b["id"], b["char"], " ".join(f"{sid}/{fid}" for sid, fid in b["figures"]))
        print("wrote", sheets.write_doc())
    elif a.action == "make":
        for iid in a.ids:
            print(a.char, iid, "->", assets.make(a.char, iid, a.provider))
    elif a.action == "import":
        assets.import_inbox()
    elif a.action == "derive":
        for ch in chars:
            assets.derive(ch)
    elif a.action == "approve":
        for iid in a.ids:
            print(importer.approve(a.char, iid, not a.revoke))
    elif a.action == "sheet":
        for ch in chars:
            print(assets.sheet(ch))
    elif a.action == "sheets":
        for ch in chars:
            for spec in catalog.load()["characters"][ch].get("sheets", []):
                importer.import_sheet(ch, spec)


def main():
    p = argparse.ArgumentParser(prog="stopscroll")
    sp = p.add_subparsers(dest="cmd", required=True)
    i = sp.add_parser("ingest"); i.add_argument("query", nargs="?", default=""); i.add_argument("--source", default="all", choices=["all", *sources.ADAPTERS]); i.add_argument("-n", type=int, default=2); i.add_argument("--page", type=int, default=1); i.add_argument("--portrait", action="store_true"); i.add_argument("--plan", action="store_true", help="print the next best queries"); i.set_defaults(f=cmd_ingest)
    mk = sp.add_parser("make"); mk.add_argument("--brief"); mk.add_argument("--format"); mk.add_argument("--max-clips", type=int, default=None); mk.set_defaults(f=cmd_make)
    nc = sp.add_parser("niche"); nc.add_argument("key", help="niche key (a) or list"); nc.add_argument("--count", type=int, default=1); nc.add_argument("--reset", action="store_true", help="forget used pairs/photos/hooks"); nc.add_argument("--like", help="rebuild the same pairs as an earlier day folder"); nc.add_argument("--long", help="a2 only: build the long-form video from config/niche_a2_long/<key>.json"); nc.add_argument("--4k", dest="uhd", action="store_true", help="long only: also write video_4k.mp4 (3840x2160 HEVC upload copy)"); nc.add_argument("--allow-photos", dest="allow_photos", action="store_true", help="a2: if ComfyUI cannot start, accept photos instead of stopping"); nc.add_argument("--no-music", dest="no_music", action="store_true", help="no BGM bed (voice only)"); nc.add_argument("--music", action="store_true", help="a2 --long: also make the version with an original, code-made music bed (A/B test)"); nc.add_argument("--hook", help="override the spoken hook text for this run"); nc.set_defaults(f=cmd_niche)
    tr = sp.add_parser("trending"); tr.add_argument("--regions", nargs="*"); tr.add_argument("--per", type=int, default=5); tr.add_argument("--fetch", nargs="*", help="video ids to download into RIGHTS_HOLD"); tr.add_argument("--no-charts", action="store_true", help="skip the trending charts, search raw-footage queries only"); tr.add_argument("--any", action="store_true", help="include edited/captioned videos (default: raw only)"); tr.add_argument("--screen", action="store_true", help="after --fetch, reject clips with burned-in text/watermarks"); tr.set_defaults(f=cmd_trending)
    tg = sp.add_parser("triage"); tg.add_argument("ids", type=int, nargs="*"); tg.set_defaults(f=cmd_triage)
    sp.add_parser("status").set_defaults(f=cmd_status)
    r = sp.add_parser("release"); r.add_argument("id", type=int); r.set_defaults(f=cmd_release)
    pr = sp.add_parser("prep"); pr.add_argument("id", type=int); pr.set_defaults(f=cmd_prep)
    sp.add_parser("next").set_defaults(f=cmd_next)
    v = sp.add_parser("validate"); v.add_argument("id", type=int); v.set_defaults(f=cmd_validate)
    w = sp.add_parser("write"); w.add_argument("id", type=int); w.add_argument("--prev", default=""); w.set_defaults(f=cmd_write)
    vo = sp.add_parser("voice"); vo.add_argument("id", type=int); vo.set_defaults(f=cmd_voice)
    rn = sp.add_parser("render"); rn.add_argument("id", type=int); rn.add_argument("--layout", default="wide", choices=["wide", "short"]); rn.set_defaults(f=cmd_render)
    sh = sp.add_parser("shorts"); sh.add_argument("--count", type=int, default=3); sh.add_argument("--clips", type=int, nargs="*"); sh.set_defaults(f=cmd_shorts)
    au = sp.add_parser("audio"); au.add_argument("query"); au.add_argument("--kind", default="sfx", choices=["sfx", "bgm"]); au.add_argument("--source", default="freesound", choices=["freesound", "jamendo"]); au.add_argument("-n", type=int, default=3); au.set_defaults(f=cmd_audio)
    q = sp.add_parser("qc"); q.add_argument("id", type=int); q.set_defaults(f=cmd_qc)
    asm = sp.add_parser("assemble"); asm.add_argument("--max-clips", type=int, default=None); asm.add_argument("--rebuild", action="store_true", help="include clips already in a queued episode"); asm.set_defaults(f=cmd_assemble)
    qq = sp.add_parser("queue"); qq.add_argument("action", nargs="?", default="list", choices=["list", "add"]); qq.add_argument("args", nargs="*"); qq.set_defaults(f=cmd_queue)
    ap = sp.add_parser("approve"); ap.add_argument("ids", type=int, nargs="+"); ap.set_defaults(f=cmd_approve)
    sc = sp.add_parser("schedule"); sc.add_argument("--dry-run", action="store_true"); sc.set_defaults(f=cmd_schedule)
    po = sp.add_parser("post"); po.add_argument("--ahead", type=int, default=7); po.add_argument("--dry-run", action="store_true"); po.set_defaults(f=cmd_post)
    au2 = sp.add_parser("auth"); au2.add_argument("--analytics", action="store_true"); au2.set_defaults(f=cmd_auth)
    sp.add_parser("metrics").set_defaults(f=cmd_metrics)
    sp.add_parser("report").set_defaults(f=cmd_report)
    lv = sp.add_parser("level"); lv.add_argument("n", type=int, nargs="?"); lv.set_defaults(f=cmd_level)
    pn = sp.add_parser("publish-now"); pn.add_argument("folders", nargs="+"); pn.add_argument("--dry-run", action="store_true"); pn.add_argument("--allow-gap", action="store_true"); pn.set_defaults(f=cmd_publish_now)
    sh2 = sp.add_parser("ship"); sh2.add_argument("folders", nargs="*"); sh2.add_argument("--shorts", type=int, default=3); sh2.add_argument("--ahead", type=int, default=28); sh2.add_argument("--dry-run", action="store_true"); sh2.set_defaults(f=cmd_ship)
    sp.add_parser("export-queue").set_defaults(f=cmd_export_queue)
    dc = sp.add_parser("doctor"); dc.add_argument("--tests", action="store_true"); dc.set_defaults(f=cmd_doctor)
    sp.add_parser("seal").set_defaults(f=cmd_seal)
    sp.add_parser("backup").set_defaults(f=cmd_backup)
    cl = sp.add_parser("clean"); cl.add_argument("--keep", type=int, default=2); cl.set_defaults(f=cmd_clean)
    sp.add_parser("review-held").set_defaults(f=cmd_review_held)
    mn = sp.add_parser("mine"); mn.add_argument("video"); mn.add_argument("--license", required=True); mn.add_argument("--attribution", required=True); mn.add_argument("--url", required=True); mn.add_argument("-n", type=int, default=6); mn.add_argument("--probe", action="store_true"); mn.set_defaults(f=cmd_mine)
    wt = sp.add_parser("watch"); wt.add_argument("ids", type=int, nargs="*"); wt.set_defaults(f=cmd_watch)
    ls = sp.add_parser("listen"); ls.add_argument("ids", type=int, nargs="*"); ls.set_defaults(f=cmd_listen)
    pk = sp.add_parser("package"); pk.add_argument("folder"); pk.set_defaults(f=cmd_package)
    asx = sp.add_parser("assets", help="character pose/action library")
    asx.add_argument("action", choices=["status", "check", "providers", "prompts", "take", "redo", "make", "import", "derive", "approve", "sheet", "sheets"])
    asx.add_argument("char", nargs="?", help="prof | marie"); asx.add_argument("ids", nargs="*")
    asx.add_argument("--provider"); asx.add_argument("--force", action="store_true"); asx.add_argument("--revoke", action="store_true")
    asx.add_argument("--file", help="take: another picture of the sheet (a redo)"); asx.add_argument("--only", help="take: figure ids, a,b")
    asx.add_argument("--pick", help="take, figures fused together: id=shape number left to right, a=1,b=2")
    asx.add_argument("--flip", help="take: figure ids to mirror left-right (right pose, wrong way), a,b")
    asx.set_defaults(f=cmd_assets)
    a = p.parse_args()
    a.f(a)


if __name__ == "__main__":
    sys.path.insert(0, str(S.ROOT))
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
