"""Real-browser end-to-end run (Playwright + installed Edge/Chrome).

Drives the normal UI: offline reload, an offline visit with a typed note and a photo,
reconnect, a duplicate replay, an account switch with a queued item, wrap-up, a named
reviewer's approval and rejection, and a coworker's view. Skips if no browser exists.
"""
import socket
import threading
import time
from pathlib import Path

import pytest

pw = pytest.importorskip("playwright.sync_api")

from conftest import DEMO_PASSWORD  # noqa: E402
from decklog.demo import FIXTURE_MEDIA, fresh_copy  # noqa: E402
from decklog.server import create_app  # noqa: E402

PHOTO = str(FIXTURE_MEDIA / "HL-08.png")


@pytest.fixture
def server(seeded_template, tmp_path, data_dir):
    import uvicorn
    app = create_app(fresh_copy(seeded_template, tmp_path / "e2e.rl"), data_dir, demo_login=True)
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=srv.run, daemon=True); t.start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}", app
    srv.should_exit = True; t.join(5)


def launch(p, args=None):
    for channel in ("msedge", "chrome", None):
        try:
            kw = {"args": args} if args else {}
            return p.chromium.launch(channel=channel, **kw) if channel else p.chromium.launch(**kw)
        except Exception:
            continue
    pytest.skip("no Chromium-family browser available")


def q(app, cypher, **kw):
    return app.state.store.q(cypher, **kw)


def ops(page):
    return page.evaluate("async () => (await window.__decklog.box.all('ops')).sort((a,b)=>a.seq-b.seq).map(o => ({kind:o.kind, status:o.status, userId:o.userId, visitId:o.visitId, captureId:o.captureId}))")


def wait_ops_sent(page, n, timeout=8.0):
    end = time.time() + timeout
    while time.time() < end:
        if sum(o["status"] == "sent" for o in ops(page)) >= n:
            return
        page.wait_for_timeout(150)
    raise AssertionError(f"expected {n} sent ops, have {ops(page)}")


def login(page, uid, text="Ships (5)"):
    page.wait_for_selector(f'[data-uid="{uid}"]')
    page.click(f'[data-uid="{uid}"]')
    page.fill("#pw", DEMO_PASSWORD)
    page.click("#signin-submit")
    page.wait_for_selector(f"text={text}")


