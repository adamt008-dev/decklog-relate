"""Open issues: location-kind issue lists, abandoned visits, share again, versioned visit reports."""
from test_api import PNG, app, login, new_visit, note  # noqa: F401

HL, CF = "loc-harbor-light", "loc-cedar-flats"
VID = "v-test-0001"
SITE_ISSUES = {"iss-stale-timestamp", "iss-rectifier-fan"}


def share(c, vid, cid, text, **kw):
    r = c.post(f"/api/visits/{vid}/wrapup", json={"items": [{"capture_id": cid, "share": True, "text": text, **kw}]})
    assert r.status_code == 200, r.text
    return r.json()["created"]


def decide(c, sid, decision="approved", **kw):
    rev = next(f for f in c.get("/api/review/queue").json()["findings"] if f["sid"] == sid)["rev"]
    r = c.post(f"/api/review/findings/f-{sid}", json={"decision": decision, "rev": rev, **kw})
    assert r.status_code == 200, r.text


def graph_counts(app):
    return {k: app.state.store.q(f"MATCH (n:{k}) RETURN count(n) AS n")[0]["n"]
            for k in ("Visit", "Capture", "Source", "Finding", "Review", "DocRevision")}


def timeline_ids(c, loc=HL):
    return [v["id"] for v in c.get(f"/api/locations/{loc}").json()["timeline"]]


# ------------------------------------------------------------------ A ----

def test_issue_list_matches_location_kind(app):
    rosa = login(app, "tech-rosa")
    cedar = {i["id"] for i in rosa.get(f"/api/locations/{CF}").json()["issues"]}
    harbor = {i["id"] for i in rosa.get(f"/api/locations/{HL}").json()["issues"]}
    assert cedar and harbor
    assert cedar <= SITE_ISSUES and "iss-chart-sync" not in cedar
    assert harbor.isdisjoint(SITE_ISSUES) and "iss-chart-sync" in harbor


def test_wrapup_rejects_issue_from_the_other_kind(app):
    rosa = login(app, "tech-rosa")
    new_visit(rosa, VID, CF)
    note(rosa, "c-note-00001")
    r = rosa.post(f"/api/visits/{VID}/wrapup", json={"items": [
        {"capture_id": "c-note-00001", "share": True, "text": "Battery fine.", "issue_id": "iss-chart-sync"}]})
    assert r.status_code == 400 and r.json()["error"] == "unknown_issue"
    assert graph_counts(app)["Source"] == 65  # nothing was created
    assert share(rosa, VID, "c-note-00001", "Fan stuck again.", issue_id="iss-rectifier-fan")


# ------------------------------------------------------------------ B ----

def test_abandoned_visit_hidden_from_others_but_not_its_author(app):
    rosa, malik, ines = login(app, "tech-rosa"), login(app, "tech-malik"), login(app, "rev-ines")
    seeded, locs = timeline_ids(malik), malik.get("/api/locations").json()
    new_visit(rosa)
    note(rosa, "c-note-00001")
    assert VID in timeline_ids(rosa) and VID not in timeline_ids(malik) and VID not in timeline_ids(ines)
    assert VID not in str(malik.get(f"/api/brief/{HL}").json())
    assert malik.get("/api/locations").json() == locs  # abandoned visits do not count either
    assert timeline_ids(malik) == seeded
    sid = share(rosa, VID, "c-note-00001", "Gyro checked.", equipment_id="HL-GYR-1")[0]
    assert VID not in timeline_ids(malik)  # pending is not published
    decide(ines, sid)
    assert VID in timeline_ids(malik)


def test_seeded_history_keeps_every_visit_with_a_published_source(app):
    malik = login(app, "tech-malik")
    rows = app.state.store.q(
        "MATCH (s:Source {status: 'approved'})-[:FROM_VISIT]->(v:Visit)-[:AT]->(l:Location {ws: 'ws-demo'}) "
        "RETURN DISTINCT v.id AS vid, l.id AS loc")
    by_loc = {}
    for r in rows:
        by_loc.setdefault(r["loc"], set()).add(r["vid"])
    for loc, vids in by_loc.items():
        shown = timeline_ids(malik, loc)
        assert vids <= set(shown) and len(shown) == len(set(shown)), loc


