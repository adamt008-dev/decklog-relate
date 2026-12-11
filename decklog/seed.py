"""Deterministic, rerunnable seed loader.

`load(tx, data)` turns the fixture dictionary (see decklog/fixtures.py) into the
graph described in docs/GRAPH.md. Every write is a MERGE on a stable id, so
seeding twice yields identical counts and IDs. `ensure_seeded` never touches a
store that already holds a workspace: existing work is left alone.
"""
from __future__ import annotations

SCHEMA = [
    f"CREATE CONSTRAINT {label.lower()}_id IF NOT EXISTS FOR (n:{label}) REQUIRE n.id IS UNIQUE"
    for label in (
        "Workspace", "User", "Location", "Equipment", "Model", "Visit", "Capture",
        "Source", "Finding", "Issue", "Review", "DocRevision",
    )
]


def node(tx, label: str, props: dict) -> None:
    tx.q(f"MERGE (n:{label} {{id: $id}}) SET n += $props", id=props["id"], props=props)


def edge(tx, a: str, a_id: str, rel: str, b: str, b_id: str) -> None:
    found = tx.q(
        f"MATCH (a:{a} {{id: $a}}), (b:{b} {{id: $b}}) MERGE (a)-[:{rel}]->(b) RETURN 1 AS ok",
        a=a_id, b=b_id,
    )
    if not found:
        raise ValueError(f"seed edge {a}:{a_id} -{rel}-> {b}:{b_id} has a missing endpoint")


def _stamp(date: str, minute: int) -> str:
    return f"{date}T{9 + minute // 60:02d}:{minute % 60:02d}:00Z"


def load(tx, data: dict) -> None:
    for stmt in SCHEMA:
        tx.q(stmt)
    for w in data["workspaces"]:
        node(tx, "Workspace", w)
    for u in data["users"]:
        node(tx, "User", u)
        edge(tx, "User", u["id"], "MEMBER_OF", "Workspace", u["ws"])
    for m in data["models"]:
        node(tx, "Model", m)
    for i in data.get("issues", []):
        node(tx, "Issue", i)
    for loc in data["locations"]:
        node(tx, "Location", {k: v for k, v in loc.items() if k != "equipment"})
        edge(tx, "Location", loc["id"], "IN_WORKSPACE", "Workspace", loc["ws"])
        for eq in loc["equipment"]:
            node(tx, "Equipment", {**{k: v for k, v in eq.items() if k != "model"}, "ws": loc["ws"]})
            edge(tx, "Location", loc["id"], "HAS_EQUIPMENT", "Equipment", eq["id"])
            edge(tx, "Equipment", eq["id"], "OF_MODEL", "Model", eq["model"])
    links = []  # supersedes/conflicts are wired after every finding exists
    for v in data["visits"]:
        ws, date = v["ws"], v["date"]
        node(tx, "Visit", {
            "id": v["id"], "ws": ws, "date": date, "purpose": v.get("purpose", ""),
            "status": v.get("status", "ended"), "started_at": _stamp(date, 0),
            "ended_at": _stamp(date, 240) if v.get("status", "ended") == "ended" else "",
        })
        edge(tx, "Visit", v["id"], "AT", "Location", v["location"])
        edge(tx, "Visit", v["id"], "BY", "User", v["by"])
        for n, note in enumerate(v.get("notes", [])):
            _note(tx, v, n, note, links)
    for rel, a, b, status in links:
        if rel == "SUPERSEDES" and status != "approved":
            # A pending correction only *proposes* to replace the older finding.
            edge(tx, "Finding", a, "CORRECTS", "Finding", b)
            continue
        edge(tx, "Finding", a, rel, "Finding", b)
        if rel == "SUPERSEDES":
            tx.q("MATCH (f:Finding {id: $id}) SET f.status = 'superseded'", id=b)
    for page in data.get("pages", []):
        _page(tx, page)
    from .records import seed_documents  # after every finding and review exists
    seed_documents(tx, data)


