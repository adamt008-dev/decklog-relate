"""Graph writes for the field workflow. Each public function runs inside one
Relate transaction (store.write) and receives the acting user resolved by the
server session -- never a name from the request body.

Errors are raised as WorkflowError(code, http_status) with no private content.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from . import queries, records

ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,80}$")
KINDS = {"note", "photo", "voice"}


class WorkflowError(Exception):
    def __init__(self, code: str, status: int = 400, **extra):
        super().__init__(code)
        self.code, self.status, self.extra = code, status, extra


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _str(v, default: str = "") -> str:
    """A text field from a request body: None means absent, anything but a string is a bad request."""
    if v is None:
        return default
    if not isinstance(v, str):
        raise WorkflowError("bad_request", 400)
    return v


def _ts(v) -> str | None:
    """Optional ISO-8601 timestamp (trailing Z accepted). Past values are legitimate (offline
    clients); anything more than a day ahead is replaced by server time."""
    if v is None or v == "":
        return None
    if not isinstance(v, str) or len(v) > 40:
        raise WorkflowError("bad_request", 400)
    try:
        t = datetime.fromisoformat(v[:-1] + "+00:00" if v.endswith(("Z", "z")) else v)
    except ValueError:
        raise WorkflowError("bad_request", 400) from None
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return now() if t > datetime.now(timezone.utc) + timedelta(hours=24) else v


def user(tx, uid: str) -> dict | None:
    return tx.one(
        "MATCH (u:User {id: $id})-[:MEMBER_OF]->(w:Workspace) "
        "RETURN u.id AS id, u.name AS name, u.role AS role, u.ws AS ws, w.name AS workspace",
        id=uid,
    )


def _check_id(value: str, what: str) -> None:
    if not isinstance(value, str) or not ID_RE.match(value):
        raise WorkflowError(f"bad_{what}_id", 400)


# ---------------------------------------------------------------- visits ----

def create_visit(tx, me: dict, vid: str, loc: str, purpose: str, started_at: str | None) -> dict:
    """Idempotent on the client-generated id."""
    _check_id(vid, "visit")
    purpose, started_at = _str(purpose), _ts(started_at)
    if not isinstance(loc, str):
        raise WorkflowError("bad_request", 400)
    existing = tx.one(
        "MATCH (v:Visit {id: $id}) OPTIONAL MATCH (v)-[:BY]->(u:User) "
        "RETURN v.ws AS ws, u.id AS by, v.status AS status",
        id=vid,
    )
    if existing:
        if existing["ws"] == me["ws"] and existing["by"] == me["id"]:
            return {"id": vid, "created": False, "status": existing["status"]}
        raise WorkflowError("id_conflict", 409)
    if me["role"] != "technician":
        raise WorkflowError("technicians_only", 403)
    if not queries.location(tx, me["ws"], loc):
        raise WorkflowError("unknown_location", 404)
    started = started_at or now()
    tx.q(
        """
        MATCH (l:Location {id: $loc, ws: $ws}), (u:User {id: $uid})
        CREATE (v:Visit {id: $id, ws: $ws, date: $date, purpose: $purpose, status: 'open',
                started_at: $started, ended_at: '', client: true})
        CREATE (v)-[:AT]->(l)
        CREATE (v)-[:BY]->(u)
        """,
        loc=loc, ws=me["ws"], uid=me["id"], id=vid, date=started[:10],
        purpose=(purpose or "Field visit")[:120], started=started,
    )
    return {"id": vid, "created": True, "status": "open"}


def _own_visit(tx, me: dict, vid: str) -> dict:
    v = tx.one(
        "MATCH (v:Visit {id: $id})-[:BY]->(u:User) MATCH (v)-[:AT]->(l:Location) "
        "RETURN v.ws AS ws, u.id AS by, v.status AS status, v.date AS date, "
        "l.id AS location_id, l.kind AS kind, l.code AS code",
        id=vid,
    )
    if not v:
        raise WorkflowError("visit_not_synced", 409)
    if v["ws"] != me["ws"] or v["by"] != me["id"]:
        raise WorkflowError("not_found", 404)
    return v


def end_visit(tx, me: dict, vid: str, ended_at: str | None = None) -> dict:
    ended_at = _ts(ended_at)
    v = _own_visit(tx, me, vid)
    if v["status"] != "ended":
        tx.q("MATCH (v:Visit {id: $id}) SET v.status = 'ended', v.ended_at = $at",
             id=vid, at=ended_at or now())
    return {"id": vid, "status": "ended"}


def delete_visit(tx, me: dict, vid: str) -> dict:
    """Discard a visit nothing was shared from. Returns the capture media paths to unlink."""
    v = tx.one("MATCH (v:Visit {id: $id})-[:BY]->(u:User) RETURN v.ws AS ws, u.id AS by", id=vid)
    if not v:
        _check_id(vid, "visit")
        return {"deleted": False, "media": []}  # already gone (or never synced)
    if v["ws"] != me["ws"] or v["by"] != me["id"]:
        raise WorkflowError("not_found", 404)
    if tx.one("MATCH (s:Source)-[:FROM_VISIT]->(:Visit {id: $id}) WHERE s.status IN ['pending', 'approved'] "
              "RETURN s.id AS id LIMIT 1", id=vid) or tx.one(
            "MATCH (d:DocRevision {doc: 'report', status: 'approved'})-[:REPORT_OF]->(:Visit {id: $id}) "
            "RETURN d.id AS id LIMIT 1", id=vid):
        raise WorkflowError("visit_has_shared_items", 409)
    paths = tx.q("MATCH (c:Capture)-[:IN_VISIT]->(:Visit {id: $id}) RETURN c.media AS m", id=vid)
    paths += tx.q("MATCH (s:Source)-[:FROM_VISIT]->(:Visit {id: $id}) RETURN s.media AS m", id=vid)
    media = sorted({p["m"] for p in paths if p["m"] and not p["m"].startswith("seed/")})  # never fixture media
    for stmt in (
            "MATCH (rv:Review)-[:DECIDES]->(:Finding)-[:EVIDENCED_BY]->(:Source)-[:FROM_VISIT]->(v:Visit {id: $id}) DETACH DELETE rv",
            "MATCH (rv:Review)-[:DECIDES]->(:DocRevision {doc: 'report'})-[:REPORT_OF]->(v:Visit {id: $id}) DETACH DELETE rv",
            "MATCH (f:Finding)-[:EVIDENCED_BY]->(:Source)-[:FROM_VISIT]->(v:Visit {id: $id}) DETACH DELETE f",
            "MATCH (s:Source)-[:FROM_VISIT]->(v:Visit {id: $id}) DETACH DELETE s",
            "MATCH (d:DocRevision {doc: 'report'})-[:REPORT_OF]->(v:Visit {id: $id}) DETACH DELETE d",
            "MATCH (c:Capture)-[:IN_VISIT]->(v:Visit {id: $id}) DETACH DELETE c",
            "MATCH (v:Visit {id: $id}) DETACH DELETE v"):
        tx.q(stmt, id=vid)
    return {"deleted": True, "media": media}


# -------------------------------------------------------------- captures ----

def capture_exists(tx, me: dict, cid: str) -> dict | None:
    row = tx.one(
        "MATCH (c:Capture {id: $id})-[:BY]->(u:User) MATCH (c)-[:IN_VISIT]->(v:Visit) "
        "RETURN c.ws AS ws, u.id AS by, v.id AS visit_id, c.media AS media",
        id=cid,
    )
    if row and (row["ws"] != me["ws"] or row["by"] != me["id"]):
        raise WorkflowError("id_conflict", 409)
    return row


def add_capture(tx, me: dict, cid: str, vid: str, kind: str, text: str, caption: str,
                media: str, created_at: str | None, transcript_by: str = "") -> dict:
    _check_id(cid, "capture")
    if kind not in KINDS:
        raise WorkflowError("bad_kind", 400)
    text, caption, transcript_by, created_at = _str(text), _str(caption), _str(transcript_by), _ts(created_at)
    existing = capture_exists(tx, me, cid)
    if existing:
        if existing["visit_id"] != vid:
            raise WorkflowError("id_conflict", 409)
        return {"id": cid, "created": False}
    v = _own_visit(tx, me, vid)
    if v["status"] == "ended" and not created_at:
        raise WorkflowError("visit_ended", 409)
    tx.q(
        """
        MATCH (v:Visit {id: $vid}), (u:User {id: $uid})
        CREATE (c:Capture {id: $id, ws: $ws, kind: $kind, text: $text, caption: $caption,
                media: $media, transcript_by: $tb, created_at: $at})
        CREATE (c)-[:IN_VISIT]->(v)
        CREATE (c)-[:BY]->(u)
        """,
        vid=vid, uid=me["id"], id=cid, ws=me["ws"], kind=kind, text=(text or "")[:4000],
        caption=(caption or "")[:300], media=media or "", tb=transcript_by[:40], at=created_at or now(),
    )
    return {"id": cid, "created": True}


def _share_rank(status, submitted_at, sid) -> tuple:
    """Order a capture's Sources: a pending/approved one is the live share, else the newest."""
    return (status in ("pending", "approved"), submitted_at or "", sid or "")


