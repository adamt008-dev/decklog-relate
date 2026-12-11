"""Mission Brief assembly. Every line in the brief comes from one live Relate read
and carries the source ID, date and location of the approved note behind it."""
from __future__ import annotations

from datetime import datetime, timezone

from . import queries

LOCAL_LIMIT = 6
RELATED_LIMIT = 4


def _line(r: dict, *, related: bool, here: dict | None = None) -> dict:
    line = {
        "sid": r["sid"], "date": r["date"], "text": r["text"],
        "location_id": r["location_id"], "location": r["location"],
        "equipment": r.get("equipment"), "model": r.get("model"),
        "issue": r.get("issue"), "supersedes": r.get("supersedes"),
        "media": bool(r.get("media")), "related": related, "contested": bool(r.get("contested")),
    }
    if related:
        line["via"] = {
            "here_equipment": r["here_equipment"], "here_equipment_id": r["here_equipment_id"],
            "other_equipment_id": r["equipment_id"], "model": r["model"],
        }
        line["label"] = (f"Related observation from {r['location']}: same {r['model']} model as "
                         f"{here['name']}'s {r['here_equipment'].lower()}")
    return line


def build(tx, ws: str, loc: str, now: str | None = None) -> dict | None:
    here = queries.location(tx, ws, loc)
    if here is None:
        return None
    eq = queries.equipment(tx, ws, loc)
    local = queries.local_findings(tx, ws, loc)
    related_rows = queries.related_findings(tx, ws, loc)
    local_issues = {r["issue_id"] for r in local if r["issue_id"]}

    # Rank related evidence: shares an issue with local history, then any issue, then recency.
    def rank(r):
        return (1 if r.get("contested") else 0,
                0 if r["issue_id"] in local_issues else 1 if r["issue_id"] else 2,
                "" if not r["date"] else "".join(chr(255 - ord(c)) for c in r["date"]))
    related_rows = sorted(related_rows, key=rank)
    # Retired advice reached by the same paths -- history only, never current advice.
    retired = []
    for r in queries.local_findings(tx, ws, loc, statuses=("superseded",)):
        retired.append({"sid": r["sid"], "date": r["date"], "location": r["location"],
                        "superseded_by": r["superseded_by"], "related": False})
    for r in queries.related_findings(tx, ws, loc, statuses=("superseded",)):
        retired.append({"sid": r["sid"], "date": r["date"], "location": r["location"],
                        "superseded_by": r["superseded_by"], "related": True})

    local_lines = [_line(r, related=False) for r in local]
    related_lines = [_line(r, related=True, here=here) for r in related_rows]
    conflicts = queries.conflicts(tx, ws, loc)
    missing = queries.missing_evidence(tx, ws, loc)
    timeline = queries.timeline(tx, ws, loc)
    report = next((v for v in timeline if v["report_id"]), None)
    photo = next((l for l in local_lines if l["media"]), None)

    summary = []
    if related_lines and related_lines[0]["issue"] and not related_lines[0]["contested"]:
        r = related_lines[0]
        summary.append({
            "text": f"{r['issue']}: a related crew on {r['location']} ({r['model']}) recorded the "
                    f"current approach; it is a related observation, not proof this "
                    f"{'ship' if here['kind'] == 'ship' else 'site'} has the fault.",
            "sid": r["sid"], "date": r["date"], "location": r["location"]})
    if local_lines:
        r = local_lines[0]
        summary.append({"text": f"Latest local record: {r['equipment'] or 'general'}.",
                        "sid": r["sid"], "date": r["date"], "location": r["location"]})
    for c in conflicts:
        summary.append({"text": f"Unresolved disagreement about the {c['equipment'].lower()}.",
                        "sid": f"{c['b_sid']} vs {c['a_sid']}", "date": c["a_date"],
                        "location": here["name"]})

    dates = [l["date"] for l in local_lines + related_lines if l["date"]]
    return {
        "location": here,
        "equipment": eq,
        "generated_at": now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "evidence_through": max(dates) if dates else None,
        "summary": summary,
        "local": local_lines,
        "related": related_lines,
        "retired": retired,
        "conflicts": conflicts,
        "missing": missing,
        "pending_count": queries.pending_count(tx, ws, loc),
        "report": ({"visit_id": report["id"], "date": report["date"], "body": report["report"],
                    "approver": report["report_approver"], "version": report["report_version"]} if report else None),
        "photo": photo,
        "caveat": ("Related observations come from other locations that have the same equipment "
                   "model. They are leads for the crew, not proof that this location has the fault."),
    }
