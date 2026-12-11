"""DeckLog Relate web service (single process; one Relate owner thread).

Run:  python -m decklog.server   (see README for options)

Identity: POST /api/session {user_id, password} checks the password (see auth.py) and
issues an HttpOnly session cookie. Every request resolves the actor from that cookie; mutating requests must
also send X-DeckLog-User naming the user the tab believes it is, so a stale tab
from before an account switch gets 409 identity_changed instead of acting.
"""
from __future__ import annotations

import io
import mimetypes
import os
import re
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from PIL import Image

from . import brief as brief_mod
from . import pdf as pdf_mod
from . import queries, workflow
from .auth import (ConfigError, Credentials, DemoCredentialsInUse, KnownClients, LoginLimiter, Sessions,
                   check_no_demo_password,
                   client_address, demo_password, is_trusted_peer, parse_trusted_proxies)
from .demo import FIXTURE_MEDIA, ROOT, fresh_copy, open_store
from .workflow import WorkflowError

WEB = ROOT / "web"
JUDGE_STORE = ROOT / "demo" / "decklog-demo.rl"
DEMO_CREDENTIALS = ROOT / "demo" / "demo-credentials.json"
SID_RE = re.compile(r"^[A-Z]{1,4}-\d{2,3}$")
MEDIA_EXT = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "image/gif": ".gif",
             "audio/webm": ".webm", "audio/ogg": ".ogg", "audio/mp4": ".m4a", "audio/mpeg": ".mp3",
             "audio/wav": ".wav", "audio/x-wav": ".wav"}
MAX_MEDIA = 12 * 1024 * 1024
IMAGE_FORMAT = {"image/png": "PNG", "image/jpeg": "JPEG", "image/webp": "WEBP", "image/gif": "GIF"}
NOSNIFF = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}


async def _json(req: Request) -> dict:
    try:
        b = await req.json()
    except ValueError:  # includes JSONDecodeError and UnicodeDecodeError
        raise WorkflowError("bad_request", 400) from None
    if not isinstance(b, dict):
        raise WorkflowError("bad_request", 400)
    return b