def own_capture(tx, me: dict, cid: str) -> dict:
    """The capture with its current share (one row, however many Sources it has had)."""
    rows = tx.q(
        "MATCH (c:Capture {id: $id})-[:BY]->(u:User) "
        "OPTIONAL MATCH (s:Source)-[:SHARED_FROM]->(c) "
        "RETURN c.ws AS ws, u.id AS by, c.media AS media, c.kind AS kind, s.id AS sid, s.media AS shared_media, "
        "s.status AS source_status, s.submitted_at AS submitted_at",
        id=cid,
    )
    row = max(rows, key=lambda r: _share_rank(r["source_status"], r["submitted_at"], r["sid"]), default=None)
    if not row or row["ws"] != me["ws"] or row["by"] != me["id"]:
        raise WorkflowError("not_found", 404)
    return row


def edit_capture(tx, me: dict, cid: str, text: str | None, caption: str | None,
                 transcript_by: str | None) -> dict:
    own_capture(tx, me, cid)
    if any(x is not None and not isinstance(x, str) for x in (text, caption, transcript_by)):
        raise WorkflowError("bad_request", 400)
    sets, params = [], {"id": cid}
    if text is not None:
        sets.append("c.text = $text"); params["text"] = text[:4000]
    if caption is not None:
        sets.append("c.caption = $caption"); params["caption"] = caption[:300]
    if transcript_by is not None:
        sets.append("c.transcript_by = $tb"); params["tb"] = transcript_by[:40]
    if sets:
        tx.q(f"MATCH (c:Capture {{id: $id}}) SET {', '.join(sets)}", **params)
    return {"id": cid}


