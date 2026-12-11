"""Document writes shared by the seed and the review workflow.

Field pages and visit reports are `DocRevision` nodes. A page is a chain of
versions joined by PREVIOUS; each version cites the sources it was built from.
"""
from __future__ import annotations

from . import queries

PAGE_LIMIT = 8


def page_body(tx, ws: str, loc: str) -> tuple[str, list[str]]:
    rows = queries.local_findings(tx, ws, loc)[:PAGE_LIMIT]
    lines = [f"- {r['equipment'] or 'General'}: {r['text']} [{r['sid']}, {r['date']}]" for r in rows]
    return "\n".join(lines) or "No approved observations yet.", [r["sid"] for r in rows]


def write_page_version(tx, ws: str, loc: str, by: str, reviewer: str, at: str,
                       reason_sid: str | None = None) -> dict:
    """Append a new approved field-page version built from the live graph."""
    latest = tx.one(
        """
        MATCH (d:DocRevision {doc: 'page', ws: $ws})-[:DOCUMENTS]->(:Location {id: $loc})
        RETURN d.id AS id, d.version AS version ORDER BY d.version DESC LIMIT 1
        """,
        ws=ws, loc=loc,
    )
    version = (latest["version"] + 1) if latest else 1
    loc_row = queries.location(tx, ws, loc)
    rid = f"page-{loc}-v{version}"
    body, cites = page_body(tx, ws, loc)
    tx.q(
        """
        MATCH (l:Location {id: $loc, ws: $ws}), (u:User {id: $by}), (r:User {id: $reviewer})
        CREATE (d:DocRevision {id: $rid, ws: $ws, doc: 'page', version: $version,
                title: $title, body: $body, status: 'approved', at: $at, reason: $reason})
        CREATE (d)-[:DOCUMENTS]->(l)
        CREATE (d)-[:PROPOSED_BY]->(u)
        CREATE (rv:Review {id: 'rev-' + $rid, ws: $ws, decision: 'approved', at: $at,
                note: '', edited: false})
        CREATE (rv)-[:DECIDES]->(d)
        CREATE (rv)-[:BY]->(r)
        """,
        loc=loc, ws=ws, by=by, reviewer=reviewer, rid=rid, version=version,
        title=f"{loc_row['name']} field page", body=body, at=at, reason=reason_sid or "",
    )
    for sid in cites:
        tx.q("MATCH (d:DocRevision {id: $rid}), (s:Source {id: $sid, ws: $ws}) CREATE (d)-[:CITES]->(s)",
             rid=rid, sid=sid, ws=ws)
    if latest:
        tx.q("MATCH (a:DocRevision {id: $a}), (b:DocRevision {id: $b}) CREATE (a)-[:PREVIOUS]->(b)",
             a=rid, b=latest["id"])
    return {"id": rid, "version": version}


def seed_documents(tx, data: dict) -> None:
    """Approved visit reports for seeded visits and version 1 of every field page."""
    for v in data["visits"]:
        rows = tx.q(
            """
            MATCH (s:Source {status: 'approved'})-[:FROM_VISIT]->(v:Visit {id: $vid})
            MATCH (f:Finding)-[:EVIDENCED_BY]->(s)
            MATCH (rv:Review)-[:DECIDES]->(f)
            MATCH (rv)-[:BY]->(ru:User)
            RETURN s.id AS sid, s.text AS text, ru.id AS reviewer ORDER BY s.id
            """,
            vid=v["id"],
        )
        if not rows:
            continue
        rid = f"report-{v['id']}"
        body = "\n".join(f"- {r['text']} [{r['sid']}]" for r in rows)
        at = f"{v['date']}T15:00:00Z"
        tx.q(
            """
            MATCH (v:Visit {id: $vid}), (u:User {id: $by}), (r:User {id: $reviewer})
            MERGE (d:DocRevision {id: $rid})
            SET d.ws = $ws, d.doc = 'report', d.version = 1, d.title = $title, d.body = $body,
                d.status = 'approved', d.at = $at
            MERGE (d)-[:REPORT_OF]->(v)
            MERGE (d)-[:PROPOSED_BY]->(u)
            MERGE (rv:Review {id: 'rev-' + $rid})
            SET rv.ws = $ws, rv.decision = 'approved', rv.at = $at, rv.note = '', rv.edited = false
            MERGE (rv)-[:DECIDES]->(d)
            MERGE (rv)-[:BY]->(r)
            """,
            vid=v["id"], by=v["by"], reviewer=rows[0]["reviewer"], rid=rid, ws=v["ws"],
            title=f"Visit report {v['id']} ({v['date']})", body=body, at=at,
        )
        for r in rows:
            tx.q("MATCH (d:DocRevision {id: $rid}), (s:Source {id: $sid}) MERGE (d)-[:CITES]->(s)",
                 rid=rid, sid=r["sid"])
    last_visit = {}
    for v in data["visits"]:
        cur = last_visit.get(v["location"])
        if cur is None or v["date"] > cur[0]:
            last_visit[v["location"]] = (v["date"], v["by"])
    reviewer_by_ws = {}
    for u in data["users"]:
        if u["role"] == "reviewer":
            reviewer_by_ws.setdefault(u["ws"], u["id"])
    for loc in data["locations"]:
        date, by = last_visit.get(loc["id"], ("2026-06-01", None))
        if by is None:
            continue
        write_page_version(tx, loc["ws"], loc["id"], by, reviewer_by_ws[loc["ws"]],
                           f"{date}T16:00:00Z")