def test_delete_visit_removes_private_only_visit_and_media(app, tmp_path):
    rosa, malik = login(app, "tech-rosa"), login(app, "tech-malik")
    base = graph_counts(app)
    new_visit(rosa)
    note(rosa, "c-photo-0001", kind="photo", text="", files={"file": ("p.png", PNG, "image/png")})
    note(rosa, "c-note-00001")
    media = [p for p in (tmp_path / "data" / "media").rglob("*") if p.is_file()]
    assert len(media) == 1
    assert malik.delete(f"/api/visits/{VID}").status_code == 404  # not the owner
    assert rosa.get(f"/api/visits/{VID}").status_code == 200
    r = rosa.delete(f"/api/visits/{VID}")
    assert r.status_code == 200 and r.json() == {"deleted": True}
    assert not media[0].exists()
    assert graph_counts(app) == base
    assert rosa.get(f"/api/visits/{VID}").status_code == 404
    assert rosa.get("/api/captures/c-photo-0001/media").status_code == 404
    assert rosa.delete(f"/api/visits/{VID}").json() == {"deleted": False}  # idempotent
    assert rosa.delete("/api/visits/v-never-0001").json() == {"deleted": False}
    assert rosa.delete("/api/visits/x").status_code == 400
    assert VID not in [v["id"] for v in rosa.get("/api/my/visits").json()]


def test_delete_visit_refused_while_anything_is_shared_or_approved(app):
    rosa, ines = login(app, "tech-rosa"), login(app, "rev-ines")
    new_visit(rosa)
    note(rosa, "c-note-00001")
    sid = share(rosa, VID, "c-note-00001", "Gyro checked.", equipment_id="HL-GYR-1")[0]
    for _ in range(2):
        r = rosa.delete(f"/api/visits/{VID}")
        assert r.status_code == 409 and r.json()["error"] == "visit_has_shared_items"
    assert ines.delete(f"/api/visits/{VID}").status_code == 404  # reviewers cannot discard either
    decide(ines, sid)
    assert rosa.delete(f"/api/visits/{VID}").status_code == 409  # approved source
    assert ines.post(f"/api/review/reports/report-{VID}", json={"decision": "approved"}).status_code == 200
    assert rosa.delete(f"/api/visits/{VID}").status_code == 409  # approved report
    assert rosa.get(f"/api/visits/{VID}").json()["sources"][0]["sid"] == sid


def test_delete_visit_with_only_withdrawn_and_rejected_shares(app):
    rosa, ines = login(app, "tech-rosa"), login(app, "rev-ines")
    base = graph_counts(app)
    new_visit(rosa)
    note(rosa, "c-note-00001")
    note(rosa, "c-note-00002")
    s1, s2 = rosa.post(f"/api/visits/{VID}/wrapup", json={"items": [
        {"capture_id": "c-note-00001", "share": True, "text": "One."},
        {"capture_id": "c-note-00002", "share": True, "text": "Two."}]}).json()["created"]
    decide(ines, s1, "rejected", note="nope")
    assert rosa.post(f"/api/sources/{s2}/withdraw").status_code == 200
    r = rosa.delete(f"/api/visits/{VID}")
    assert r.status_code == 200 and r.json() == {"deleted": True}
    assert graph_counts(app) == base  # sources, findings, reviews and the proposed report are gone
    assert not [q for q in ines.get("/api/review/queue").json()["reports"] if q["visit_id"] == VID]


# ------------------------------------------------------------------ C ----

def test_withdrawn_or_rejected_share_can_be_shared_again(app):
    rosa, ines, malik = login(app, "tech-rosa"), login(app, "rev-ines"), login(app, "tech-malik")
    new_visit(rosa)
    note(rosa, "c-note-00001", text="raw")
    s1 = share(rosa, VID, "c-note-00001", "First wording.", equipment_id="HL-GYR-1")[0]
    assert share(rosa, VID, "c-note-00001", "Ignored retry.") == []  # pending: still skipped
    assert rosa.post(f"/api/sources/{s1}/withdraw").status_code == 200
    s2 = share(rosa, VID, "c-note-00001", "Second wording.", equipment_id="HL-GYR-1")[0]
    assert s2 != s1
    caps = rosa.get(f"/api/visits/{VID}").json()["captures"]
    assert [(c["id"], c["sid"], c["share_status"]) for c in caps] == [("c-note-00001", s2, "pending")]
    decide(ines, s2, "rejected", note="redo")
    caps = rosa.get(f"/api/visits/{VID}").json()["captures"]
    assert [(c["sid"], c["share_status"]) for c in caps] == [(s2, "rejected")]
    s3 = share(rosa, VID, "c-note-00001", "Third wording.", equipment_id="HL-GYR-1")[0]
    caps = rosa.get(f"/api/visits/{VID}").json()["captures"]
    assert [(c["sid"], c["share_status"]) for c in caps] == [(s3, "pending")]
    assert [f["sid"] for f in ines.get("/api/review/queue").json()["findings"] if f["visit_id"] == VID] == [s3]
    decide(ines, s3)
    assert share(rosa, VID, "c-note-00001", "Approved already: skipped.") == []
    assert malik.get(f"/api/sources/{s3}").json()["text"] == "Third wording."
    caps = rosa.get(f"/api/visits/{VID}").json()["captures"]
    assert [(c["sid"], c["share_status"]) for c in caps] == [(s3, "approved")]