def drop_capture_media(tx, me: dict, cid: str) -> str:
    """Forget a capture's media (the caller deletes the file). Returns the old path."""
    row = own_capture(tx, me, cid)
    if row["source_status"] == "approved" and row["shared_media"]:  # approved evidence is not the author's to alter
        raise WorkflowError("already_decided", 409)
    tx.q("MATCH (c:Capture {id: $id}) SET c.media = ''", id=cid)
    tx.q("MATCH (s:Source)-[:SHARED_FROM]->(:Capture {id: $id}) SET s.media = ''", id=cid)  # none is approved here
    return row["media"] or ""


def my_visits(tx, me: dict) -> list[dict]:
    return tx.q(
        """
        MATCH (v:Visit {ws: $ws})-[:BY]->(:User {id: $uid})
        MATCH (v)-[:AT]->(l:Location)
        OPTIONAL MATCH (c:Capture)-[:IN_VISIT]->(v)
        WITH v, l, count(c) AS captures
        RETURN v.id AS id, v.date AS date, v.status AS status, v.purpose AS purpose,
               l.id AS location_id, l.name AS location, captures
        ORDER BY v.started_at DESC LIMIT 40
        """,
        ws=me["ws"], uid=me["id"],
    )


def visit_detail(tx, me: dict, vid: str) -> dict:
    v = tx.one(
        """
        MATCH (v:Visit {id: $id, ws: $ws})-[:BY]->(u:User) MATCH (v)-[:AT]->(l:Location)
        RETURN v.id AS id, v.date AS date, v.status AS status, v.purpose AS purpose,
               v.started_at AS started_at, v.ended_at AS ended_at, u.id AS by_id, u.name AS by,
               l.id AS location_id, l.name AS location, l.kind AS kind
        """,
        id=vid, ws=me["ws"],
    )
    if not v:
        raise WorkflowError("not_found", 404)
    mine = v["by_id"] == me["id"]
    revs = sorted(tx.q(
        "MATCH (d:DocRevision {doc: 'report'})-[:REPORT_OF]->(:Visit {id: $id}) "
        "RETURN d.id AS id, d.status AS status, d.body AS body, coalesce(d.version, 1) AS version", id=vid,
    ), key=lambda r: -r["version"])
    official = next((r for r in revs if r["status"] == "approved"), None)
    if not mine and not official and not tx.one(
            "MATCH (s:Source {ws: $ws})-[:FROM_VISIT]->(:Visit {id: $id}) WHERE s.status IN $st RETURN s.id AS id",
            id=vid, ws=me["ws"], st=["approved"] + (["pending"] if me["role"] == "reviewer" else [])):
        raise WorkflowError("not_found", 404)  # someone else's visit that has shared nothing
    if mine:
        rows = tx.q(
            """
            MATCH (c:Capture)-[:IN_VISIT]->(:Visit {id: $id})
            OPTIONAL MATCH (s:Source)-[:SHARED_FROM]->(c)
            OPTIONAL MATCH (f:Finding)-[:EVIDENCED_BY]->(s)
            OPTIONAL MATCH (f)-[:CONCERNS]->(e:Equipment)
            RETURN c.id AS id, c.kind AS kind, c.text AS text, c.caption AS caption,
                   c.media <> '' AS has_media, c.transcript_by AS transcript_by, c.created_at AS created_at,
                   s.id AS sid, s.text AS shared_text, s.status AS share_status, s.media <> '' AS media_shared,
                   s.submitted_at AS submitted_at, e.id AS equipment_id
            ORDER BY c.created_at
            """,
            id=vid,
        )
        live: dict[str, dict] = {}  # one row per capture: its current share
        for r in rows:
            r["_rank"] = _share_rank(r["share_status"], r.pop("submitted_at"), r["sid"])
            if r["id"] not in live or r["_rank"] > live[r["id"]]["_rank"]:
                live[r["id"]] = r
        v["captures"] = [{k: x for k, x in r.items() if k != "_rank"} for r in live.values()]
    allowed = ["approved"] + (["pending", "rejected", "withdrawn"] if mine or me["role"] == "reviewer" else [])
    v["sources"] = tx.q(
        """
        MATCH (s:Source {ws: $ws})-[:FROM_VISIT]->(:Visit {id: $id})
        WHERE s.status IN $allowed
        RETURN s.id AS sid, s.date AS date, s.text AS text, s.status AS status, s.media <> '' AS has_media
        ORDER BY s.id
        """,
        id=vid, ws=me["ws"], allowed=allowed,
    )
    if official or ((mine or me["role"] == "reviewer") and revs):
        v["report"] = official or revs[0]  # the official (highest approved) report, else the draft
    if (mine or me["role"] == "reviewer") and revs and revs[0]["version"] > (official or {"version": 0})["version"]:
        v["newer_report"] = revs[0]  # a later revision awaiting (or refused) review
    return v


