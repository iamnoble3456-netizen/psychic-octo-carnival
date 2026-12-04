"""stopscroll CLI. Run: .venv\\Scripts\\python cli.py <command>"""
import argparse
import json
import sys

from config import settings as S
from db import store
from ingestion import sources


def cmd_ingest(a):
    c = store.conn()
    names = list(sources.ADAPTERS) if a.source == "all" else [a.source]
    for name in names:
        try:
            for cand in sources.ADAPTERS[name](a.query, a.n):
                try:
                    cid, res = sources.fetch(c, cand)
                except Exception as e:  # keep going on one bad clip
                    cid, res = None, f"error: {e}"
                print(f"[{name}] {cand['title'][:60]!r} -> id={cid} {res}")
        except Exception as e:
            print(f"[{name}] source failed: {e}")


def cmd_status(a):
    c = store.conn()
    print("clips by state:")
    for r in c.execute("SELECT state, COUNT(*) n FROM clips GROUP BY state"):
        print(f"  {r['state']:<18}{r['n']}")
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


def cmd_auth(a):
    from publish import youtube
    youtube.credentials(); print("YouTube authorized (token saved in config/secrets, not shown).")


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
    for cid, state, what in miner.mine(a.video, a.license, a.attribution, a.url, n=a.n):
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


def cmd_assemble(a):
    from production import director
    print("episode:", director.assemble())


def main():
    p = argparse.ArgumentParser(prog="stopscroll")
    sp = p.add_subparsers(dest="cmd", required=True)
    i = sp.add_parser("ingest"); i.add_argument("query"); i.add_argument("--source", default="all", choices=["all", *sources.ADAPTERS]); i.add_argument("-n", type=int, default=2); i.set_defaults(f=cmd_ingest)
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
    sp.add_parser("assemble").set_defaults(f=cmd_assemble)
    qq = sp.add_parser("queue"); qq.add_argument("action", nargs="?", default="list", choices=["list", "add"]); qq.add_argument("args", nargs="*"); qq.set_defaults(f=cmd_queue)
    ap = sp.add_parser("approve"); ap.add_argument("ids", type=int, nargs="+"); ap.set_defaults(f=cmd_approve)
    sc = sp.add_parser("schedule"); sc.add_argument("--dry-run", action="store_true"); sc.set_defaults(f=cmd_schedule)
    po = sp.add_parser("post"); po.add_argument("--ahead", type=int, default=7); po.add_argument("--dry-run", action="store_true"); po.set_defaults(f=cmd_post)
    sp.add_parser("auth").set_defaults(f=cmd_auth)
    sp.add_parser("export-queue").set_defaults(f=cmd_export_queue)
    dc = sp.add_parser("doctor"); dc.add_argument("--tests", action="store_true"); dc.set_defaults(f=cmd_doctor)
    sp.add_parser("seal").set_defaults(f=cmd_seal)
    sp.add_parser("backup").set_defaults(f=cmd_backup)
    cl = sp.add_parser("clean"); cl.add_argument("--keep", type=int, default=2); cl.set_defaults(f=cmd_clean)
    sp.add_parser("review-held").set_defaults(f=cmd_review_held)
    mn = sp.add_parser("mine"); mn.add_argument("video"); mn.add_argument("--license", required=True); mn.add_argument("--attribution", required=True); mn.add_argument("--url", required=True); mn.add_argument("-n", type=int, default=6); mn.set_defaults(f=cmd_mine)
    wt = sp.add_parser("watch"); wt.add_argument("ids", type=int, nargs="*"); wt.set_defaults(f=cmd_watch)
    ls = sp.add_parser("listen"); ls.add_argument("ids", type=int, nargs="*"); ls.set_defaults(f=cmd_listen)
    pk = sp.add_parser("package"); pk.add_argument("folder"); pk.set_defaults(f=cmd_package)
    a = p.parse_args()
    a.f(a)


if __name__ == "__main__":
    sys.path.insert(0, str(S.ROOT))
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
