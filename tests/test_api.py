"""Public API: sessions, capture/wrap-up/review workflow, permissions and retries."""
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from conftest import DEMO_PASSWORD
from decklog.demo import fresh_copy
from decklog.fixtures.ships import PRIVATE_SENTINEL
from decklog.server import create_app


def _img(fmt="PNG"):
    buf = io.BytesIO()
    Image.new("RGB", (2, 2), "teal").save(buf, fmt)
    return buf.getvalue()


PNG = _img()


@pytest.fixture
def app(seeded_template, tmp_path, data_dir):
    a = create_app(fresh_copy(seeded_template, tmp_path / "api.rl"), data_dir, demo_login=True)
    yield a
    a.state.store.close()


def login(app, uid):
    c = TestClient(app)
    r = c.post("/api/session", json={"user_id": uid, "password": DEMO_PASSWORD})
    assert r.status_code == 200, r.text
    c.headers["X-DeckLog-User"] = uid
    return c


def new_visit(c, vid="v-test-0001", loc="loc-harbor-light"):
    r = c.post("/api/visits", json={"id": vid, "location_id": loc, "purpose": "Test visit"})
    assert r.status_code == 200, r.text
    return r.json()


def note(c, cid, vid="v-test-0001", text="private words", kind="note", files=None):
    return c.post("/api/captures", data={"id": cid, "visit_id": vid, "kind": kind, "text": text}, files=files)


def test_signed_out_requests_are_refused(app):
    c = TestClient(app)
    for path in ("/api/locations", "/api/brief/loc-harbor-light", "/api/brief/loc-harbor-light.pdf",
                 "/api/search?q=sync", "/api/sources/CS-07", "/api/sources/HL-08/media"):
        assert c.get(path).status_code == 401, path


def test_stale_tab_cannot_act_or_sign_out_new_user(app):
    c = login(app, "tech-rosa")
    stale = TestClient(app, cookies=c.cookies)
    stale.headers["X-DeckLog-User"] = "tech-rosa"
    c.post("/api/session", json={"user_id": "tech-malik", "password": DEMO_PASSWORD})  # account switch in another tab
    stale.cookies = c.cookies
    r = stale.post("/api/visits", json={"id": "v-stale-0001", "location_id": "loc-harbor-light"})
    assert r.status_code == 409 and r.json() == {"error": "identity_changed", "current": "tech-malik"}
    assert stale.post("/api/logout").status_code == 409
    assert c.get("/api/me").json()["id"] == "tech-malik"


def test_visit_and_capture_retries_are_idempotent_and_parent_first(app):
    rosa = login(app, "tech-rosa")
    assert note(rosa, "c-orphan-0001", vid="v-not-yet-0001").json()["error"] == "visit_not_synced"
    assert new_visit(rosa)["created"] is True
    assert new_visit(rosa)["created"] is False
    r1 = note(rosa, "c-test-0001")
    r2 = note(rosa, "c-test-0001")  # server committed, client lost the reply, retried
    assert r1.json()["created"] is True and r2.json()["created"] is False
    caps = rosa.get("/api/visits/v-test-0001").json()["captures"]
    assert [c["id"] for c in caps] == ["c-test-0001"]
    malik = login(app, "tech-malik")
    assert malik.post("/api/visits", json={"id": "v-test-0001", "location_id": "loc-harbor-light"}).status_code == 409
    assert note(malik, "c-test-0001").status_code == 409