# ---------------------------------------------------------------- wrap-up ----

def _source_prefix(loc: dict) -> str:
    return loc["code"].split("-")[1] if loc["kind"] == "cell_site" else loc["code"]


def _next_source_id(tx, prefix: str) -> str:
    rows = tx.q("MATCH (s:Source) WHERE s.id STARTS WITH $p RETURN s.id AS id", p=prefix + "-")
    nums = [int(r["id"].split("-")[-1]) for r in rows if r["id"].split("-")[-1].isdigit()]
    return f"{prefix}-{(max(nums) + 1 if nums else 1):02d}"


def wrap_up(tx, me: dict, vid: str, items: list[dict]) -> dict:
    """Share the chosen captures with edited wording; keep everything else private.

    Each shared capture becomes a pending Source + Finding. A proposed visit report
    is drafted from the shared wording only. Retrying is safe: captures whose current
    share is pending or approved are skipped; a withdrawn or rejected share can be redone.
    A share after the report was decided starts a new report revision.
    """
    if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
        raise WorkflowError("bad_request", 400)
    v = _own_visit(tx, me, vid)
    loc = tx.one("MATCH (l:Location {id: $id}) RETURN l.code AS code, l.kind AS kind", id=v["location_id"])
    created = []
    for item in items:
        if not item.get("share"):
            continue
        cid = item.get("capture_id", "")
        if not isinstance(cid, str) or any(
                item.get(k) is not None and not isinstance(item[k], str)
                for k in ("text", "equipment_id", "supersedes", "issue_id", "issue_rel")):
            raise WorkflowError("bad_request", 400)
        text = (item.get("text") or "").strip()
        if not text:
            raise WorkflowError("blank_share", 400, capture_id=cid)
        cap = own_capture(tx, me, cid)
        in_visit = tx.one("MATCH (:Capture {id: $c})-[:IN_VISIT]->(v:Visit) RETURN v.id AS id", c=cid)
        if in_visit["id"] != vid:
            raise WorkflowError("capture_not_in_visit", 400)
        if cap["source_status"] in ("pending", "approved"):
            continue
        eq = item.get("equipment_id") or None
        if eq and not tx.one("MATCH (:Location {id: $l})-[:HAS_EQUIPMENT]->(e:Equipment {id: $e}) RETURN e.id AS id",
                             l=v["location_id"], e=eq):
            raise WorkflowError("unknown_equipment", 400)
        supersedes = item.get("supersedes") or None
        if supersedes and not tx.one(
                "MATCH (f:Finding {status: 'approved', ws: $ws})-[:EVIDENCED_BY]->(s:Source {id: $sid}) "
                "MATCH (f)-[:ABOUT]->(:Location {id: $l}) RETURN f.id AS id",
                ws=me["ws"], sid=supersedes, l=v["location_id"]):
            raise WorkflowError("bad_supersedes", 400)
        issue = item.get("issue_id") or None
        if issue and issue not in {i["id"] for i in queries.issues(tx, me["ws"], loc["kind"])}:
            raise WorkflowError("unknown_issue", 400)  # not an issue of this kind of place
        sid = _next_source_id(tx, _source_prefix(loc))
        share_media = bool(item.get("share_media")) and cap["kind"] == "photo" and bool(cap["media"])
        tx.q(
            """
            MATCH (c:Capture {id: $cid}), (v:Visit {id: $vid}), (u:User {id: $uid}), (l:Location {id: $loc})
            CREATE (s:Source {id: $sid, ws: $ws, date: $date, text: $text, audience: 'workspace',
                    status: 'pending', media: $media, rev: 1, submitted_at: $at})
            CREATE (s)-[:SHARED_FROM]->(c)
            CREATE (s)-[:FROM_VISIT]->(v)
            CREATE (s)-[:BY]->(u)
            CREATE (f:Finding {id: 'f-' + $sid, ws: $ws, text: $text, status: 'pending',
                    kind: $fkind, date: $date})
            CREATE (f)-[:EVIDENCED_BY]->(s)
            CREATE (f)-[:ABOUT]->(l)
            """,
            cid=cid, vid=vid, uid=me["id"], loc=v["location_id"], sid=sid, ws=me["ws"],
            date=v["date"], text=text[:1200], media=cap["media"] if share_media else "", at=now(),
            fkind="correction" if supersedes else "observation",
        )
        if eq:
            tx.q("MATCH (f:Finding {id: $f}), (e:Equipment {id: $e}) CREATE (f)-[:CONCERNS]->(e)", f="f-" + sid, e=eq)
        if issue:
            rel = "FIXES" if item.get("issue_rel") == "FIXES" or supersedes else "REPORTS"
            tx.q(f"MATCH (f:Finding {{id: $f}}), (i:Issue {{id: $i}}) CREATE (f)-[:{rel}]->(i)", f="f-" + sid, i=issue)
        if supersedes:
            tx.q("MATCH (a:Finding {id: $a}), (b:Finding {id: $b}) CREATE (a)-[:CORRECTS]->(b)",
                 a="f-" + sid, b="f-" + supersedes)
        created.append(sid)
    _draft_report(tx, me, vid, new_share=bool(created))
    end_visit(tx, me, vid)
    return {"visit_id": vid, "created": created}