def test_capture_with_several_shares_keeps_media_rules_on_the_live_one(app, tmp_path):
    rosa, ines = login(app, "tech-rosa"), login(app, "rev-ines")
    new_visit(rosa)
    note(rosa, "c-photo-0001", kind="photo", text="", files={"file": ("p.png", PNG, "image/png")})
    s1 = share(rosa, VID, "c-photo-0001", "Plate photo.", share_media=True)[0]
    rosa.post(f"/api/sources/{s1}/withdraw")
    s2 = share(rosa, VID, "c-photo-0001", "Plate photo again.", share_media=True)[0]
    decide(ines, s2)
    r = rosa.delete("/api/captures/c-photo-0001/media")  # live share is approved: still refused
    assert r.status_code == 409 and r.json()["error"] == "already_decided"
    assert rosa.get("/api/captures/c-photo-0001/media").status_code == 200
    caps = rosa.get(f"/api/visits/{VID}").json()["captures"]
    assert len(caps) == 1 and caps[0]["sid"] == s2 and caps[0]["media_shared"] is True


# ------------------------------------------------------------------ D ----

def _reports(app, vid=VID):
    return app.state.store.q(
        "MATCH (d:DocRevision {doc: 'report'})-[:REPORT_OF]->(:Visit {id: $v}) "
        "RETURN d.id AS id, d.version AS version, d.status AS status ORDER BY d.version", v=vid)


def _report_rows(c, vid=VID, loc=HL):
    return [v for v in c.get(f"/api/locations/{loc}").json()["timeline"] if v["id"] == vid]


def test_late_share_creates_a_new_proposed_report_version(app):
    rosa, ines, malik = login(app, "tech-rosa"), login(app, "rev-ines"), login(app, "tech-malik")
    new_visit(rosa)
    note(rosa, "c-note-00001")
    note(rosa, "c-note-00002")
    note(rosa, "c-note-00003")
    note(rosa, "c-note-00004")
    s1 = share(rosa, VID, "c-note-00001", "Gyro repeater checked.", equipment_id="HL-GYR-1")[0]
    decide(ines, s1)
    assert ines.post(f"/api/review/reports/report-{VID}", json={"decision": "approved"}).status_code == 200
    s2 = share(rosa, VID, "c-note-00002", "Added after approval.")[0]
    assert [(r["id"], r["version"], r["status"]) for r in _reports(app)] == [
        (f"report-{VID}", 1, "approved"), (f"report-{VID}-v2", 2, "proposed")]
    assert app.state.store.q("MATCH (:DocRevision {id: $a})-[:PREVIOUS]->(:DocRevision {id: $b}) RETURN 1 AS x",
                             a=f"report-{VID}-v2", b=f"report-{VID}")
    queue = [r for r in ines.get("/api/review/queue").json()["reports"] if r["visit_id"] == VID]
    assert [r["id"] for r in queue] == [f"report-{VID}-v2"] and queue[0]["version"] == 2
    assert s1 in queue[0]["body"] and s2 in queue[0]["body"] and queue[0]["waiting"] == 1
    # v1 stays the one official report, exactly one per visit
    rows = _report_rows(malik)
    assert len(rows) == 1 and rows[0]["report_id"] == f"report-{VID}" and rows[0]["report_version"] == 1
    assert s2 not in rows[0]["report"]
    detail = rosa.get(f"/api/visits/{VID}").json()
    assert detail["report"]["id"] == f"report-{VID}" and detail["report"]["version"] == 1
    assert detail["newer_report"]["id"] == f"report-{VID}-v2" and detail["newer_report"]["status"] == "proposed"
    assert "newer_report" not in malik.get(f"/api/visits/{VID}").json()
    brief_report = malik.get(f"/api/brief/{HL}").json()["report"]
    assert brief_report is None or s2 not in brief_report["body"]
    # a further share updates the same proposed revision
    s3 = share(rosa, VID, "c-note-00003", "And one more.")[0]
    assert [r["id"] for r in _reports(app)] == [f"report-{VID}", f"report-{VID}-v2"]
    body = ines.get("/api/review/queue").json()["reports"]
    assert any(r["id"] == f"report-{VID}-v2" and s3 in r["body"] for r in body)
    # exactly-once decisions, and still blocked while findings are pending
    r = ines.post(f"/api/review/reports/report-{VID}-v2", json={"decision": "approved"})
    assert r.status_code == 409 and r.json()["error"] == "findings_pending"
    decide(ines, s2)
    decide(ines, s3, "rejected", note="no")
    r = ines.post(f"/api/review/reports/report-{VID}-v2", json={"decision": "approved"})
    assert r.status_code == 200 and r.json()["already"] is False
    assert ines.post(f"/api/review/reports/report-{VID}-v2", json={"decision": "approved"}).json()["already"] is True
    assert ines.post(f"/api/review/reports/report-{VID}", json={"decision": "approved"}).json()["already"] is True
    rows = _report_rows(malik)
    assert len(rows) == 1 and rows[0]["report_id"] == f"report-{VID}-v2" and rows[0]["report_version"] == 2
    assert s1 in rows[0]["report"] and s2 in rows[0]["report"] and s3 not in rows[0]["report"]
    assert rows[0]["report_approver"].startswith("Ines")
    assert malik.get(f"/api/brief/{HL}").json()["report"]["body"] == rows[0]["report"]
    assert not [r for r in ines.get("/api/review/queue").json()["reports"] if r["visit_id"] == VID]
    assert "newer_report" not in rosa.get(f"/api/visits/{VID}").json()
    # a share after v2 started a v3
    share(rosa, VID, "c-note-00004", "Version three.")
    assert [r["id"] for r in _reports(app)][-1] == f"report-{VID}-v3"