def test_private_capture_never_reaches_coworker_or_reviewer(app):
    rosa = login(app, "tech-rosa")
    new_visit(rosa)
    note(rosa, "c-photo-0001", kind="photo", text="", files={"file": ("p.png", PNG, "image/png")})
    note(rosa, "c-note-00001", text="SECRET-OTTER-1122 raw words")
    assert rosa.get("/api/captures/c-photo-0001/media").status_code == 200
    malik, ines = login(app, "tech-malik"), login(app, "rev-ines")
    for other in (malik, ines):
        assert other.get("/api/captures/c-photo-0001/media").status_code == 404
        detail = other.get("/api/visits/v-test-0001").json()
        assert "captures" not in detail and "SECRET-OTTER" not in str(detail)
    r = rosa.post("/api/visits/v-test-0001/wrapup", json={"items": [
        {"capture_id": "c-note-00001", "share": True, "text": "   "}]})
    assert r.status_code == 400 and r.json()["error"] == "blank_share"
    r = rosa.post("/api/visits/v-test-0001/wrapup", json={"items": [
        {"capture_id": "c-note-00001", "share": True, "text": "Console boot time normal.", "equipment_id": "HL-CON-1"},
        {"capture_id": "c-photo-0001", "share": False}]})
    assert r.status_code == 200, r.text
    sid = r.json()["created"][0]
    assert sid == "HL-10"
    assert malik.get(f"/api/sources/{sid}").status_code == 404  # pending: author and reviewers only
    assert "Console boot time normal" in ines.get(f"/api/sources/{sid}").text
    q = ines.get("/api/review/queue").json()
    item = next(f for f in q["findings"] if f["sid"] == sid)
    assert "SECRET-OTTER" not in str(q) and item["source_text"] == "Console boot time normal."
    assert malik.get("/api/review/queue").status_code == 403


def test_hl09_approval_updates_brief_page_and_report_exactly_once(app):
    ines, jonah, malik = login(app, "rev-ines"), login(app, "rev-jonah"), login(app, "tech-malik")
    before = malik.get("/api/brief/loc-harbor-light").json()
    pages_before = malik.get("/api/locations/loc-harbor-light").json()["pages"]
    assert "HL-09" not in str(before["local"]) and "HL-04" in {l["sid"] for l in before["local"]}
    q = ines.get("/api/review/queue").json()
    hl09 = next(f for f in q["findings"] if f["sid"] == "HL-09")
    assert PRIVATE_SENTINEL not in str(q)
    assert hl09["corrects_sid"] == "HL-04" and "CS-07" in {s["sid"] for s in hl09["supporting"]}
    assert ines.post("/api/review/findings/f-HL-09", json={"decision": "approved"}).json()["error"] == "stale_revision"
    r1 = ines.post("/api/review/findings/f-HL-09", json={"decision": "approved", "rev": hl09["rev"]}).json()
    r2 = ines.post("/api/review/findings/f-HL-09", json={"decision": "approved", "rev": hl09["rev"]}).json()
    r3 = jonah.post("/api/review/findings/f-HL-09", json={"decision": "rejected", "rev": hl09["rev"], "note": "x"})
    assert r1["already"] is False and r1["page"]["version"] == len(pages_before) + 1
    assert r2["already"] is True and r3.status_code == 409
    pages_after = malik.get("/api/locations/loc-harbor-light").json()["pages"]
    assert len(pages_after) == len(pages_before) + 1 and pages_after[1]["body"] == pages_before[0]["body"]
    after = malik.get("/api/brief/loc-harbor-light").json()
    local = {l["sid"] for l in after["local"]}
    assert "HL-09" in local and "HL-04" not in local
    assert any(r["sid"] == "HL-04" and r["superseded_by"] == "HL-09" for r in after["retired"])
    src = malik.get("/api/sources/HL-09").json()
    assert src["reviewer"].startswith("Ines Calder") and src["status"] == "approved"
    report = ines.post("/api/review/reports/report-v-HL-3", json={"decision": "approved"})
    assert report.status_code in (200, 404)
    for resp in (malik.get("/api/brief/loc-harbor-light"), malik.get("/api/search?q=sync"),
                 malik.get("/api/brief/loc-harbor-light.pdf"), malik.get("/api/sources/HL-09")):
        assert PRIVATE_SENTINEL.encode() not in resp.content