def _latest_report(tx, vid: str) -> dict | None:
    rows = tx.q(
        "MATCH (d:DocRevision {doc: 'report'})-[:REPORT_OF]->(:Visit {id: $id}) "
        "RETURN d.id AS id, d.status AS status, coalesce(d.version, 1) AS version", id=vid)
    return max(rows, key=lambda r: r["version"], default=None)


def _prune_empty_revision(tx, vid: str, live: set[str]) -> bool:
    """Drop a proposed revision (v2+) that no longer adds any source to the approved one before it."""
    latest = _latest_report(tx, vid)
    if not latest or latest["status"] != "proposed" or latest["version"] < 2:
        return False
    base = tx.q(
        "MATCH (d:DocRevision {doc: 'report', status: 'approved'})-[:REPORT_OF]->(:Visit {id: $id}) "
        "RETURN d.id AS id, coalesce(d.version, 1) AS version", id=vid)
    if not base:
        return False
    prev = max(base, key=lambda r: r["version"])
    cited = {r["sid"] for r in tx.q(
        "MATCH (:DocRevision {id: $id})-[:CITES]->(s:Source) RETURN s.id AS sid", id=prev["id"])}
    if not live <= cited:
        return False
    tx.q("MATCH (d:DocRevision {id: $id}) DETACH DELETE d", id=latest["id"])
    return True


