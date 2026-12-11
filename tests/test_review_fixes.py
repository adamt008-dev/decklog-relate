"""Review fixes: edited wording, stale paths, double corrections, shared media, bad input, uploads."""
import io

from PIL import Image
from test_api import PNG, _img, app, login, new_visit, note  # noqa: F401

from decklog import pdf as pdf_mod

LOC = "loc-harbor-light"


def share(c, vid, cid, text, **kw):
    r = c.post(f"/api/visits/{vid}/wrapup", json={"items": [{"capture_id": cid, "share": True, "text": text, **kw}]})
    assert r.status_code == 200, r.text
    return r.json()["created"]


def decide(c, sid, decision="approved", **kw):
    rev = next(f for f in c.get("/api/review/queue").json()["findings"] if f["sid"] == sid)["rev"]
    return c.post(f"/api/review/findings/f-{sid}", json={"decision": decision, "rev": rev, **kw})


def test_edited_wording_is_what_every_reader_sees(app):
    rosa, malik, ines = login(app, "tech-rosa"), login(app, "tech-malik"), login(app, "rev-ines")
    new_visit(rosa)
    note(rosa, "c-note-00001", text="raw")
    sid = share(rosa, "v-test-0001", "c-note-00001", "Quibblefrotz gyro drift again.", equipment_id="HL-GYR-1")[0]
    assert decide(ines, sid, text="Gyro repeater drift noted; sanguine recheck due.").status_code == 200
    src = malik.get(f"/api/sources/{sid}")
    assert "sanguine" in src.json()["text"] and "submitted_text" not in src.json()
    assert "Quibblefrotz" not in src.text
    assert "Quibblefrotz" not in malik.get(f"/api/locations/{LOC}").text
    assert "Quibblefrotz" not in malik.get("/api/search?q=gyro").text
    assert malik.get("/api/search?q=quibblefrotz").json()["results"] == []
    assert any(r["sid"] == sid for r in malik.get("/api/search?q=sanguine").json()["results"])
    brief = malik.get(f"/api/brief/{LOC}")
    assert "sanguine" in brief.text and "Quibblefrotz" not in brief.text
    for who in (rosa, ines):  # author and reviewer may see what was submitted
        assert "Quibblefrotz" in who.get(f"/api/sources/{sid}").json()["submitted_text"]


def test_path_refuses_superseded_finding(app):
    rosa = login(app, "tech-rosa")
    assert rosa.get(f"/api/path?loc={LOC}&sid=CS-02").status_code == 404
    r = rosa.get(f"/api/path?loc={LOC}&sid=CS-07")
    assert r.status_code == 200 and r.json()["paths"]


def _two_corrections(app):
    rosa, malik = login(app, "tech-rosa"), login(app, "tech-malik")
    sids = []
    for c, vid in ((rosa, "v-test-0001"), (malik, "v-test-0002")):
        new_visit(c, vid)
        note(c, f"c-{vid}-note", vid=vid, text="raw")
        sids += share(c, vid, f"c-{vid}-note", f"Correction from {vid}.", supersedes="HL-04", equipment_id="HL-CON-1")
    return sids


def test_second_correction_of_same_finding_is_409(app):
    ines = login(app, "rev-ines")
    first, second = _two_corrections(app)
    assert decide(ines, first).status_code == 200
    r = decide(ines, second)
    assert r.status_code == 409 and r.json()["error"] == "target_superseded"
    assert login(app, "tech-rosa").get(f"/api/sources/{second}").status_code == 404  # still pending
    assert decide(ines, second, "rejected", note="duplicate").status_code == 200


def test_cannot_delete_shared_media_of_approved_source(app):
    rosa, malik, ines = login(app, "tech-rosa"), login(app, "tech-malik"), login(app, "rev-ines")
    new_visit(rosa)
    note(rosa, "c-photo-0001", kind="photo", text="", files={"file": ("p.png", PNG, "image/png")})
    note(rosa, "c-photo-0002", kind="photo", text="", files={"file": ("p.png", PNG, "image/png")})
    sid = share(rosa, "v-test-0001", "c-photo-0001", "Label plate photo.", share_media=True)[0]
    assert rosa.delete("/api/captures/c-photo-0002/media").status_code == 200  # private photo: still fine
    assert decide(ines, sid).status_code == 200
    r = rosa.delete("/api/captures/c-photo-0001/media")
    assert r.status_code == 409 and r.json()["error"] == "already_decided"
    assert malik.get(f"/api/sources/{sid}/media").status_code == 200