def test_rejected_report_revision_is_followed_by_a_new_version(app):
    rosa, ines, malik = login(app, "tech-rosa"), login(app, "rev-ines"), login(app, "tech-malik")
    new_visit(rosa)
    note(rosa, "c-note-00001")
    note(rosa, "c-note-00002")
    note(rosa, "c-note-00003")
    s1 = share(rosa, VID, "c-note-00001", "Gyro repeater checked.", equipment_id="HL-GYR-1")[0]
    decide(ines, s1)
    assert ines.post(f"/api/review/reports/report-{VID}", json={"decision": "approved"}).status_code == 200
    share(rosa, VID, "c-note-00002", "Late one.")
    s2 = next(f["sid"] for f in ines.get("/api/review/queue").json()["findings"] if f["visit_id"] == VID)
    decide(ines, s2)
    assert ines.post(f"/api/review/reports/report-{VID}-v2", json={"decision": "rejected"}).status_code == 200
    assert _report_rows(malik)[0]["report_id"] == f"report-{VID}"  # v1 is still official
    share(rosa, VID, "c-note-00003", "After a rejected revision.")
    assert [(r["id"], r["status"]) for r in _reports(app)] == [
        (f"report-{VID}", "approved"), (f"report-{VID}-v2", "rejected"), (f"report-{VID}-v3", "proposed")]


def test_withdrawn_or_rejected_late_share_removes_the_empty_proposed_revision(app):
    rosa, ines, malik = login(app, "tech-rosa"), login(app, "rev-ines"), login(app, "tech-malik")
    new_visit(rosa)
    for n in (1, 2, 3):
        note(rosa, f"c-note-0000{n}")
    s1 = share(rosa, VID, "c-note-00001", "Gyro repeater checked.", equipment_id="HL-GYR-1")[0]
    decide(ines, s1)
    assert ines.post(f"/api/review/reports/report-{VID}", json={"decision": "approved"}).status_code == 200

    def no_draft():
        assert not [r for r in ines.get("/api/review/queue").json()["reports"] if r["visit_id"] == VID]
        d = rosa.get(f"/api/visits/{VID}").json()
        assert d["report"]["id"] == f"report-{VID}" and d["report"]["version"] == 1 and "newer_report" not in d
        assert [r["id"] for r in _reports(app)] == [f"report-{VID}"]
        assert _report_rows(malik)[0]["report_id"] == f"report-{VID}"
    s2 = share(rosa, VID, "c-note-00002", "Late one.")[0]
    assert rosa.post(f"/api/sources/{s2}/withdraw").status_code == 200
    no_draft()
    s3 = share(rosa, VID, "c-note-00002", "Late one again.")[0]  # share again: v2 is back, same number
    assert [(r["id"], r["status"]) for r in _reports(app)] == [
        (f"report-{VID}", "approved"), (f"report-{VID}-v2", "proposed")]
    assert rosa.get(f"/api/visits/{VID}").json()["newer_report"]["version"] == 2
    decide(ines, s3, "rejected", note="no")  # a rejection leaves nothing new either
    no_draft()
    s4 = share(rosa, VID, "c-note-00003", "Third try.")[0]
    assert [r["id"] for r in _reports(app)] == [f"report-{VID}", f"report-{VID}-v2"]
    assert s4 in next(r for r in ines.get("/api/review/queue").json()["reports"] if r["visit_id"] == VID)["body"]