def _draft_report(tx, me: dict, vid: str, new_share: bool = False) -> None:
    """Keep the visit's proposed report in step with its live sources. There is at most one
    proposed revision; after a decided one, a new share (new_share) opens the next version."""
    rows = tx.q(
        "MATCH (s:Source)-[:FROM_VISIT]->(:Visit {id: $id}) WHERE s.status IN ['pending', 'approved'] "
        "RETURN s.id AS sid, s.text AS text ORDER BY s.id",
        id=vid,
    )
    if not new_share and _prune_empty_revision(tx, vid, {r["sid"] for r in rows}):
        return
    if not rows:
        return
    body = "\n".join(f"- {r['text']} [{r['sid']}]" for r in rows)
    latest = _latest_report(tx, vid)
    if latest and latest["status"] == "proposed":
        tx.q("MATCH (d:DocRevision {id: $id}) SET d.body = $body, d.at = $at", id=latest["id"], body=body, at=now())
        return
    if latest and not new_share:
        return  # the decided revision stays as it is until something new is shared
    version = latest["version"] + 1 if latest else 1
    rid = f"report-{vid}" if version == 1 else f"report-{vid}-v{version}"
    tx.q(
        """
        MATCH (v:Visit {id: $vid}), (u:User {id: $uid})
        CREATE (d:DocRevision {id: $rid, ws: $ws, doc: 'report', version: $version, title: $title,
                body: $body, status: 'proposed', at: $at})
        CREATE (d)-[:REPORT_OF]->(v)
        CREATE (d)-[:PROPOSED_BY]->(u)
        """,
        vid=vid, uid=me["id"], rid=rid, ws=me["ws"], version=version, body=body, at=now(),
        title=f"Visit report {vid}" + (f" v{version}" if version > 1 else ""),
    )
    if latest:
        tx.q("MATCH (a:DocRevision {id: $a}), (b:DocRevision {id: $b}) CREATE (a)-[:PREVIOUS]->(b)",
             a=rid, b=latest["id"])


def _own_source(tx, me: dict, sid: str) -> dict:
    row = tx.one(
        "MATCH (s:Source {id: $sid})-[:BY]->(u:User) RETURN s.ws AS ws, u.id AS by, s.status AS status, "
        "s.rev AS rev",
        sid=sid,
    )
    if not row or row["ws"] != me["ws"] or row["by"] != me["id"]:
        raise WorkflowError("not_found", 404)
    return row


def withdraw_source(tx, me: dict, sid: str) -> dict:
    row = _own_source(tx, me, sid)
    if row["status"] == "withdrawn":
        return {"sid": sid, "status": "withdrawn"}
    if row["status"] != "pending":
        raise WorkflowError("already_decided", 409)
    tx.q(
        """
        MATCH (s:Source {id: $sid}) SET s.status = 'withdrawn', s.rev = coalesce(s.rev, 1) + 1, s.media = ''
        WITH s MATCH (f:Finding)-[:EVIDENCED_BY]->(s) SET f.status = 'withdrawn'
        WITH f OPTIONAL MATCH (f)-[c:CORRECTS]->() DELETE c
        """,
        sid=sid,
    )
    vid = tx.one("MATCH (:Source {id: $sid})-[:FROM_VISIT]->(v:Visit) RETURN v.id AS id", sid=sid)["id"]
    _draft_report(tx, me, vid)
    return {"sid": sid, "status": "withdrawn"}


def edit_source(tx, me: dict, sid: str, text: str) -> dict:
    row = _own_source(tx, me, sid)
    if row["status"] != "pending":
        raise WorkflowError("already_decided", 409)
    text = _str(text).strip()
    if not text:
        raise WorkflowError("blank_share", 400)
    tx.q(
        "MATCH (s:Source {id: $sid}) SET s.text = $t, s.rev = coalesce(s.rev, 1) + 1 "
        "WITH s MATCH (f:Finding)-[:EVIDENCED_BY]->(s) SET f.text = $t",
        sid=sid, t=text[:1200],
    )
    return {"sid": sid, "rev": (row["rev"] or 1) + 1}


# ----------------------------------------------------------------- review ----