def create_app(db_path: str | Path | None = None, data_dir: str | Path | None = None,
               demo_login: bool | None = None, clock=None, trusted_proxies=None) -> FastAPI:
    data = Path(data_dir or os.environ.get("DECKLOG_DATA", ROOT / "data"))
    data.mkdir(parents=True, exist_ok=True)
    if demo_login is None:
        demo_login = os.environ.get("DECKLOG_DEMO_LOGIN", "").strip().lower() in ("1", "true", "yes", "on")
    if not demo_login and DEMO_CREDENTIALS.exists():  # before the store opens: never serve the demo password outside demo mode
        check_no_demo_password(data / "credentials.json", demo_password(DEMO_CREDENTIALS))
    db_path = Path(db_path or os.environ.get("DECKLOG_DB", data / "decklog.rl"))
    if not db_path.exists() and JUDGE_STORE.exists():
        fresh_copy(JUDGE_STORE, db_path)  # work on a copy; the shipped judge store stays pristine
    store = open_store(db_path)
    media_root = data / "media"
    media_root.mkdir(exist_ok=True)
    clock = clock or time.time
    sessions = Sessions(data / "sessions.json", clock)
    # The two modes never share a credential file: demo hashes are read only in demo mode, operator-set ones only outside it.
    credentials = Credentials(data / ("credentials.demo.json" if demo_login else "credentials.json"))
    known_clients = KnownClients(data / "known_clients.json", clock)
    limiter = LoginLimiter(clock, known_clients)
    # Peers allowed to say who the client is via X-Forwarded-For / -Proto. Default none: those headers are ignored.
    trusted = parse_trusted_proxies(os.environ.get("DECKLOG_TRUSTED_PROXIES", "") if trusted_proxies is None else trusted_proxies)
    demo_pw = demo_password(DEMO_CREDENTIALS) if demo_login else None
    if demo_login:  # one shared synthetic password for every persona, created on the first demo start
        ids = [r["id"] for r in store.q("MATCH (u:User) RETURN u.id AS id")]
        if not credentials.exists() or not all(credentials.has(i) for i in ids):
            credentials.set_many(ids, demo_pw)
    @asynccontextmanager
    async def lifespan(_app):
        yield
        store.close()

    app = FastAPI(title="DeckLog Relate", docs_url=None, redoc_url=None, lifespan=lifespan)
    app.state.store, app.state.sessions = store, sessions
    app.state.credentials, app.state.limiter, app.state.demo_login = credentials, limiter, demo_login

    @app.exception_handler(WorkflowError)
    def _wf_error(_req, exc: WorkflowError):
        return JSONResponse({"error": exc.code, **exc.extra}, status_code=exc.status)

    @app.middleware("http")
    async def _size_limit(req: Request, call_next):  # refuse oversize uploads before the body is parsed
        try:
            too_big = int(req.headers.get("content-length") or 0) > MAX_MEDIA + 1024 * 1024
        except ValueError:
            too_big = True
        if too_big:
            return JSONResponse({"error": "media_too_large"}, status_code=413)
        return await call_next(req)

    @app.exception_handler(Exception)
    def _any_error(_req, exc: Exception):  # never echo request bodies or private text
        return JSONResponse({"error": "server_error", "type": type(exc).__name__}, status_code=500)

    # ------------------------------------------------------------ identity ---
    def actor(req: Request, mutate: bool = False) -> dict:
        uid = sessions.get(req.cookies.get("dl_session"))
        if not uid:
            raise WorkflowError("signed_out", 401)
        me = store.read(lambda tx: workflow.user(tx, uid))
        if not me:
            raise WorkflowError("signed_out", 401)
        claimed = req.headers.get("x-decklog-user")
        if mutate and claimed != me["id"]:
            raise WorkflowError("identity_changed", 409, current=me["id"])
        return me

    @app.get("/api/personas")
    def personas():
        if not demo_login:  # no user enumeration outside demo mode
            return JSONResponse({"demo": False, "personas": []}, headers={"Cache-Control": "no-store"})
        rows = store.q("MATCH (u:User)-[:MEMBER_OF]->(w:Workspace) RETURN u.id AS id, u.name AS name, "
                       "u.role AS role, w.id AS ws, w.name AS workspace ORDER BY w.id, u.role DESC, u.id")
        return JSONResponse({"demo": True, "password_hint": demo_pw, "personas": rows},
                            headers={"Cache-Control": "no-store"})

    @app.post("/api/session")
    async def login(req: Request):
        body = await _json(req)
        uid, pw = body.get("user_id", ""), body.get("password", "")
        uid = uid if isinstance(uid, str) else ""
        peer = req.client.host if req.client else None
        addr = client_address(peer, ",".join(req.headers.getlist("x-forwarded-for")), trusted)  # header counts only from a trusted peer
        https = req.url.scheme == "https" or (is_trusted_peer(peer, trusted)
                                              and req.headers.get("x-forwarded-proto", "").strip().lower() == "https")
        account = store.read(lambda tx: workflow.user(tx, uid)) if uid else None  # made-up ids only count per address
        wait = limiter.acquire(addr, uid, exists=bool(account))  # atomic: counts failures and attempts in flight
        if wait:
            return JSONResponse({"error": "too_many_attempts", "retry_after": wait}, status_code=429,
                                headers={"Retry-After": str(wait)})
        me = None
        try:
            ok = await run_in_threadpool(credentials.verify, uid, pw)  # scrypt runs on every path, known user or not
            me = account if ok else None
        finally:
            limiter.release(addr, uid, bool(me), exists=bool(account))
        if not me:
            return JSONResponse({"error": "bad_credentials"}, status_code=401)
        known_clients.add(addr, me["id"])
        sessions.drop(req.cookies.get("dl_session"))
        resp = JSONResponse(me)
        resp.set_cookie("dl_session", sessions.issue(me["id"]), httponly=True, samesite="strict",
                        secure=https, max_age=60 * 60 * 24 * 14)
        return resp

    @app.post("/api/logout")
    def logout(req: Request):
        actor(req, mutate=True)  # a stale tab cannot sign out the current user
        sessions.drop(req.cookies.get("dl_session"))
        resp = JSONResponse({"ok": True})
        resp.delete_cookie("dl_session")
        return resp

    @app.get("/api/me")
    def me(req: Request):
        return actor(req)

    # --------------------------------------------------------------- reads ---
    @app.get("/api/locations")
    def locations(req: Request):
        m = actor(req)
        return store.read(lambda tx: queries.locations(tx, m["ws"], m["id"]))

    @app.get("/api/locations/{loc}")
    def location(loc: str, req: Request):
        m = actor(req)

        def read(tx):
            here = queries.location(tx, m["ws"], loc)
            if not here:
                raise WorkflowError("not_found", 404)
            return {"location": here, "equipment": queries.equipment(tx, m["ws"], loc),
                    "timeline": queries.timeline(tx, m["ws"], loc, m["id"]), "pages": queries.pages(tx, m["ws"], loc),
                    "issues": queries.issues(tx, m["ws"], here["kind"]),
                    "current": [{"sid": r["sid"], "date": r["date"], "equipment_id": r["equipment_id"],
                                 "equipment": r["equipment"], "text": r["text"], "issue_id": r["issue_id"]}
                                for r in queries.local_findings(tx, m["ws"], loc)]}
        return store.read(read)

    def _brief(m, loc):
        b = store.read(lambda tx: brief_mod.build(tx, m["ws"], loc))
        if not b:
            raise WorkflowError("not_found", 404)
        return b

    @app.get("/api/brief/{loc}.pdf")
    def brief_pdf(loc: str, req: Request):
        m = actor(req)
        b = _brief(m, loc)
        photo = _media_file(m["ws"], b["photo"]["sid"]) if b.get("photo") else None
        base = f"{req.url.scheme}://{req.url.netloc}"
        try:
            data, _ = pdf_mod.render(b, photo_path=str(photo) if photo else None, base_url=base, viewer=m["name"])
        except Exception:  # an unreadable photo must not take the brief down
            if not photo:
                raise
            data, _ = pdf_mod.render(b, photo_path=None, base_url=base, viewer=m["name"])
        name = f"mission-brief-{loc}.pdf"
        return Response(data, media_type="application/pdf", headers={
            "Content-Disposition": f'inline; filename="{name}"', "Cache-Control": "private, no-store"})

    @app.get("/api/brief/{loc}")
    def brief(loc: str, req: Request):
        return _brief(actor(req), loc)

    @app.get("/api/search")
    def search(q: str, req: Request):
        m = actor(req)
        return store.read(lambda tx: queries.search(tx, m["ws"], q[:80]))

    @app.get("/api/ask")
    def ask(loc: str, q: str, req: Request):
        m = actor(req)
        return store.read(lambda tx: queries.equipment_question(tx, m["ws"], loc, q[:80]))

    def _source_visible(m, s) -> bool:
        if not s:
            return False
        if s["status"] == "approved":
            return True
        return s["author_id"] == m["id"] or m["role"] == "reviewer"

    @app.get("/api/sources/{sid}")
    def source(sid: str, req: Request):
        m = actor(req)
        s = store.read(lambda tx: queries.source(tx, m["ws"], sid.upper()))
        if not _source_visible(m, s):
            raise WorkflowError("not_found", 404)
        s["has_media"] = bool(s.pop("media"))
        if not (s["author_id"] == m["id"] or m["role"] == "reviewer"):
            s.pop("submitted_text", None)  # the technician's original wording stays with them and reviewers
        return s

    def _media_file(ws: str, sid: str) -> Path | None:
        row = store.q("MATCH (s:Source {id: $sid, ws: $ws}) RETURN s.media AS media", sid=sid, ws=ws)
        if not row or not row[0]["media"]:
            return None
        return _resolve_media(row[0]["media"])

    def _resolve_media(rel: str) -> Path | None:
        if rel.startswith("seed/"):
            p = FIXTURE_MEDIA / rel[5:]
        else:
            p = media_root / rel
        p = p.resolve()
        if not (p.is_relative_to(media_root.resolve()) or p.is_relative_to(FIXTURE_MEDIA.resolve())):
            return None
        return p if p.exists() else None

    @app.get("/api/sources/{sid}/media")
    def source_media(sid: str, req: Request):
        m = actor(req)
        s = store.read(lambda tx: queries.source(tx, m["ws"], sid.upper()))
        if not _source_visible(m, s) or not s["media"]:
            raise WorkflowError("not_found", 404)
        p = _resolve_media(s["media"])
        if not p:
            raise WorkflowError("not_found", 404)
        return FileResponse(p, headers=NOSNIFF)

    @app.get("/api/path")
    def path(loc: str, sid: str, req: Request):
        m = actor(req)
        s = store.read(lambda tx: queries.source(tx, m["ws"], sid.upper()))
        if not s or s["status"] != "approved":
            raise WorkflowError("not_found", 404)
        rows = store.read(lambda tx: queries.model_path(tx, m["ws"], loc, sid.upper()))
        if not rows:  # no current approved finding behind this note on a shared model
            raise WorkflowError("not_found", 404)
        return {"paths": rows, "plain": [
            f"{r['here']} has a {r['here_equipment'].lower()} ({r['here_equipment_id']}) of model {r['model']}. "
            f"{r['other']} has that model too ({r['other_equipment_id']}). An approved finding on "
            f"{r['other']} cites note {r['sid']} ({r['date']}). This is a related observation; it does not "
            f"establish that {r['here']} has the fault." for r in rows]}

    # -------------------------------------------------------- field work ----
    @app.get("/api/my/visits")
    def my_visits(req: Request):
        m = actor(req)
        return store.read(lambda tx: workflow.my_visits(tx, m))

    @app.post("/api/visits")
    async def create_visit(req: Request):
        m = actor(req, mutate=True)
        b = await _json(req)
        return store.write(lambda tx: workflow.create_visit(
            tx, m, b.get("id"), b.get("location_id"), b.get("purpose", ""), b.get("started_at")))

    @app.get("/api/visits/{vid}")
    def visit(vid: str, req: Request):
        m = actor(req)
        return store.read(lambda tx: workflow.visit_detail(tx, m, vid))

    @app.post("/api/visits/{vid}/end")
    async def end_visit(vid: str, req: Request):
        m = actor(req, mutate=True)
        b = await _json(req) if await req.body() else {}
        return store.write(lambda tx: workflow.end_visit(tx, m, vid, b.get("ended_at")))

    @app.delete("/api/visits/{vid}")
    def discard_visit(vid: str, req: Request):
        m = actor(req, mutate=True)
        res = store.write(lambda tx: workflow.delete_visit(tx, m, vid))
        for rel in res.pop("media"):  # capture files go with the visit
            (media_root / rel).unlink(missing_ok=True)
        return res

    @app.post("/api/captures")
    async def add_capture(req: Request, id: str = Form(...), visit_id: str = Form(...),
                          kind: str = Form("note"), text: str = Form(""), caption: str = Form(""),
                          created_at: str = Form(""), transcript_by: str = Form(""),
                          file: UploadFile | None = File(None)):
        m = actor(req, mutate=True)
        existing = store.read(lambda tx: workflow.capture_exists(tx, m, id))
        if existing:  # retry after the server committed but the client missed the reply
            if existing["visit_id"] != visit_id:
                raise WorkflowError("id_conflict", 409)
            return {"id": id, "created": False}
        rel = ""
        if file is not None and kind in ("photo", "voice"):
            ctype = (file.content_type or "").split(";")[0]
            ext = MEDIA_EXT.get(ctype)
            if not ext or (kind == "photo") != ctype.startswith("image/"):
                raise WorkflowError("bad_media_type", 400)
            blob = await file.read(MAX_MEDIA + 1)
            if len(blob) > MAX_MEDIA:
                raise WorkflowError("media_too_large", 413)
            if kind == "photo":  # real image bytes of the declared type, not just a header claim
                try:
                    with Image.open(io.BytesIO(blob)) as im:
                        fmt = im.format
                        im.verify()
                except Exception:
                    fmt = None
                if fmt != IMAGE_FORMAT.get(ctype):
                    raise WorkflowError("bad_media_type", 400)
            workflow._check_id(id, "capture")
            folder = media_root / m["ws"]
            folder.mkdir(exist_ok=True)
            rel = f"{m['ws']}/{id}{ext}"
            tmp = media_root / (rel + ".part")
            tmp.write_bytes(blob)
            os.replace(tmp, media_root / rel)
        try:
            return store.write(lambda tx: workflow.add_capture(
                tx, m, id, visit_id, kind, text, caption, rel, created_at or None, transcript_by))
        except WorkflowError:
            if rel:
                (media_root / rel).unlink(missing_ok=True)
            raise

    @app.patch("/api/captures/{cid}")
    async def edit_capture(cid: str, req: Request):
        m = actor(req, mutate=True)
        b = await _json(req)
        return store.write(lambda tx: workflow.edit_capture(tx, m, cid, b.get("text"), b.get("caption"),
                                                            b.get("transcript_by")))

    @app.get("/api/captures/{cid}/media")
    def capture_media(cid: str, req: Request):
        m = actor(req)
        row = store.read(lambda tx: workflow.own_capture(tx, m, cid))  # author only
        p = _resolve_media(row["media"]) if row["media"] else None
        if not p:
            raise WorkflowError("not_found", 404)
        return FileResponse(p, headers=NOSNIFF)

    @app.delete("/api/captures/{cid}/media")
    def delete_capture_media(cid: str, req: Request):
        m = actor(req, mutate=True)
        old = store.write(lambda tx: workflow.drop_capture_media(tx, m, cid))
        if old and not old.startswith("seed/"):
            (media_root / old).unlink(missing_ok=True)
        return {"id": cid, "media": False}

    @app.post("/api/visits/{vid}/wrapup")
    async def wrap_up(vid: str, req: Request):
        m = actor(req, mutate=True)
        b = await _json(req)
        return store.write(lambda tx: workflow.wrap_up(tx, m, vid, b.get("items", [])))

    @app.post("/api/sources/{sid}/withdraw")
    def withdraw(sid: str, req: Request):
        m = actor(req, mutate=True)
        res = store.write(lambda tx: workflow.withdraw_source(tx, m, sid.upper()))
        return res

    @app.post("/api/sources/{sid}/edit")
    async def edit_source(sid: str, req: Request):
        m = actor(req, mutate=True)
        b = await _json(req)
        return store.write(lambda tx: workflow.edit_source(tx, m, sid.upper(), b.get("text", "")))

    # -------------------------------------------------------------- review ---
    @app.get("/api/review/queue")
    def queue(req: Request):
        m = actor(req)
        return store.read(lambda tx: workflow.review_queue(tx, m))

    @app.post("/api/review/findings/{fid}")
    async def decide(fid: str, req: Request):
        m = actor(req, mutate=True)
        b = await _json(req)
        return store.write(lambda tx: workflow.decide_finding(
            tx, m, fid, b.get("decision"), b.get("rev"), b.get("text"), b.get("note", "")))

    @app.post("/api/review/reports/{rid}")
    async def decide_report(rid: str, req: Request):
        m = actor(req, mutate=True)
        b = await _json(req)
        return store.write(lambda tx: workflow.decide_report(tx, m, rid, b.get("decision"), b.get("body")))

    # -------------------------------------------------------------- static ---
    @app.get("/sw.js")
    def sw():
        return FileResponse(WEB / "sw.js", media_type="text/javascript",
                            headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})

    @app.get("/")
    def index():
        return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})

    app.mount("/static", StaticFiles(directory=WEB / "static"), name="static")
    return app


