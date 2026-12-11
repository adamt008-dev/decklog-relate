"""Live graph reads. Every function takes a Tx bound to the Relate owner thread.

Read rules (docs/GRAPH.md): filter by workspace first, then by status, and only
return technician-authorized `Source.text` -- never `Capture.text` -- unless the
caller is the capture's author (see `own_captures`).
"""
from __future__ import annotations

_SRC_COLS = """
    s.id AS sid, s.date AS date, f.text AS text, s.text AS source_text, s.media AS media,
    s.status AS status,
    f.id AS fid, f.kind AS finding_kind, f.status AS finding_status
"""


def published_visits(tx, ws: str) -> set[str]:
    """Visits with at least one officially published source or an approved report."""
    rows = tx.q(
        "MATCH (s:Source {ws: $ws, status: 'approved'})-[:FROM_VISIT]->(v:Visit) RETURN DISTINCT v.id AS id", ws=ws)
    rows += tx.q(
        "MATCH (d:DocRevision {ws: $ws, doc: 'report', status: 'approved'})-[:REPORT_OF]->(v:Visit) "
        "RETURN DISTINCT v.id AS id", ws=ws)
    return {r["id"] for r in rows}


def locations(tx, ws: str, viewer: str | None = None) -> list[dict]:
    """Places with their visit counts. Other people's visits that never published anything
    are not counted; the viewer's own visits always are."""
    locs = tx.q(
        """
        MATCH (l:Location {ws: $ws})
        RETURN l.id AS id, l.name AS name, l.kind AS kind, l.code AS code,
               l.aliases AS aliases, l.area_label AS area_label
        ORDER BY l.kind DESC, l.name
        """,
        ws=ws,
    )
    visits = tx.q(
        "MATCH (v:Visit {ws: $ws})-[:AT]->(l:Location) MATCH (v)-[:BY]->(u:User) "
        "RETURN v.id AS id, v.date AS date, l.id AS loc, u.id AS by_id",
        ws=ws,
    )
    shown = published_visits(tx, ws)
    for l in locs:
        mine = [v for v in visits if v["loc"] == l["id"] and (v["id"] in shown or v["by_id"] == viewer)]
        l["visits"] = len(mine)
        l["last_visit"] = max((v["date"] for v in mine if v["date"]), default=None)
    return locs


def issues(tx, ws: str, kind: str) -> list[dict]:
    """Issues relevant to one kind of location (ship or cell_site): those a finding about a
    location of that kind reports or fixes, or that a finding about equipment of a model
    installed at such a location reports or fixes."""
    by_place = tx.q(
        "MATCH (l:Location {ws: $ws, kind: $kind})<-[:ABOUT]-(f:Finding {ws: $ws})-[:REPORTS|FIXES]->(i:Issue {ws: $ws}) "
        "RETURN DISTINCT i.id AS id, i.label AS label",
        ws=ws, kind=kind)
    by_model = tx.q(
        "MATCH (l:Location {ws: $ws, kind: $kind})-[:HAS_EQUIPMENT]->(:Equipment)-[:OF_MODEL]->(m:Model)"
        "<-[:OF_MODEL]-(e:Equipment)<-[:CONCERNS]-(f:Finding {ws: $ws})-[:REPORTS|FIXES]->(i:Issue {ws: $ws}) "
        "RETURN DISTINCT i.id AS id, i.label AS label",
        ws=ws, kind=kind)
    return sorted({r["id"]: r for r in by_place + by_model}.values(), key=lambda r: r["id"])


def location(tx, ws: str, loc: str) -> dict | None:
    return tx.one(
        """
        MATCH (l:Location {id: $loc, ws: $ws})
        RETURN l.id AS id, l.name AS name, l.kind AS kind, l.code AS code,
               l.aliases AS aliases, l.area_label AS area_label
        """,
        ws=ws, loc=loc,
    )


def equipment(tx, ws: str, loc: str) -> list[dict]:
    return tx.q(
        """
        MATCH (l:Location {id: $loc, ws: $ws})-[:HAS_EQUIPMENT]->(e:Equipment)
        OPTIONAL MATCH (e)-[:OF_MODEL]->(m:Model)
        RETURN e.id AS id, e.label AS label, e.area AS area, e.aliases AS aliases,
               m.id AS model_id, m.name AS model, m.cls AS cls
        ORDER BY e.id
        """,
        ws=ws, loc=loc,
    )