def test_new_visit_report_needs_decided_findings_and_approves_once(app):
    rosa, ines = login(app, "tech-rosa"), login(app, "rev-ines")
    new_visit(rosa)
    note(rosa, "c-note-00001", text="raw")
    sid = rosa.post("/api/visits/v-test-0001/wrapup", json={"items": [
        {"capture_id": "c-note-00001", "share": True, "text": "Gyro repeater checked.", "equipment_id": "HL-GYR-1"}]}
    ).json()["created"][0]
    rid = "report-v-test-0001"
    assert ines.post(f"/api/review/reports/{rid}", json={"decision": "approved"}).json()["error"] == "findings_pending"
    rev = next(f for f in ines.get("/api/review/queue").json()["findings"] if f["sid"] == sid)["rev"]
    ines.post(f"/api/review/findings/f-{sid}", json={"decision": "approved", "rev": rev})
    assert ines.post(f"/api/review/reports/{rid}", json={"decision": "approved"}).json()["already"] is False
    assert ines.post(f"/api/review/reports/{rid}", json={"decision": "approved"}).json()["already"] is True
    tl = rosa.get("/api/locations/loc-harbor-light").json()["timeline"]
    v = next(v for v in tl if v["id"] == "v-test-0001")
    assert v["report_approver"].startswith("Ines") and sid in v["report"]


def test_rejection_and_withdrawal_never_publish(app):
    rosa, ines, malik = login(app, "tech-rosa"), login(app, "rev-ines"), login(app, "tech-malik")
    new_visit(rosa)
    note(rosa, "c-note-00001"); note(rosa, "c-note-00002")
    s1, s2 = rosa.post("/api/visits/v-test-0001/wrapup", json={"items": [
        {"capture_id": "c-note-00001", "share": True, "text": "Fan noise heard once."},
        {"capture_id": "c-note-00002", "share": True, "text": "Bilge float sticks."}]}).json()["created"]
    q = {f["sid"]: f for f in ines.get("/api/review/queue").json()["findings"]}
    assert ines.post(f"/api/review/findings/f-{s1}", json={"decision": "rejected", "rev": q[s1]["rev"],
                                                          "note": "Not reproduced"}).status_code == 200
    assert rosa.post(f"/api/sources/{s2}/withdraw").json()["status"] == "withdrawn"
    late = ines.post(f"/api/review/findings/f-{s2}", json={"decision": "approved", "rev": q[s2]["rev"]})
    assert late.status_code == 409
    brief = malik.get("/api/brief/loc-harbor-light").text
    assert "Fan noise heard once" not in brief and "Bilge float sticks" not in brief
    assert malik.get(f"/api/sources/{s1}").status_code == 404 and malik.get(f"/api/sources/{s2}").status_code == 404


def test_deleted_private_audio_is_gone_from_old_url(app):
    rosa = login(app, "tech-rosa")
    new_visit(rosa)
    assert note(rosa, "c-voice-0001", kind="voice", text="typed transcript",
                files={"file": ("v.webm", b"\x1a\x45\xdf\xa3fake", "audio/webm")}).status_code == 200
    url = "/api/captures/c-voice-0001/media"
    assert rosa.get(url).status_code == 200
    assert rosa.delete(url).status_code == 200
    assert rosa.get(url).status_code == 404


def test_cross_workspace_isolation(app):
    tam = login(app, "tech-tam")
    locs = tam.get("/api/locations").json()
    assert [l["id"] for l in locs] == ["iso-harbor-light"]
    for path in ("/api/brief/loc-harbor-light", "/api/brief/loc-harbor-light.pdf", "/api/sources/CS-07",
                 "/api/sources/HL-08/media", "/api/locations/loc-coral-spire", "/api/visits/v-HL-1"):
        assert tam.get(path).status_code == 404, path
    s = tam.get("/api/search?q=harbor light").json()
    assert {r["sid"] for r in s["results"]} == {"ISO-01"}
    b = tam.get("/api/brief/iso-harbor-light").json()
    assert "CS-07" not in str(b) and not b["related"]
    rosa = login(app, "tech-rosa")
    s = rosa.get("/api/search?q=harbor light").json()
    assert "ISO-01" not in {r["sid"] for r in s["results"]} and "ORANGE-FINCH" not in str(s)


def test_shared_photo_follows_source_permissions(app):
    malik, tam = login(app, "tech-malik"), login(app, "tech-tam")
    assert malik.get("/api/sources/HL-08/media").status_code == 200
    assert tam.get("/api/sources/HL-08/media").status_code == 404
    pdf = malik.get("/api/brief/loc-harbor-light.pdf")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