def review_queue(tx, me: dict) -> dict:
    if me["role"] != "reviewer":
        raise WorkflowError("reviewers_only", 403)
    items = tx.q(
        """
        MATCH (f:Finding {ws: $ws, status: 'pending'})-[:EVIDENCED_BY]->(s:Source {status: 'pending'})
        MATCH (f)-[:ABOUT]->(l:Location)
        MATCH (s)-[:FROM_VISIT]->(v:Visit)-[:BY]->(u:User)
        OPTIONAL MATCH (f)-[:CONCERNS]->(e:Equipment)
        OPTIONAL MATCH (e)-[:OF_MODEL]->(m:Model)
        OPTIONAL MATCH (f)-[:REPORTS|FIXES]->(i:Issue)
        OPTIONAL MATCH (f)-[:CORRECTS]->(old:Finding)-[:EVIDENCED_BY]->(olds:Source)
        RETURN f.id AS fid, f.kind AS kind, f.text AS text, s.id AS sid, s.text AS source_text,
               s.date AS date, coalesce(s.rev, 1) AS rev, s.media <> '' AS has_media,
               l.id AS location_id, l.name AS location, l.kind AS location_kind,
               v.id AS visit_id, v.purpose AS purpose, u.name AS by,
               e.id AS equipment_id, e.label AS equipment, m.name AS model,
               i.id AS issue_id, i.label AS issue,
               olds.id AS corrects_sid, olds.text AS corrects_text, olds.date AS corrects_date
        ORDER BY s.submitted_at, s.id
        """,
        ws=me["ws"],
    )
    for it in items:
        # Evidence links: approved observations on the same model elsewhere that touch the same issue.
        it["supporting"] = [
            {"sid": r["sid"], "date": r["date"], "location": r["location"], "text": r["text"], "model": r["model"]}
            for r in queries.related_findings(tx, me["ws"], it["location_id"])
            if it["issue_id"] and r["issue_id"] == it["issue_id"] and r["here_equipment_id"] == it["equipment_id"]
        ][:3]
    reports = tx.q(
        """
        MATCH (d:DocRevision {ws: $ws, doc: 'report', status: 'proposed'})-[:REPORT_OF]->(v:Visit)
        MATCH (v)-[:AT]->(l:Location) MATCH (v)-[:BY]->(u:User)
        OPTIONAL MATCH (s:Source {status: 'pending'})-[:FROM_VISIT]->(v)
        WITH d, v, l, u, count(s) AS waiting
        RETURN d.id AS id, coalesce(d.version, 1) AS version, d.body AS body, v.id AS visit_id,
               v.date AS date, l.name AS location, u.name AS by, waiting
        ORDER BY d.at
        """,
        ws=me["ws"],
    )
    return {"findings": items, "reports": reports}


def decide_finding(tx, me: dict, fid: str, decision: str, rev: int | None,
                   edited_text: str | None = None, note: str = "") -> dict:
    """Approve or reject a pending finding exactly once, in one transaction."""
    if me["role"] != "reviewer":
        raise WorkflowError("reviewers_only", 403)
    if decision not in ("approved", "rejected"):
        raise WorkflowError("bad_decision", 400)
    edited_text, note = _str(edited_text), _str(note)
    row = tx.one(
        """
        MATCH (f:Finding {id: $fid, ws: $ws})-[:EVIDENCED_BY]->(s:Source)
        MATCH (f)-[:ABOUT]->(l:Location) MATCH (s)-[:BY]->(author:User)
        OPTIONAL MATCH (rv:Review)-[:DECIDES]->(f) OPTIONAL MATCH (rv)-[:BY]->(ru:User)
        RETURN f.status AS status, s.id AS sid, s.status AS source_status, coalesce(s.rev, 1) AS rev,
               l.id AS location_id, author.id AS author, rv.decision AS decided, ru.name AS decided_by
        """,
        fid=fid, ws=me["ws"],
    )
    if not row:
        raise WorkflowError("not_found", 404)
    if row["decided"]:
        if row["decided"] == decision:
            return {"fid": fid, "status": row["status"], "already": True, "by": row["decided_by"]}
        raise WorkflowError("already_decided", 409, by=row["decided_by"], decision=row["decided"])
    if row["status"] != "pending" or row["source_status"] != "pending":
        raise WorkflowError("not_pending", 409, source_status=row["source_status"])
    try:
        rev_ok = rev is not None and int(rev) == int(row["rev"])
    except (TypeError, ValueError):
        rev_ok = False
    if not rev_ok:  # the reviewer must name the revision they read; missing counts as stale
        raise WorkflowError("stale_revision", 409, rev=row["rev"])
    if decision == "approved" and tx.one(
            "MATCH (:Finding {id: $fid})-[:CORRECTS]->(o:Finding) WHERE o.status <> 'approved' RETURN o.id AS id", fid=fid):
        raise WorkflowError("target_superseded", 409)  # another correction of the same finding won
    at = now()
    edited = bool(edited_text.strip())
    if decision == "approved" and edited:  # the reviewed wording is what every reader sees
        t = edited_text.strip()[:1200]
        tx.q("MATCH (f:Finding {id: $fid})-[:EVIDENCED_BY]->(s:Source) SET s.submitted_text = s.text", fid=fid)
        tx.q("MATCH (f:Finding {id: $fid})-[:EVIDENCED_BY]->(s:Source) SET f.text = $t, s.text = $t", fid=fid, t=t)
    tx.q(
        """
        MATCH (f:Finding {id: $fid})-[:EVIDENCED_BY]->(s:Source), (u:User {id: $uid})
        SET f.status = $d, s.status = $d, s.decided_at = $at
        CREATE (rv:Review {id: 'rev-' + s.id, ws: $ws, decision: $d, at: $at, note: $note, edited: $edited})
        CREATE (rv)-[:DECIDES]->(f)
        CREATE (rv)-[:BY]->(u)
        CREATE (rv)-[:CITES]->(s)
        """,
        fid=fid, uid=me["id"], d=decision, at=at, ws=me["ws"], note=(note or "")[:400], edited=edited,
    )
    page = None
    if decision == "approved":
        old = tx.q("MATCH (f:Finding {id: $fid})-[c:CORRECTS]->(o:Finding) DELETE c RETURN o.id AS id", fid=fid)
        for o in old:
            tx.q("MATCH (a:Finding {id: $a}), (b:Finding {id: $b}) CREATE (a)-[:SUPERSEDES]->(b) "
                 "SET b.status = 'superseded'", a=fid, b=o["id"])
        page = records.write_page_version(tx, me["ws"], row["location_id"], row["author"], me["id"], at,
                                          reason_sid=row["sid"])
    else:
        tx.q("MATCH (f:Finding {id: $fid})-[c:CORRECTS]->() DELETE c", fid=fid)
    vid = tx.one("MATCH (:Source {id: $sid})-[:FROM_VISIT]->(v:Visit) RETURN v.id AS id", sid=row["sid"])["id"]
    _refresh_report(tx, vid)
    return {"fid": fid, "sid": row["sid"], "status": decision, "already": False, "page": page}