def local_findings(tx, ws: str, loc: str, statuses=("approved",)) -> list[dict]:
    """Findings recorded at this location, newest first."""
    return tx.q(
        f"""
        MATCH (l:Location {{id: $loc, ws: $ws}})<-[:ABOUT]-(f:Finding {{ws: $ws}})
              -[:EVIDENCED_BY]->(s:Source {{ws: $ws}})
        WHERE f.status IN $st AND (f.status = 'superseded' OR s.status = f.status)
        MATCH (s)-[:FROM_VISIT]->(v:Visit)-[:BY]->(u:User)
        OPTIONAL MATCH (f)-[:CONCERNS]->(e:Equipment)
        OPTIONAL MATCH (e)-[:OF_MODEL]->(m:Model)
        OPTIONAL MATCH (f)-[ir:REPORTS|FIXES]->(i:Issue)
        OPTIONAL MATCH (f)-[:SUPERSEDES]->(old:Finding)-[:EVIDENCED_BY]->(olds:Source)
        OPTIONAL MATCH (newer:Finding {{status: 'approved'}})-[:SUPERSEDES]->(f)
        OPTIONAL MATCH (newer)-[:EVIDENCED_BY]->(news:Source)
        RETURN {_SRC_COLS}, l.id AS location_id, l.name AS location,
               e.id AS equipment_id, e.label AS equipment, m.name AS model,
               i.id AS issue_id, i.label AS issue, type(ir) AS issue_rel,
               v.id AS visit_id, u.name AS by, olds.id AS supersedes, news.id AS superseded_by
        ORDER BY s.date DESC, s.id DESC
        """,
        ws=ws, loc=loc, st=list(statuses),
    )


def related_findings(tx, ws: str, loc: str, statuses=("approved",)) -> list[dict]:
    """Findings at OTHER locations reached only through a shared equipment Model.

    (here)-[:HAS_EQUIPMENT]->(e)-[:OF_MODEL]->(m)<-[:OF_MODEL]-(oe)<-[:HAS_EQUIPMENT]-(other)
    (f)-[:CONCERNS]->(oe), (f)-[:EVIDENCED_BY]->(s)
    """
    return tx.q(
        f"""
        MATCH (here:Location {{id: $loc, ws: $ws}})-[:HAS_EQUIPMENT]->(e:Equipment)
              -[:OF_MODEL]->(m:Model {{ws: $ws}})<-[:OF_MODEL]-(oe:Equipment)
              <-[:HAS_EQUIPMENT]-(other:Location {{ws: $ws}})
        WHERE other.id <> here.id
        MATCH (f:Finding {{ws: $ws}})-[:CONCERNS]->(oe)
        MATCH (f)-[:EVIDENCED_BY]->(s:Source {{ws: $ws}})
        WHERE f.status IN $st AND (f.status = 'superseded' OR s.status = f.status)
        MATCH (s)-[:FROM_VISIT]->(v:Visit)
        OPTIONAL MATCH (f)-[ir:REPORTS|FIXES]->(i:Issue)
        OPTIONAL MATCH (newer:Finding {{status: 'approved'}})-[:SUPERSEDES]->(f)
        OPTIONAL MATCH (newer)-[:EVIDENCED_BY]->(news:Source)
        OPTIONAL MATCH (f)-[:SUPERSEDES]->(old:Finding)-[:EVIDENCED_BY]->(olds:Source)
        RETURN {_SRC_COLS}, other.id AS location_id, other.name AS location,
               other.kind AS location_kind,
               e.id AS here_equipment_id, e.label AS here_equipment,
               oe.id AS equipment_id, oe.label AS equipment, m.id AS model_id, m.name AS model,
               i.id AS issue_id, i.label AS issue, type(ir) AS issue_rel, v.id AS visit_id,
               olds.id AS supersedes, news.id AS superseded_by,
               EXISTS {{ MATCH (f)-[:CONFLICTS_WITH]-(:Finding {{status: 'approved'}}) }} AS contested
        ORDER BY s.date DESC, s.id DESC
        """,
        ws=ws, loc=loc, st=list(statuses),
    )