def test_wrapup_after_report_approved_proposes_a_new_report_version(app):
    rosa, ines = login(app, "tech-rosa"), login(app, "rev-ines")
    new_visit(rosa)
    note(rosa, "c-note-00001", text="raw")
    sid = share(rosa, "v-test-0001", "c-note-00001", "Gyro repeater checked.", equipment_id="HL-GYR-1")[0]
    assert decide(ines, sid).status_code == 200
    assert ines.post("/api/review/reports/report-v-test-0001", json={"decision": "approved"}).status_code == 200
    r = rosa.post("/api/captures", data={"id": "c-note-00002", "visit_id": "v-test-0001", "text": "later",
                                         "created_at": "2026-12-09T10:00:00Z"})
    assert r.status_code == 200, r.text  # offline capture on an ended visit
    again = rosa.post("/api/visits/v-test-0001/wrapup", json={"items": [  # retry: nothing new
        {"capture_id": "c-note-00001", "share": True, "text": "Gyro repeater checked."}]})
    assert again.status_code == 200 and again.json()["created"] == []
    assert [r["id"] for r in ines.get("/api/review/queue").json()["reports"]] == []
    late = share(rosa, "v-test-0001", "c-note-00002", "Added after approval.")
    assert len(late) == 1
    queue = ines.get("/api/review/queue").json()["reports"]
    assert [(r["id"], r["version"]) for r in queue] == [("report-v-test-0001-v2", 2)] and late[0] in queue[0]["body"]

    def official():
        rows = [v for v in login(app, "tech-malik").get(f"/api/locations/{LOC}").json()["timeline"]
                if v["id"] == "v-test-0001"]
        assert len(rows) == 1  # exactly one report (and one row) per visit
        return rows[0]
    assert official()["report_id"] == "report-v-test-0001" and late[0] not in official()["report"]
    assert decide(ines, late[0]).status_code == 200
    assert ines.post("/api/review/reports/report-v-test-0001-v2", json={"decision": "approved"}).status_code == 200
    assert official()["report_id"] == "report-v-test-0001-v2" and late[0] in official()["report"]
    srcs = rosa.get("/api/visits/v-test-0001").json()["sources"]
    assert [s["sid"] for s in srcs] == [sid, late[0]]


def test_bad_input_is_400_not_500(app):
    rosa, ines = login(app, "tech-rosa"), login(app, "rev-ines")
    h = {"Content-Type": "application/json"}
    for path in ("/api/visits", "/api/visits/v-x/wrapup", "/api/sources/HL-01/edit", "/api/review/findings/f-HL-09",
                 "/api/review/reports/r-x", "/api/session"):
        for body in (b"{not json", b"[1, 2]", b'"x"'):
            r = rosa.post(path, content=body, headers=h)
            assert r.status_code == 400 and r.json() == {"error": "bad_request"}, (path, body, r.text)
    assert rosa.patch("/api/captures/c-x", content=b"[]", headers=h).status_code == 400
    bad = [{"id": "v-bad-0001", "location_id": LOC, "purpose": 5},
           {"id": "v-bad-0001", "location_id": LOC, "started_at": "yesterday-ish"},
           {"id": "v-bad-0001", "location_id": LOC, "started_at": 12}]
    for b in bad:
        r = rosa.post("/api/visits", json=b)
        assert r.status_code == 400 and r.json()["error"] == "bad_request", b
    new_visit(rosa)
    for items in ({"a": 1}, ["x"], [{"capture_id": 5, "share": True, "text": "t"}],
                  [{"capture_id": "c-x", "share": True, "text": 7}]):
        r = rosa.post("/api/visits/v-test-0001/wrapup", json={"items": items})
        assert r.status_code == 400 and r.json()["error"] == "bad_request", items
    assert rosa.post("/api/visits/v-test-0001/end", json={"ended_at": "nope"}).status_code == 400
    note(rosa, "c-note-00003", text="raw")
    sid = share(rosa, "v-test-0001", "c-note-00003", "Pending wording.")[0]
    assert rosa.post(f"/api/sources/{sid}/edit", json={"text": ["a"]}).status_code == 400
    assert ines.post("/api/review/findings/f-HL-09", json={"decision": "approved", "rev": 1, "text": 3}).status_code == 400
    r = rosa.post("/api/captures", data={"id": "c-time-00002", "visit_id": "v-test-0001", "text": "x",
                                         "created_at": "garbage"})
    assert r.status_code == 400 and r.json()["error"] == "bad_request"