def _refresh_report(tx, vid: str) -> None:
    rows = tx.q(
        "MATCH (s:Source)-[:FROM_VISIT]->(:Visit {id: $id}) WHERE s.status IN ['pending', 'approved'] "
        "MATCH (f:Finding)-[:EVIDENCED_BY]->(s) RETURN s.id AS sid, f.text AS text ORDER BY s.id",
        id=vid,
    )
    if _prune_empty_revision(tx, vid, {r["sid"] for r in rows}):
        return
    latest = _latest_report(tx, vid)
    if latest and latest["status"] == "proposed":
        tx.q("MATCH (d:DocRevision {id: $id}) SET d.body = $body",
             id=latest["id"], body="\n".join(f"- {r['text']} [{r['sid']}]" for r in rows))


def decide_report(tx, me: dict, rid: str, decision: str, body: str | None = None) -> dict:
    if me["role"] != "reviewer":
        raise WorkflowError("reviewers_only", 403)
    if decision not in ("approved", "rejected"):
        raise WorkflowError("bad_decision", 400)
    if body is not None and not isinstance(body, str):
        raise WorkflowError("bad_request", 400)
    row = tx.one(
        """
        MATCH (d:DocRevision {id: $id, ws: $ws, doc: 'report'})-[:REPORT_OF]->(v:Visit)
        OPTIONAL MATCH (rv:Review)-[:DECIDES]->(d) OPTIONAL MATCH (rv)-[:BY]->(ru:User)
        OPTIONAL MATCH (s:Source {status: 'pending'})-[:FROM_VISIT]->(v)
        RETURN d.status AS status, v.id AS visit_id, rv.decision AS decided, ru.name AS decided_by,
               count(s) AS waiting
        """,
        id=rid, ws=me["ws"],
    )
    if not row:
        raise WorkflowError("not_found", 404)
    if row["decided"]:
        if row["decided"] == decision:
            return {"id": rid, "status": row["status"], "already": True}
        raise WorkflowError("already_decided", 409, by=row["decided_by"])
    if row["waiting"]:
        raise WorkflowError("findings_pending", 409, waiting=row["waiting"])
    approved = tx.q(
        "MATCH (s:Source {status: 'approved'})-[:FROM_VISIT]->(:Visit {id: $v}) "
        "MATCH (f:Finding)-[:EVIDENCED_BY]->(s) RETURN s.id AS sid, f.text AS text ORDER BY s.id",
        v=row["visit_id"],
    )
    if decision == "approved" and not approved:
        raise WorkflowError("nothing_approved", 409)
    final = (body or "").strip() or "\n".join(f"- {r['text']} [{r['sid']}]" for r in approved)
    at = now()
    tx.q(
        """
        MATCH (d:DocRevision {id: $id}), (u:User {id: $uid})
        SET d.status = $d, d.body = $body, d.at = $at
        CREATE (rv:Review {id: 'rev-' + $id, ws: $ws, decision: $d, at: $at, note: '', edited: $edited})
        CREATE (rv)-[:DECIDES]->(d)
        CREATE (rv)-[:BY]->(u)
        """,
        id=rid, uid=me["id"], d=decision, body=final[:4000], at=at, ws=me["ws"], edited=bool(body and body.strip()),
    )
    for r in approved:
        tx.q("MATCH (d:DocRevision {id: $id}), (s:Source {id: $sid}) MERGE (d)-[:CITES]->(s)", id=rid, sid=r["sid"])
    return {"id": rid, "status": decision, "already": False}