def test_field_to_reviewer_to_brief_through_the_ui(server, tmp_path):
    base, app = server
    errors = []
    with pw.sync_playwright() as p:
        browser = launch(p)
        ctx = browser.new_context(viewport={"width": 390, "height": 844})
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("dialog", lambda d: d.accept())

        # 1. Online once as Rosa: shell, location list and Harbor Light get cached.
        page.goto(base); login(page, "tech-rosa")
        page.evaluate("navigator.serviceWorker.ready")
        page.click("text=MV Harbor Light"); page.wait_for_selector("text=Related observations elsewhere")
        page.click("#save"); page.wait_for_selector(".toast")
        page.goto(base + "/#/"); page.wait_for_selector("text=Ships (5)")

        # 2. Go offline and reload: app shell, list and brief still open from this device.
        ctx.set_offline(True)
        page.reload(); page.wait_for_selector("text=Ships (5)")
        assert "Offline" in page.inner_text("#net")
        assert "Saved on this device" in page.inner_text("main")
        page.click("text=MV Harbor Light"); page.wait_for_selector("text=CS-07")
        assert "Saved copy from" in page.inner_text("main")

        # 3. Start a brand-new visit offline; add a typed note and a captioned photo.
        page.fill("#purpose", "Offline E2E visit"); page.click("#start"); page.wait_for_selector("text=Typed note")
        page.fill("#note", "sync fine 3 starts in a row, private shorthand")
        page.click("#addnote"); page.wait_for_selector("text=Captured (1)")
        page.set_input_files("#photo", PHOTO); page.fill("#caption", "Console label after update")
        page.click("#addphoto"); page.wait_for_selector("text=Captured (2)")
        assert page.locator(".status-q").count() >= 2
        page.reload(); page.wait_for_selector("text=Captured (2)")  # survives an offline reload
        vid = page.url.split("/visit/")[1]
        assert [o["kind"] for o in ops(page)] == ["visit", "capture", "capture"]
        assert all(o["status"] == "pending" for o in ops(page))
        assert q(app, "MATCH (v:Visit {id:$v}) RETURN v.id AS id", v=vid) == []

        # 4. Reconnect: parent visit first, then both captures, with the right owner.
        ctx.set_offline(False)
        page.evaluate("window.dispatchEvent(new Event('online'))")
        wait_ops_sent(page, 3)
        rows = q(app, "MATCH (c:Capture)-[:IN_VISIT]->(v:Visit {id:$v})-[:BY]->(u:User) MATCH (c)-[:BY]->(cu:User) "
                      "RETURN c.kind AS kind, u.id AS vby, cu.id AS cby, c.media <> '' AS media ORDER BY kind", v=vid)
        assert [(r["kind"], r["vby"], r["cby"], r["media"]) for r in rows] == [
            ("note", "tech-rosa", "tech-rosa", False), ("photo", "tech-rosa", "tech-rosa", True)]

        # 5. Replay every request (lost replies): still one visit and exactly two captures.
        page.evaluate("""async () => { for (const o of await window.__decklog.box.all('ops')) { o.status='pending'; await window.__decklog.box.put('ops', o); } }""")
        page.evaluate("window.__decklog.sync()"); wait_ops_sent(page, 3)
        assert q(app, "MATCH (v:Visit {id:$v}) RETURN count(v) AS n", v=vid)[0]["n"] == 1
        assert q(app, "MATCH (c:Capture)-[:IN_VISIT]->(:Visit {id:$v}) RETURN count(c) AS n", v=vid)[0]["n"] == 2

        # 5b. A background sync must not wipe what the user is typing.
        typed = "half-typed note that must survive a background sync"
        page.fill("#note", typed)
        page.evaluate("""async () => { for (const o of await window.__decklog.box.all('ops')) { o.status='pending'; await window.__decklog.box.put('ops', o); } }""")
        page.evaluate("window.__decklog.sync()"); wait_ops_sent(page, 3)
        page.wait_for_timeout(600)
        assert page.input_value("#note") == typed

        # 6. Account switch with a queued item: it must never be sent as Malik.
        page.goto(f"{base}/#/visit/{vid}"); page.wait_for_selector("text=Captured (2)")
        ctx.set_offline(True)
        page.fill("#note", "third capture, queued before the switch"); page.click("#addnote")
        page.wait_for_selector("text=Captured (3)")
        ctx.request.post(base + "/api/session", data={"user_id": "tech-malik", "password": DEMO_PASSWORD})  # another tab signs in as Malik
        ctx.set_offline(False)
        page.evaluate("window.dispatchEvent(new Event('online'))")
        page.wait_for_function("window.__decklog.me && window.__decklog.me.id === 'tech-malik'", timeout=8000)
        assert q(app, "MATCH (c:Capture)-[:IN_VISIT]->(:Visit {id:$v}) RETURN count(c) AS n", v=vid)[0]["n"] == 2
        assert q(app, "MATCH (c:Capture)-[:BY]->(:User {id:'tech-malik'}) MATCH (c)-[:IN_VISIT]->(:Visit {client:true}) RETURN count(c) AS n")[0]["n"] == 0
        pending = [o for o in ops(page) if o["status"] != "sent"]
        assert len(pending) == 1 and pending[0]["userId"] == "tech-rosa"
        # Malik cannot open Rosa's private visit screen or photo.
        page.goto(f"{base}/#/visit/{vid}"); page.wait_for_selector("h1")
        assert "third capture" not in page.inner_text("main") and "private shorthand" not in page.inner_text("main")
        cap = q(app, "MATCH (c:Capture {kind:'photo'})-[:IN_VISIT]->(:Visit {id:$v}) RETURN c.id AS id", v=vid)[0]["id"]
        assert ctx.request.get(f"{base}/api/captures/{cap}/media").status == 404

        # 7. Switch back to Rosa: her queued capture is delivered under her identity.
        page.goto(base + "/#/login"); login(page, "tech-rosa")
        wait_ops_sent(page, 4)
        assert q(app, "MATCH (c:Capture)-[:IN_VISIT]->(:Visit {id:$v}) MATCH (c)-[:BY]->(u:User) "
                      "RETURN collect(DISTINCT u.id) AS u, count(c) AS n", v=vid)[0] == {"u": ["tech-rosa"], "n": 3}

        # 8. Wrap-up: share an edited correction of HL-04 and the photo; keep the third note private.
        page.goto(f"{base}/#/wrapup/{vid}"); page.wait_for_selector("h1:has-text('Wrap up')")
        caps = page.locator("[data-cid]")
        assert caps.count() == 3
        first, second = caps.nth(0).get_attribute("data-cid"), caps.nth(1).get_attribute("data-cid")
        page.check(f'[data-cid="{first}"]')
        page.fill(f'[data-text="{first}"]', "")
        page.click("button[type=submit]")
        assert "needs shareable wording" in page.inner_text("#werr")  # blank rewrite refused
        page.fill(f'[data-text="{first}"]', "Chart sync recovered by itself on three starts after the 2.4 update; "
                                              "the restart workaround was not needed.")
        page.click(f'[data-details="{first}"] summary')  # equipment / issue / corrects sit in a collapsed "Details (optional)"
        page.select_option(f'[data-eq="{first}"]', "HL-CON-1")
        page.select_option(f'[data-issue="{first}"]', "iss-chart-sync")
        page.select_option(f'[data-sup="{first}"]', "HL-04")
        page.check(f'[data-cid="{second}"]'); page.check(f'[data-media="{second}"]')
        page.click(f'[data-details="{second}"] summary')
        page.select_option(f'[data-eq="{second}"]', "HL-CON-1")
        page.click("button[type=submit]"); page.wait_for_selector("text=Wrapped up")
        wait_ops_sent(page, 5)
        shared = q(app, "MATCH (s:Source)-[:FROM_VISIT]->(:Visit {id:$v}) RETURN s.id AS sid, s.status AS st, "
                        "s.text AS text ORDER BY s.id", v=vid)
        assert [r["st"] for r in shared] == ["pending", "pending"]
        corr, photo_sid = shared[0]["sid"], shared[1]["sid"]
        assert "private shorthand" not in str(shared) and "third capture" not in str(shared)

        # 9. Named reviewer approves the correction (with an edit) and rejects the photo note.
        rctx = browser.new_context(viewport={"width": 1280, "height": 900})
        rp = rctx.new_page(); rp.on("pageerror", lambda e: errors.append(str(e)))
        rp.goto(base); login(rp, "rev-ines")
        rp.goto(base + "/#/review"); rp.wait_for_selector(f"text=Source {corr}")
        card = rp.locator(f'[data-f="f-{corr}"]')
        assert "Would replace HL-04" in card.inner_text() and "CS-07" in card.inner_text()
        assert "private shorthand" not in rp.inner_text("main")
        card.locator("textarea").fill("After the 2.4 update, chart sync on Harbor Light recovered by itself on "
                                      "three consecutive starts; the restart workaround is not needed.")
        card.locator("[data-approve]").click(); rp.wait_for_selector("text=Field page now version 2")
        pcard = rp.locator(f'[data-f="f-{photo_sid}"]')
        pcard.locator("input[type=text]").fill("Duplicate of HL-08")
        pcard.locator("[data-reject]").click(); rp.wait_for_selector("text=Rejected.")
        # A second approval attempt of the same proposal changes nothing.
        rev = q(app, "MATCH (s:Source {id:$s}) RETURN s.rev AS r", s=corr)[0]["r"]
        again = rctx.request.post(f"{base}/api/review/findings/f-{corr}", data={"decision": "approved", "rev": rev},
                                  headers={"X-DeckLog-User": "rev-ines"})
        assert again.json()["already"] is True
        assert q(app, "MATCH (d:DocRevision {doc:'page'})-[:DOCUMENTS]->(:Location {id:'loc-harbor-light'}) "
                      "RETURN count(d) AS n")[0]["n"] == 2
        rp.goto(base + "/#/review"); rp.wait_for_selector("text=Draft visit reports")
        rp.locator("[data-rep]").first.click(); rp.wait_for_selector("text=Report approved")
        rp.screenshot(path=str(tmp_path / "review.png"), full_page=True)

        # 10. Coworker sees the changed brief; HL-04 moved to history; rejected photo note absent.
        mctx = browser.new_context(viewport={"width": 390, "height": 844})
        mp = mctx.new_page(); mp.goto(base); login(mp, "tech-malik")
        mp.click("text=MV Harbor Light"); mp.wait_for_selector(f"text={corr}")
        main = mp.inner_text("main")
        assert "three consecutive starts" in main and f"superseded by {corr}" in main
        assert "Duplicate" not in main and photo_sid not in main
        mp.click("text=Field page"); mp.wait_for_selector("text=Version 2 (current)")
        mp.click("text=Timeline"); mp.wait_for_selector("text=Offline E2E visit")
        assert "approved by Ines Calder" in mp.inner_text("main")
        assert mctx.request.get(f"{base}/api/sources/{photo_sid}").status == 404
        mp.screenshot(path=str(tmp_path / "coworker.png"), full_page=True)

        # 10a. The live path diagram shows the edges in their real directions.
        mp.goto(base + "/#/source/CS-07?from=loc-harbor-light"); mp.wait_for_selector(".related-card .path")
        paths = [t.replace("\n", "").replace(" ", "") for t in mp.locator(".related-card .path").all_inner_texts()]
        assert paths == [
            "loc-harbor-light-[:HAS_EQUIPMENT]->HL-CON-1-[:OF_MODEL]->m-navcon-m7"
            "<-[:OF_MODEL]-CS-CON-1<-[:HAS_EQUIPMENT]-loc-coral-spire",
            "f-CS-07-[:CONCERNS]->CS-CON-1",
            "f-CS-07-[:EVIDENCED_BY]->CS-07",
        ], paths

        # 10b. Signing out while offline must not pretend: the user stays signed in.
        page.goto(base + "/#/account"); page.wait_for_selector("#out")
        ctx.set_offline(True); page.click("#out")
        page.wait_for_selector("#banner:not([hidden])")
        assert "needs a connection" in page.inner_text("#banner")
        assert page.evaluate("window.__decklog.me !== null") and "#/account" in page.url
        ctx.set_offline(False)

        # 11. Signing out removes access to Rosa's cached brief on this device.
        page.goto(base + "/#/account"); page.click("#out"); page.wait_for_selector("text=Choose a demo persona")
        ctx.set_offline(True); page.goto(base + "/#/loc/loc-harbor-light"); page.reload()
        page.wait_for_selector("h1")
        assert "CS-07" not in page.inner_text("main")
        browser.close()
    assert not errors, errors