def main():
    import argparse

    import uvicorn
    ap = argparse.ArgumentParser(description="Run the DeckLog Relate demo server")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=int(os.environ.get("DECKLOG_PORT", 8000)))
    ap.add_argument("--db", default=None, help="Relate working store (default data/decklog.rl)")
    ap.add_argument("--data", default=None, help="data dir for sessions and media (default ./data)")
    ap.add_argument("--demo-login", action="store_true",
                    help="demo mode: list personas and show the shared demo password (also DECKLOG_DEMO_LOGIN=1)")
    ap.add_argument("--trusted-proxy", action="append", default=None, metavar="IP_OR_CIDR",
                    help="trust X-Forwarded-For/-Proto from this proxy (repeatable; also DECKLOG_TRUSTED_PROXIES)")
    a = ap.parse_args()
    try:
        app = create_app(a.db, a.data, demo_login=True if a.demo_login else None, trusted_proxies=a.trusted_proxy)
    except (DemoCredentialsInUse, ConfigError) as e:
        print(f"refusing to start: {e}", file=sys.stderr)
        sys.exit(2)
    mode = ("demo sign-in ON (shared password in demo/demo-credentials.json)" if app.state.demo_login
            else "sign-in needs credentials set with: python -m decklog.cli set-password <user_id>")
    print(f"DeckLog Relate on http://{a.host}:{a.port}  [{mode}]  (Ctrl+C to stop)")
    uvicorn.run(app, host=a.host, port=a.port, log_level="warning",
                proxy_headers=False)  # forwarded headers are handled by DeckLog, and only from --trusted-proxy peers


if __name__ == "__main__":
    main()
