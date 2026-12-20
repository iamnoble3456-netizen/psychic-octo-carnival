"""YouTube upload via Data API v3 (OAuth Desktop client in config/secrets/client_secret.json).
Uploads PRIVATE with status.publishAt (YouTube flips it public at that time) — only ever called for posts a human approved.
Secrets are never printed. First run: `cli.py auth` opens a browser for consent and saves config/secrets/token.json."""
import json
from datetime import timezone
from pathlib import Path

from config import settings as S

SECRETS = S.ROOT / "config" / "secrets"
CLIENT = SECRETS / "client_secret.json"
TOKEN = SECRETS / "token.json"
SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.force-ssl"]
ANALYTICS_SCOPE = "https://www.googleapis.com/auth/yt-analytics.readonly"   # optional: retention + subscribers (cli.py auth --analytics)
CATEGORY_COMEDY = "23"


def credentials(analytics: bool = False):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    creds = Credentials.from_authorized_user_file(str(TOKEN)) if TOKEN.exists() else None
    if creds and creds.valid and (not analytics or creds.has_scopes([ANALYTICS_SCOPE])):
        return creds
    if creds and creds.expired and creds.refresh_token and (not analytics or creds.has_scopes([ANALYTICS_SCOPE])):
        creds.refresh(Request())
    else:
        if not CLIENT.exists():
            raise SystemExit("missing config/secrets/client_secret.json")
        creds = InstalledAppFlow.from_client_secrets_file(str(CLIENT), SCOPES + ([ANALYTICS_SCOPE] if analytics else [])).run_local_server(port=0, open_browser=True)
    TOKEN.write_text(creds.to_json(), encoding="utf-8")
    return creds


def preflight(folder: Path, meta: dict) -> list[str]:
    """Hard limits from YouTube so a bad payload never reaches the API."""
    errs = []
    if len(meta["title"]) > 100:
        errs.append("title > 100 chars")
    desc = (folder / "description.txt").read_text(encoding="utf-8")
    if len(desc.encode("utf-8")) > 5000:
        errs.append("description > 5000 bytes")
    if len(",".join(meta["tags"])) > 500:
        errs.append("tags > 500 chars")
    for f in ("episode.mp4" if meta["kind"] == "episode" else "short.mp4", "thumbnail.jpg"):
        if not (folder / f).exists():
            errs.append(f"missing {f}")
    from production import uhd                                        # 4K only (the human, 2026-12-19)
    main = folder / ("episode.mp4" if meta["kind"] == "episode" else "short.mp4")
    if main.exists() and uhd.for_upload(main) is None:
        errs.append(f"missing the 4K upload copy {uhd.name_for(main).name}")
    if "<" in meta["title"] or ">" in meta["title"]:
        errs.append("title contains < or >")
    return errs


def upload(folder: str, meta: dict, publish_at) -> str:
    """Returns the YouTube video id. publish_at: aware datetime (scheduled public time)."""
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    f = Path(folder)
    errs = preflight(f, meta)
    if errs:
        raise SystemExit("preflight failed: " + "; ".join(errs))
    yt = build("youtube", "v3", credentials=credentials(), cache_discovery=False)
    desc = (f / "description.txt").read_text(encoding="utf-8")
    body = {
        "snippet": {"title": meta["title"], "description": desc, "tags": meta["tags"], "categoryId": CATEGORY_COMEDY,
                    "defaultLanguage": "en"},
        "status": {"privacyStatus": "private", "publishAt": publish_at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z") if publish_at else None,
                   "selfDeclaredMadeForKids": False, "embeddable": True},
    }
    if publish_at is None:   # publish immediately (only when the human asked for "now" in chat)
        body["status"] = {"privacyStatus": "public", "selfDeclaredMadeForKids": False, "embeddable": True}
    from production import uhd
    video = uhd.for_upload(f / ("episode.mp4" if meta["kind"] == "episode" else "short.mp4"))   # the 4K copy, never the 1080p review file
    req = yt.videos().insert(part="snippet,status", body=body, media_body=MediaFileUpload(str(video), chunksize=4 * 1024 * 1024, resumable=True))
    resp, fails = None, 0
    import socket
    import time
    socket.setdefaulttimeout(300)   # slow home uplinks: do not give up on a 5 minute write
    while resp is None:
        try:
            _, resp = req.next_chunk()
            fails = 0
        except (TimeoutError, socket.timeout, ConnectionError, OSError) as e:   # resumable upload: retry the same chunk
            fails += 1
            if fails > 15:
                raise
            print(f"upload hiccup ({type(e).__name__}), retry {fails}/15", flush=True)
            time.sleep(min(60, 5 * fails))
    vid = resp["id"]
    try:
        yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(f / "thumbnail.jpg"))).execute()
    except Exception as e:  # thumbnails need a verified channel; don't lose the upload over it
        print("thumbnail not set:", str(e)[:160])
    return vid