def test_timestamps_offline_past_ok_future_clamped_and_transcript_by_capped(app):
    rosa = login(app, "tech-rosa")
    r = rosa.post("/api/visits", json={"id": "v-time-0001", "location_id": LOC, "started_at": "2026-01-02T03:04:05.123Z"})
    assert r.status_code == 200
    assert rosa.get("/api/visits/v-time-0001").json()["started_at"].startswith("2026-01-02")
    rosa.post("/api/visits", json={"id": "v-time-0002", "location_id": LOC, "started_at": "2099-01-01T00:00:00Z"})
    assert not rosa.get("/api/visits/v-time-0002").json()["started_at"].startswith("2099")
    assert rosa.post("/api/captures", data={"id": "c-time-00001", "visit_id": "v-time-0001", "text": "x",
                                            "transcript_by": "z" * 100}).status_code == 200
    # the stored transcript_by is capped like edits are
    cap = rosa.get("/api/visits/v-time-0001").json()["captures"][0]
    assert cap["transcript_by"] == "z" * 40


def test_oversize_request_is_rejected_before_parsing(app):
    rosa = login(app, "tech-rosa")
    r = rosa.post("/api/captures", content=b"x", headers={"Content-Length": str(14 * 1024 * 1024)})
    assert r.status_code == 413 and r.json() == {"error": "media_too_large"}
    new_visit(rosa)
    big = b"\0" * (14 * 1024 * 1024)
    r = note(rosa, "c-photo-0001", kind="photo", text="", files={"file": ("p.png", big, "image/png")})
    assert r.status_code == 413 and r.json() == {"error": "media_too_large"}


def test_photo_bytes_must_be_a_real_image_of_the_declared_type(app, tmp_path):
    rosa = login(app, "tech-rosa")
    new_visit(rosa)
    media = tmp_path / "data" / "media"
    for blob, ctype in ((b"definitely not an image", "image/png"), (_img("JPEG"), "image/png"),
                        (_img("PNG"), "image/jpeg")):
        r = note(rosa, "c-photo-0001", kind="photo", text="", files={"file": ("p.png", blob, ctype)})
        assert r.status_code == 400 and r.json()["error"] == "bad_media_type"
        assert [p for p in media.rglob("*") if p.is_file()] == []
    ok = note(rosa, "c-photo-0001", kind="photo", text="", files={"file": ("p.jpg", _img("JPEG"), "image/jpeg")})
    assert ok.status_code == 200
    r = rosa.get("/api/captures/c-photo-0001/media")
    assert r.status_code == 200 and r.headers["x-content-type-options"] == "nosniff"
    assert login(app, "tech-malik").get("/api/sources/HL-08/media").headers["x-content-type-options"] == "nosniff"
    assert Image.open(io.BytesIO(r.content)).format == "JPEG"


def test_brief_pdf_retries_without_photo_when_rendering_fails(app, monkeypatch):
    real, calls = pdf_mod.render, []

    def flaky(b, photo_path=None, **kw):
        calls.append(photo_path)
        if photo_path:
            raise ValueError("bad image")
        return real(b, photo_path=None, **kw)
    monkeypatch.setattr(pdf_mod, "render", flaky)
    r = login(app, "tech-malik").get(f"/api/brief/{LOC}.pdf")
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    assert calls[0] and calls[-1] is None