def _note(tx, v: dict, n: int, note: dict, links: list) -> None:
    ws, date, sid = v["ws"], v["date"], note.get("source")
    cap = note.get("capture") or f"cap-{sid or v['id'] + '-' + str(n + 1)}"
    at = _stamp(date, 10 + n * 7)
    node(tx, "Capture", {
        "id": cap, "ws": ws, "kind": note.get("kind", "note"), "text": note["private"],
        "caption": note.get("caption", ""), "media": note.get("media", ""),
        "transcript_by": "", "created_at": at,
    })
    edge(tx, "Capture", cap, "IN_VISIT", "Visit", v["id"])
    edge(tx, "Capture", cap, "BY", "User", v["by"])
    if not sid:
        return  # the technician kept this capture private
    status = note.get("status", "approved")
    node(tx, "Source", {
        "id": sid, "ws": ws, "date": date, "text": note["shared"], "audience": "workspace",
        "status": status, "media": note.get("media", "") if note.get("share_media") else "",
    })
    edge(tx, "Source", sid, "SHARED_FROM", "Capture", cap)
    edge(tx, "Source", sid, "FROM_VISIT", "Visit", v["id"])
    edge(tx, "Source", sid, "BY", "User", v["by"])
    fid = f"f-{sid}"
    node(tx, "Finding", {
        "id": fid, "ws": ws, "text": note.get("finding", note["shared"]), "status": status,
        "kind": note.get("finding_kind", "observation"), "date": date,
    })
    edge(tx, "Finding", fid, "EVIDENCED_BY", "Source", sid)
    edge(tx, "Finding", fid, "ABOUT", "Location", v["location"])
    if note.get("equipment"):
        edge(tx, "Finding", fid, "CONCERNS", "Equipment", note["equipment"])
    if note.get("issue"):
        edge(tx, "Finding", fid, note.get("issue_rel", "REPORTS"), "Issue", note["issue"])
    for key, rel in (("supersedes", "SUPERSEDES"), ("conflicts", "CONFLICTS_WITH")):
        if note.get(key):
            links.append((rel, fid, f"f-{note[key]}", status))
    if status in ("approved", "rejected"):
        rid = f"rev-{sid}"
        node(tx, "Review", {
            "id": rid, "ws": ws, "decision": status, "at": _stamp(date, 300 + n),
            "note": note.get("review_note", ""), "edited": False,
        })
        edge(tx, "Review", rid, "DECIDES", "Finding", fid)
        edge(tx, "Review", rid, "BY", "User", note["reviewer"])
        edge(tx, "Review", rid, "CITES", "Source", sid)


def _page(tx, page: dict) -> None:
    """Living document page: a chain of revisions, each citing its sources."""
    prev = None
    for n, rev in enumerate(page["revisions"], start=1):
        rid = f"{page['id']}-v{n}"
        node(tx, "DocRevision", {
            "id": rid, "ws": page["ws"], "doc": "page", "version": n, "title": page["title"],
            "body": rev["body"], "status": rev.get("status", "approved"), "at": _stamp(rev["date"], 330),
        })
        edge(tx, "DocRevision", rid, "DOCUMENTS", "Location", page["location"])
        edge(tx, "DocRevision", rid, "PROPOSED_BY", "User", rev["by"])
        for sid in rev.get("cites", []):
            edge(tx, "DocRevision", rid, "CITES", "Source", sid)
        if prev:
            edge(tx, "DocRevision", rid, "PREVIOUS", "DocRevision", prev)
        if rev.get("reviewer"):
            node(tx, "Review", {
                "id": f"rev-{rid}", "ws": page["ws"], "decision": rev.get("status", "approved"),
                "at": _stamp(rev["date"], 335), "note": "", "edited": False,
            })
            edge(tx, "Review", f"rev-{rid}", "DECIDES", "DocRevision", rid)
            edge(tx, "Review", f"rev-{rid}", "BY", "User", rev["reviewer"])
        prev = rid


def ensure_seeded(store, data: dict) -> bool:
    """Seed an empty store; return False (and change nothing) if it has data."""
    if store.q("MATCH (w:Workspace) RETURN count(w) AS n")[0]["n"]:
        return False
    store.write(lambda tx: load(tx, data))
    return True


def counts(store) -> dict:
    nodes = store.q("MATCH (n) RETURN labels(n)[0] AS k, count(*) AS n ORDER BY k")
    rels = store.q("MATCH ()-[r]->() RETURN type(r) AS k, count(*) AS n ORDER BY k")
    return {"nodes": {r["k"]: r["n"] for r in nodes}, "rels": {r["k"]: r["n"] for r in rels}}