def conflicts(tx, ws: str, loc: str) -> list[dict]:
    """Approved findings at this location that contradict each other, unresolved."""
    return tx.q(
        """
        MATCH (l:Location {id: $loc, ws: $ws})<-[:ABOUT]-(a:Finding {status: 'approved', ws: $ws})
              -[:CONFLICTS_WITH]-(b:Finding {status: 'approved', ws: $ws})-[:ABOUT]->(l)
        WHERE a.date >= b.date AND a.id <> b.id
        MATCH (a)-[:EVIDENCED_BY]->(sa:Source {status: 'approved'})
        MATCH (b)-[:EVIDENCED_BY]->(sb:Source {status: 'approved'})
        OPTIONAL MATCH (a)-[:CONCERNS]->(e:Equipment)
        OPTIONAL MATCH (a)-[:REPORTS|FIXES]->(i:Issue)
        RETURN sa.id AS a_sid, sa.date AS a_date, sa.text AS a_text,
               sb.id AS b_sid, sb.date AS b_date, sb.text AS b_text,
               e.label AS equipment, i.label AS issue
        ORDER BY sa.id
        """,
        ws=ws, loc=loc,
    )


def missing_evidence(tx, ws: str, loc: str) -> list[dict]:
    """Installed equipment with no approved finding at all."""
    return tx.q(
        """
        MATCH (l:Location {id: $loc, ws: $ws})-[:HAS_EQUIPMENT]->(e:Equipment)
        WHERE NOT EXISTS {
            MATCH (e)<-[:CONCERNS]-(f:Finding {status: 'approved'})-[:EVIDENCED_BY]->(:Source {status: 'approved'})
        }
        OPTIONAL MATCH (e)-[:OF_MODEL]->(m:Model)
        RETURN e.id AS equipment_id, e.label AS equipment, m.name AS model, e.area AS area
        ORDER BY e.id
        """,
        ws=ws, loc=loc,
    )


def pending_count(tx, ws: str, loc: str) -> int:
    row = tx.one(
        """
        MATCH (l:Location {id: $loc, ws: $ws})<-[:ABOUT]-(f:Finding {status: 'pending', ws: $ws})
        RETURN count(f) AS n
        """,
        ws=ws, loc=loc,
    )
    return row["n"] if row else 0


def timeline(tx, ws: str, loc: str, viewer: str | None = None) -> list[dict]:
    """Dated visits with their officially published (approved or superseded) sources and the
    highest-version approved visit report with its approver. Other people's visits appear only
    once they have a published source or an approved report; `viewer` always sees their own."""
    visits = tx.q(
        """
        MATCH (v:Visit {ws: $ws})-[:AT]->(l:Location {id: $loc, ws: $ws})
        MATCH (v)-[:BY]->(u:User)
        RETURN v.id AS id, v.date AS date, v.purpose AS purpose, v.status AS status,
               u.id AS by_id, u.name AS by
        ORDER BY v.date DESC, v.id DESC
        """,
        ws=ws, loc=loc,
    )
    reports = tx.q(
        """
        MATCH (v:Visit {ws: $ws})-[:AT]->(:Location {id: $loc, ws: $ws})
        MATCH (r:DocRevision {doc: 'report', status: 'approved'})-[:REPORT_OF]->(v)
        OPTIONAL MATCH (rv:Review)-[:DECIDES]->(r)
        OPTIONAL MATCH (rv)-[:BY]->(ru:User)
        RETURN v.id AS visit_id, r.id AS report_id, r.body AS report, coalesce(r.version, 1) AS report_version,
               ru.name AS report_approver
        ORDER BY report_version
        """,
        ws=ws, loc=loc,
    )
    srcs = tx.q(
        """
        MATCH (v:Visit {ws: $ws})-[:AT]->(:Location {id: $loc, ws: $ws})
        MATCH (s:Source {ws: $ws})-[:FROM_VISIT]->(v)
        MATCH (f:Finding)-[:EVIDENCED_BY]->(s)
        WHERE f.status IN ['approved', 'superseded'] AND s.status = 'approved'
        OPTIONAL MATCH (rv:Review)-[:DECIDES]->(f)
        OPTIONAL MATCH (rv)-[:BY]->(ru:User)
        RETURN v.id AS visit_id, s.id AS sid, s.date AS date, s.text AS text, s.media AS media,
               f.status AS finding_status, ru.name AS approver
        ORDER BY s.id
        """,
        ws=ws, loc=loc,
    )
    by_visit: dict[str, list] = {}
    for s in srcs:
        by_visit.setdefault(s["visit_id"], []).append(s)
    official = {r["visit_id"]: r for r in reports}  # ascending version: the last one wins
    out = []
    for v in visits:
        v["sources"] = by_visit.get(v["id"], [])
        rep = official.get(v["id"])
        v.update(report_id=rep and rep["report_id"], report=rep and rep["report"],
                 report_version=rep and rep["report_version"], report_approver=rep and rep["report_approver"])
        if v["sources"] or rep or v["by_id"] == viewer:
            out.append(v)
    return out


