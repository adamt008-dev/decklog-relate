"""First slice: Harbor Light Mission Brief through the shared Navcon M7 model."""
from decklog import brief, pdf, queries
from decklog.demo import open_store, payload
from decklog.fixtures.base import DEMO
from decklog.seed import counts, ensure_seeded

HL = "loc-harbor-light"


def test_seed_is_idempotent_and_reopens(tmp_path):
    path = tmp_path / "demo.rl"
    s = open_store(path)
    try:
        before = counts(s)
        assert not ensure_seeded(s, payload())
        assert counts(s) == before
    finally:
        s.close()
    s = open_store(path, read_only=True)
    try:
        rows = s.q("MATCH (l:Location {ws:$ws}) RETURN l.kind AS kind, count(l) AS n ORDER BY kind", ws=DEMO)
        assert sorted(r["n"] for r in rows) == [5, 5]
        n = counts(s)["nodes"]
        assert (n["Location"], n["Visit"], n["Capture"], n["Source"], n["Finding"]) == (11, 31, 75, 65, 65)
    finally:
        s.close()


def test_harbor_light_brief_cites_cs07_from_coral_spire(store):
    b = store.read(lambda tx: brief.build(tx, DEMO, HL))
    related = {l["sid"]: l for l in b["related"]}
    assert "CS-07" in related
    cs07 = related["CS-07"]
    assert cs07["location"] == "MV Coral Spire" and cs07["date"] == "2026-11-12"
    assert cs07["via"]["model"] == "Navcon M7" and cs07["via"]["here_equipment_id"] == "HL-CON-1"
    assert b["related"][0]["sid"] == "CS-07", "issue-linked sister-ship note ranks first"
    current = {l["sid"] for l in b["local"] + b["related"]}
    assert "CS-02" not in current, "superseded workaround must stay out of current advice"
    assert any(r["sid"] == "CS-02" and r["superseded_by"] == "CS-07" for r in b["retired"])
    assert "ST-03" not in current, "same keyword on a different console model is not related"
    assert "HL-09" not in current and "HL-06" not in current, "pending/rejected stay out"
    assert {"HL-01", "HL-04", "HL-07", "HL-08"} <= {l["sid"] for l in b["local"]}
    for line in b["local"] + b["related"] + b["summary"]:
        assert line["sid"] and line["date"] and line["location"]


def test_brief_pdf_is_one_page_and_cites_sources(store, tmp_path):
    from decklog.demo import FIXTURE_MEDIA
    b = store.read(lambda tx: brief.build(tx, DEMO, HL))
    data, info = pdf.render(b, photo_path=str(FIXTURE_MEDIA / "HL-08.png"), viewer="test")
    assert info["pages"] == 1 and data[:4] == b"%PDF"
    (tmp_path / "hl.pdf").write_bytes(data)
    from pypdf import PdfReader  # noqa: optional reader, see requirements-dev
    text = PdfReader(str(tmp_path / "hl.pdf")).pages[0].extract_text()
    assert "CS-07" in text and "2026-11-12" in text and "MV Coral Spire" in text
    assert "PURPLE-HERON" not in text
    assert "When chart sync stalls after console start, restart" not in text  # CS-02 wording


def test_removing_shared_model_edge_drops_related_finding_keeps_history(store):
    before = store.read(lambda tx: brief.build(tx, DEMO, HL))
    local_before = [l["sid"] for l in before["local"]]
    timeline_before = store.read(lambda tx: queries.timeline(tx, DEMO, HL))
    assert "CS-07" in {l["sid"] for l in before["related"]}

    removed = store.write(lambda tx: tx.q(
        "MATCH (:Equipment {id:'CS-CON-1'})-[r:OF_MODEL]->(:Model {id:'m-navcon-m7'}) DELETE r RETURN count(*) AS n"))
    assert removed[0]["n"] == 1

    after = store.read(lambda tx: brief.build(tx, DEMO, HL))
    assert "CS-07" not in {l["sid"] for l in after["related"]}
    assert "CS-04" not in {l["sid"] for l in after["related"]}
    assert [l["sid"] for l in after["local"]] == local_before
    assert store.read(lambda tx: queries.timeline(tx, DEMO, HL)) == timeline_before
    # Coral Spire's own history is untouched too.
    cs_local = store.read(lambda tx: queries.local_findings(tx, DEMO, "loc-coral-spire"))
    assert "CS-07" in {r["sid"] for r in cs_local}


def test_cell_site_equivalent_alder_ridge_via_teleview_t4(store):
    AR = "loc-alder-ridge"
    b = store.read(lambda tx: brief.build(tx, DEMO, AR))
    rel = {l["sid"]: l for l in b["related"]}
    assert rel["PC-03"]["location"] == "Pine Crossing" and rel["PC-03"]["via"]["model"] == "TeleView T4"
    assert b["related"][0]["sid"] == "PC-03"
    assert "CB-02" not in rel, "stale-timestamp words on a TeleView T2 must not be inherited"
    local_before = [l["sid"] for l in b["local"]]
    store.write(lambda tx: tx.q("MATCH (:Equipment {id:'PC-TEL-1'})-[r:OF_MODEL]->() DELETE r"))
    after = store.read(lambda tx: brief.build(tx, DEMO, AR))
    assert "PC-03" not in {l["sid"] for l in after["related"]}
    assert [l["sid"] for l in after["local"]] == local_before


def test_unresolved_conflict_and_missing_evidence(store):
    mh = store.read(lambda tx: brief.build(tx, DEMO, "loc-maple-hollow"))
    assert {(c["a_sid"], c["b_sid"]) for c in mh["conflicts"]} == {("MH-03", "MH-02")}
    cf = store.read(lambda tx: brief.build(tx, DEMO, "loc-cedar-flats"))
    assert [m["equipment_id"] for m in cf["missing"]] == ["CF-DOR-1"]