def source(tx, ws: str, sid: str) -> dict | None:
    return tx.one(
        """
        MATCH (s:Source {id: $sid, ws: $ws})-[:FROM_VISIT]->(v:Visit)-[:AT]->(l:Location)
        MATCH (s)-[:BY]->(u:User)
        OPTIONAL MATCH (f:Finding)-[:EVIDENCED_BY]->(s)
        OPTIONAL MATCH (f)-[:CONCERNS]->(e:Equipment)
        OPTIONAL MATCH (e)-[:OF_MODEL]->(m:Model)
        OPTIONAL MATCH (rv:Review)-[:DECIDES]->(f)
        OPTIONAL MATCH (rv)-[:BY]->(ru:User)
        OPTIONAL MATCH (newer:Finding {status: 'approved'})-[:SUPERSEDES]->(f)
        OPTIONAL MATCH (newer)-[:EVIDENCED_BY]->(news:Source)
        RETURN s.id AS sid, s.date AS date, s.text AS text, s.status AS status, s.media AS media,
               s.submitted_text AS submitted_text, u.id AS author_id, u.name AS by, v.id AS visit_id, v.date AS visit_date,
               v.purpose AS purpose, l.id AS location_id, l.name AS location, l.kind AS location_kind,
               f.id AS fid, f.status AS finding_status, f.kind AS finding_kind,
               e.id AS equipment_id, e.label AS equipment, m.name AS model,
               rv.decision AS decision, rv.at AS decided_at, ru.name AS reviewer, rv.note AS review_note,
               news.id AS superseded_by
        """,
        ws=ws, sid=sid,
    )


def model_path(tx, ws: str, loc: str, sid: str) -> list[dict]:
    """The actual graph path from a location to a source through a shared model."""
    return tx.q(
        """
        MATCH p = (here:Location {id: $loc, ws: $ws})-[:HAS_EQUIPMENT]->(e:Equipment)
                  -[:OF_MODEL]->(m:Model)<-[:OF_MODEL]-(oe:Equipment)<-[:HAS_EQUIPMENT]-(other:Location)
        WHERE other.id <> here.id
        MATCH q = (f:Finding {status: 'approved'})-[:CONCERNS]->(oe)
        MATCH (f)-[:EVIDENCED_BY]->(s:Source {id: $sid, ws: $ws, status: 'approved'})
        RETURN [n IN nodes(p) | n.id] AS ids,
               [r IN relationships(p) | type(r)] AS rels,
               here.name AS here, e.label AS here_equipment, e.id AS here_equipment_id,
               m.name AS model, other.name AS other, oe.label AS other_equipment,
               oe.id AS other_equipment_id, f.id AS fid, s.id AS sid, s.date AS date
        """,
        ws=ws, loc=loc, sid=sid,
    )


def search(tx, ws: str, term: str) -> dict:
    """Search places, equipment aliases, models and issues; return approved evidence."""
    t = term.strip().lower()
    if not t:
        return {"locations": [], "results": [], "history": []}
    locs = tx.q(
        """
        MATCH (l:Location {ws: $ws})
        WHERE toLower(l.name) CONTAINS $t OR toLower(l.code) CONTAINS $t
              OR any(a IN l.aliases WHERE toLower(a) CONTAINS $t OR $t CONTAINS toLower(a))
        RETURN l.id AS id, l.name AS name, l.kind AS kind, l.code AS code
        ORDER BY l.name
        """,
        ws=ws, t=t,
    )
    rows = tx.q(
        """
        MATCH (f:Finding {ws: $ws})-[:EVIDENCED_BY]->(s:Source {ws: $ws, status: 'approved'})
        WHERE f.status IN ['approved', 'superseded']
        MATCH (f)-[:ABOUT]->(l:Location)
        OPTIONAL MATCH (f)-[:CONCERNS]->(e:Equipment)
        OPTIONAL MATCH (e)-[:OF_MODEL]->(m:Model)
        OPTIONAL MATCH (f)-[:REPORTS|FIXES]->(i:Issue)
        WITH f, s, l, e, m, i
        WHERE toLower(s.text) CONTAINS $t OR toLower(f.text) CONTAINS $t OR toLower(s.id) = $t
           OR (e IS NOT NULL AND (toLower(e.label) CONTAINS $t OR toLower(e.id) = $t
               OR any(a IN e.aliases WHERE toLower(a) = $t)))
           OR (m IS NOT NULL AND toLower(m.name) CONTAINS $t)
           OR (i IS NOT NULL AND (toLower(i.label) CONTAINS $t
               OR any(k IN i.keywords WHERE toLower(k) = $t)))
           OR toLower(l.name) CONTAINS $t OR toLower(l.code) CONTAINS $t
           OR any(a IN l.aliases WHERE toLower(a) CONTAINS $t OR $t CONTAINS toLower(a))
        RETURN s.id AS sid, s.date AS date, f.text AS text, f.status AS finding_status,
               l.id AS location_id, l.name AS location, e.label AS equipment, m.name AS model,
               i.label AS issue
        ORDER BY s.date DESC, s.id DESC
        """,
        ws=ws, t=t,
    )
    return {
        "locations": locs,
        "results": [r for r in rows if r["finding_status"] == "approved"],
        "history": [r for r in rows if r["finding_status"] == "superseded"],
    }


def equipment_question(tx, ws: str, loc: str, term: str) -> dict:
    """What approved evidence exists for an equipment label/alias at one location?"""
    t = term.strip().lower()
    eqs = tx.q(
        """
        MATCH (l:Location {id: $loc, ws: $ws})-[:HAS_EQUIPMENT]->(e:Equipment)
        WHERE toLower(e.label) CONTAINS $t OR toLower(e.id) = $t
              OR any(a IN e.aliases WHERE toLower(a) CONTAINS $t)
        OPTIONAL MATCH (e)-[:OF_MODEL]->(m:Model)
        RETURN e.id AS equipment_id, e.label AS equipment, m.name AS model
        """,
        ws=ws, loc=loc, t=t,
    )
    out = []
    for e in eqs:
        rows = tx.q(
            """
            MATCH (e:Equipment {id: $eid, ws: $ws})<-[:CONCERNS]-(f:Finding {status: 'approved'})
                  -[:EVIDENCED_BY]->(s:Source {status: 'approved'})
            RETURN s.id AS sid, s.date AS date, s.text AS text
            ORDER BY s.date DESC
            """,
            ws=ws, eid=e["equipment_id"],
        )
        out.append({**e, "evidence": rows})
    return {"matches": out}


def pages(tx, ws: str, loc: str) -> list[dict]:
    """Field page versions for a location, newest first, with cited sources."""
    rows = tx.q(
        """
        MATCH (d:DocRevision {doc: 'page', ws: $ws})-[:DOCUMENTS]->(:Location {id: $loc, ws: $ws})
        WHERE d.status = 'approved'
        OPTIONAL MATCH (rv:Review)-[:DECIDES]->(d)
        OPTIONAL MATCH (rv)-[:BY]->(ru:User)
        OPTIONAL MATCH (d)-[:CITES]->(s:Source)
        WITH d, ru, collect(s.id) AS cites
        RETURN d.id AS id, d.version AS version, d.title AS title, d.body AS body,
               d.at AS at, ru.name AS approver, cites
        ORDER BY d.version DESC
        """,
        ws=ws, loc=loc,
    )
    return rows
