"""More real-browser coverage (Playwright + installed Edge/Chrome), reusing test_e2e_browser's server and launcher.

Outbox discard, queued recording delete, push-to-talk with a fake microphone, wrap-up from a second
browser profile, share again after a rejection, discarding a visit, and the desktop / phone layouts.
"""
import json
import time

import pytest

pw = pytest.importorskip("playwright.sync_api")

from conftest import DEMO_PASSWORD  # noqa: E402
from test_e2e_browser import PHOTO, launch, login, ops, q, server, wait_ops_sent  # noqa: E402,F401

LOC = "loc-harbor-light"
FAKE_MIC = ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"]


def new_ctx(browser, w=390, h=844, **kw):
    # No service worker: page.route() must see every request, and these tests never reload offline.
    return browser.new_context(viewport={"width": w, "height": h}, service_workers="block", **kw)


def watch(page, errors):
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("dialog", lambda d: d.accept())


def open_hash(page, base, h):
    """Open a screen; reload when already there (a same-hash goto does nothing and would show a stale screen)."""
    if page.url.endswith(h):
        page.reload()
    else:
        page.goto(f"{base}/{h}")


def start_visit(page, base, purpose, wait_sync=True):
    page.goto(f"{base}/#/loc/{LOC}"); page.wait_for_selector("#start")
    page.fill("#purpose", purpose); page.click("#start"); page.wait_for_selector("text=Typed note")
    if wait_sync and page.evaluate("navigator.onLine"):
        settle(page)
    return page.url.split("/visit/")[1]


def settle(page):
    """Wait for every queued op to be sent and the screen refresh that follows (a background refresh
    would otherwise replace the form between two automated steps, which no person can do)."""
    until(lambda: all(o["status"] == "sent" for o in ops(page)), what="outbox drained")
    page.wait_for_timeout(450)


def add_note(page, text, n, wait_sync=True):
    page.fill("#note", text); page.click("#addnote"); page.wait_for_selector(f"text=Captured ({n})")
    if wait_sync and page.evaluate("navigator.onLine"):
        settle(page)


def until(fn, timeout=8.0, what="condition"):
    end = time.time() + timeout
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(0.15)
    raise AssertionError(f"timed out waiting for {what}")


def sources_of(app, vid):
    return q(app, "MATCH (s:Source)-[:FROM_VISIT]->(:Visit {id:$v}) MATCH (s)-[:SHARED_FROM]->(c:Capture) "
                  "RETURN s.id AS sid, s.status AS st, s.text AS text, c.id AS cid ORDER BY s.id", v=vid)


def api_login(ctx, base, uid):
    r = ctx.request.post(base + "/api/session", data={"user_id": uid, "password": DEMO_PASSWORD})
    assert r.ok, r.text()


def api_post(ctx, base, uid, path, data):
    r = ctx.request.post(base + path, data=data, headers={"X-DeckLog-User": uid})
    assert r.ok, (path, r.status, r.text())
    return r.json()


def reviewer_ctx(browser, base):
    rctx = new_ctx(browser, 1280, 800)
    api_login(rctx, base, "rev-ines")
    return rctx


def decide(rctx, base, sid, decision, note="", text=None):
    queue = rctx.request.get(base + "/api/review/queue").json()
    f = next(x for x in queue["findings"] if x["sid"] == sid)
    return api_post(rctx, base, "rev-ines", f"/api/review/findings/{f['fid']}",
                    {"decision": decision, "rev": f["rev"], "text": text or f["text"], "note": note})


def shared_visit_via_api(browser, base, text="Chart sync recovered by itself after the 2.4 update."):
    """A technician visit with one shared note waiting for review (no UI), returning (visit id, source id)."""
    tctx = new_ctx(browser)
    api_login(tctx, base, "tech-rosa")
    vid, cid = "v-apishared01", "c-apishared01"
    api_post(tctx, base, "tech-rosa", "/api/visits", {"id": vid, "location_id": LOC, "purpose": "API visit"})
    r = tctx.request.post(base + "/api/captures", headers={"X-DeckLog-User": "tech-rosa"},
                          multipart={"id": cid, "visit_id": vid, "kind": "note", "text": "private words"})
    assert r.ok, r.text()
    res = api_post(tctx, base, "tech-rosa", f"/api/visits/{vid}/wrapup",
                   {"items": [{"capture_id": cid, "share": True, "text": text, "equipment_id": "HL-CON-1"}]})
    return vid, res["created"][0], tctx


def no_hscroll(page):
    return page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")


# ---------------------------------------------------------------- (a) discard ---

def test_discarding_a_blocked_visit_removes_it_and_what_waits_behind_it(server):
    base, app = server
    errors = []
    with pw.sync_playwright() as p:
        browser = launch(p)
        ctx = new_ctx(browser); page = ctx.new_page(); watch(page, errors)
        page.goto(base); login(page, "tech-rosa")
        # The server refuses this visit for good (400): its op is blocked, and everything behind it waits.
        page.route("**/api/visits", lambda r: r.fulfill(status=400, content_type="application/json", body='{"error":"bad_request"}')
                   if r.request.method == "POST" else r.continue_())
        vid = start_visit(page, base, "Doomed visit", wait_sync=False)
        add_note(page, "note queued behind the blocked visit", 1, wait_sync=False)
        page.goto(f"{base}/#/wrapup/{vid}"); page.wait_for_selector("h1:has-text('Wrap up')")
        page.check("[data-cid]"); page.click("button[type=submit]"); page.wait_for_selector("text=Wrapped up")
        until(lambda: [o["status"] for o in ops(page) if o["kind"] == "visit"] == ["blocked"], what="blocked visit op")
        assert sorted(o["kind"] for o in ops(page)) == ["capture", "visit", "wrapup"]
        page.wait_for_function("!document.getElementById('outbox-chip').hidden")
        assert "1 need attention" in page.inner_text("#outbox-chip")

        page.goto(f"{base}/#/outbox"); page.wait_for_selector("[data-discard]")
        assert "more item" in page.inner_text("main")  # says what is waiting behind it
        page.click("[data-discard]")
        page.wait_for_selector("text=Empty.")
        assert ops(page) == []
        assert page.evaluate("async () => [(await window.__decklog.box.all('visits')).length, (await window.__decklog.box.all('captures')).length]") == [0, 0]
        page.wait_for_function("document.getElementById('outbox-chip').hidden")
        assert q(app, "MATCH (v:Visit {id:$v}) RETURN v.id AS id", v=vid) == []
        browser.close()
    assert not errors, errors


# ---------------------------------------------------- (b) queued recording delete ---

def test_recording_deleted_offline_is_removed_from_the_server_after_sync(server):
    base, app = server
    errors = []
    with pw.sync_playwright() as p:
        browser = launch(p)
        ctx = new_ctx(browser); page = ctx.new_page(); watch(page, errors)
        page.goto(base); login(page, "tech-rosa")
        vid = start_visit(page, base, "Recording visit")
        wait_ops_sent(page, 1)
        cid = page.evaluate("""async (vid) => {
            const b = window.__decklog.box, me = window.__decklog.me;
            const c = {id: b.newId('c'), owner: b.ownerKey(me), visitId: vid, kind: 'voice', text: 'spoken words', caption: '',
                       created_at: new Date().toISOString(), transcript_by: 'typed', blob: new Blob([new Uint8Array(2048)], {type: 'audio/webm'})};
            await b.put('captures', c); await b.enqueue(me, {kind: 'capture', visitId: vid, captureId: c.id});
            await window.__decklog.sync(); return c.id; }""", vid)
        wait_ops_sent(page, 2)
        assert q(app, "MATCH (c:Capture {id:$c}) RETURN c.media <> '' AS m", c=cid)[0]["m"] is True
        page.goto(f"{base}/#/visit/{vid}"); page.wait_for_selector("[data-delaudio]")

        ctx.set_offline(True)
        page.click("[data-delaudio]"); page.wait_for_selector("text=Recording deleted.")
        assert [o["status"] for o in ops(page) if o["kind"] == "media-delete"] == ["pending"]
        assert q(app, "MATCH (c:Capture {id:$c}) RETURN c.media <> '' AS m", c=cid)[0]["m"] is True  # not yet: still offline
        ctx.set_offline(False)
        page.evaluate("window.dispatchEvent(new Event('online'))")
        until(lambda: [o["status"] for o in ops(page) if o["kind"] == "media-delete"] == ["sent"], what="media-delete sent")
        assert q(app, "MATCH (c:Capture {id:$c}) RETURN c.media <> '' AS m", c=cid)[0]["m"] is False
        assert ctx.request.get(f"{base}/api/captures/{cid}/media").status == 404
        browser.close()
    assert not errors, errors


# ------------------------------------------------------------- (c) push-to-talk ---

TRACKING = """(() => {
  window.__streams = []; window.__recs = [];
  const md = navigator.mediaDevices;
  if (md && md.getUserMedia) { const orig = md.getUserMedia.bind(md);
    md.getUserMedia = async (c) => { const s = await orig(c); window.__streams.push(s); return s; }; }
  const MR = window.MediaRecorder;
  if (MR) window.MediaRecorder = class extends MR { constructor(...a) { super(...a); window.__recs.push(this); } };
})();"""
LIVE = "window.__streams.some(s => s.getTracks().some(t => t.readyState === 'live'))"
RECORDING = "window.__recs.some(r => r.state === 'recording')"


def test_push_to_talk_records_only_while_held_and_never_leaves_the_microphone_open(server):
    base, app = server
    errors = []
    with pw.sync_playwright() as p:
        browser = launch(p, FAKE_MIC)
        ctx = new_ctx(browser); ctx.grant_permissions(["microphone"], origin=base)
        ctx.add_init_script(TRACKING)
        page = ctx.new_page(); watch(page, errors)
        page.goto(base); login(page, "tech-rosa")
        probe = page.evaluate("navigator.mediaDevices.getUserMedia({audio: true}).then(s => { s.getTracks().forEach(t => t.stop()); return true; }).catch(e => String(e))")
        if probe is not True:
            browser.close()
            pytest.skip(f"this browser cannot provide a fake microphone: {probe}")
        page.evaluate("window.__streams.length = 0")
        vid = start_visit(page, base, "Talk visit")
        wait_ops_sent(page, 1); page.wait_for_timeout(500)   # let the visit sync (and its screen refresh) finish first

        def press():
            page.locator("#ptt").scroll_into_view_if_needed()
            b = page.locator("#ptt").bounding_box()
            page.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2); page.mouse.down()

        # A real hold: recording while pressed, then a clip is offered for saving.
        press(); page.wait_for_function(RECORDING, timeout=5000); page.wait_for_timeout(700)
        assert page.get_attribute("#ptt", "aria-pressed") == "true" and page.evaluate(LIVE)
        page.mouse.up()
        page.wait_for_function("!document.getElementById('addvoice').disabled", timeout=5000)
        assert page.is_visible("#preview")
        assert not page.evaluate(LIVE) and not page.evaluate(RECORDING)
        page.fill("#vtext", "held and released"); page.click("#addvoice"); page.wait_for_selector("text=Captured (1)")

        # A very quick tap leaves nothing running and no live microphone track.
        page.reload(); page.wait_for_selector("#ptt")
        press(); page.mouse.up(); page.wait_for_timeout(1200)
        assert not page.evaluate(RECORDING) and not page.evaluate(LIVE)
        assert page.get_attribute("#ptt", "aria-pressed") == "false"

        # Leaving the screen while still holding stops the track.
        press(); page.wait_for_function(LIVE, timeout=5000)
        page.evaluate("location.hash = '#/'")
        page.wait_for_function(f"!({LIVE})", timeout=5000)
        assert not page.evaluate(RECORDING)
        page.mouse.up()
        browser.close()
    assert not errors, errors


# ------------------------------------------------------- (d) wrap-up elsewhere ---

def test_wrap_up_from_a_second_browser_profile_reaches_the_reviewer(server):
    base, app = server
    errors = []
    with pw.sync_playwright() as p:
        browser = launch(p)
        c1 = new_ctx(browser); p1 = c1.new_page(); watch(p1, errors)
        p1.goto(base); login(p1, "tech-rosa")
        vid = start_visit(p1, base, "Visit captured on the first device")
        add_note(p1, "private shorthand A", 1)
        p1.set_input_files("#photo", PHOTO); p1.fill("#caption", "Console label"); p1.click("#addphoto"); p1.wait_for_selector("text=Captured (2)")
        wait_ops_sent(p1, 3)

        c2 = new_ctx(browser); p2 = c2.new_page(); watch(p2, errors)   # fresh storage, same account
        p2.goto(base); login(p2, "tech-rosa")
        assert len(p2.evaluate("window.__decklog.box.all('visits')")) == 0
        p2.goto(f"{base}/#/visit/{vid}"); p2.wait_for_selector("text=Captured (2)")
        assert "synced" in p2.inner_text("[data-vstat]")
        p2.goto(f"{base}/#/wrapup/{vid}"); p2.wait_for_selector("h1:has-text('Wrap up')")
        assert p2.locator("[data-cid]").count() == 2
        p2.wait_for_function("[...document.querySelectorAll('.wcap img.thumb')].some(i => i.naturalWidth > 0)", timeout=8000)  # photo came from the server
        note_cid = p2.locator("[data-cid]").nth(0).get_attribute("data-cid")
        assert "Sharing 0 of 2 · 2 stay private" in p2.inner_text("#wsum")
        p2.check(f'[data-cid="{note_cid}"]')
        assert "Sharing 1 of 2 · 1 stay private" in p2.inner_text("#wsum")
        p2.fill(f'[data-text="{note_cid}"]', "Chart sync recovered by itself on three starts.")
        p2.click("button[type=submit]"); p2.wait_for_selector("text=Wrapped up")
        wait_ops_sent(p2, 1)
        shared = until(lambda: sources_of(app, vid), what="shared source")
        assert [(r["st"], r["text"]) for r in shared] == [("pending", "Chart sync recovered by itself on three starts.")]
        assert "private shorthand" not in str(shared)
        p2.goto(f"{base}/#/visit/{vid}"); p2.wait_for_selector("text=Shared · waiting for review")
        assert "Captured (2)" in p2.inner_text("main")

        # The first device still holds its own copies: merged by id, no duplicates, and the share shows as done.
        p1.goto(f"{base}/#/wrapup/{vid}"); p1.wait_for_selector("h1:has-text('Wrap up')")
        assert p1.locator("[data-cid]").count() == 1 and p1.locator("[data-locked]").count() == 1

        # Offline with no local copy keeps the plain offline message.
        c2.set_offline(True)
        p2.evaluate("location.hash = '#/visit/v-nothere0001'")
        p2.wait_for_selector("text=was not saved on this device")
        c2.set_offline(False)

        rctx = reviewer_ctx(browser, base); rp = rctx.new_page(); watch(rp, errors)
        rp.goto(base); rp.wait_for_selector("text=Ships (5)")
        rp.goto(f"{base}/#/review"); rp.wait_for_selector(f'[data-f="f-{shared[0]["sid"]}"]')
        assert "private shorthand" not in rp.inner_text("main")
        browser.close()
    assert not errors, errors


# ------------------------------------------------------------ (e) share again ---

def test_share_again_after_rejection_and_a_new_report_version(server):
    base, app = server
    errors = []
    with pw.sync_playwright() as p:
        browser = launch(p)
        ctx = new_ctx(browser); page = ctx.new_page(); watch(page, errors)
        page.goto(base); login(page, "tech-rosa")
        vid = start_visit(page, base, "Share again visit")
        add_note(page, "first finding, private words", 1)
        add_note(page, "second finding, private words", 2)
        wait_ops_sent(page, 3)
        by_text = {r["text"]: r["id"] for r in q(app, "MATCH (c:Capture)-[:IN_VISIT]->(:Visit {id:$v}) RETURN c.id AS id, c.text AS text", v=vid)}
        a_cid, b_cid = by_text["first finding, private words"], by_text["second finding, private words"]

        page.goto(f"{base}/#/wrapup/{vid}"); page.wait_for_selector("h1:has-text('Wrap up')")
        page.check(f'[data-cid="{a_cid}"]'); page.fill(f'[data-text="{a_cid}"]', "Console label reads 2.4 after the update.")
        page.click("button[type=submit]"); page.wait_for_selector("text=Wrapped up"); wait_ops_sent(page, 4)
        rctx = reviewer_ctx(browser, base)
        a_sid = until(lambda: sources_of(app, vid), what="first share")[0]["sid"]
        decide(rctx, base, a_sid, "approved")
        rep = rctx.request.get(base + "/api/review/queue").json()["reports"][0]
        api_post(rctx, base, "rev-ines", f"/api/review/reports/{rep['id']}", {"decision": "approved", "body": rep["body"]})

        # Approved share: shown as already shared, not offered again; approved report v1 is shown.
        open_hash(page, base, f"#/visit/{vid}"); page.wait_for_selector("text=Shared · approved")
        assert page.locator("[data-again]").count() == 0 and "Approved visit report v1" in page.inner_text("main")
        page.click("#sharemore"); page.wait_for_selector("h1:has-text('Wrap up')")
        assert page.locator("[data-locked]").count() == 1 and page.locator("[data-cid]").count() == 1
        page.check(f'[data-cid="{b_cid}"]'); page.fill(f'[data-text="{b_cid}"]', "Second console reading was also 2.4.")
        page.click("button[type=submit]"); page.wait_for_selector("text=Wrapped up")
        until(lambda: len(sources_of(app, vid)) == 2, what="second share")
        page.reload(); page.wait_for_selector("text=Report v2 is waiting for review")
        assert "Approved visit report v1" in page.inner_text("main")

        # The reviewer rejects the second share: it shows as rejected with a Share again action.
        b_sid = next(r["sid"] for r in sources_of(app, vid) if r["cid"] == b_cid)
        decide(rctx, base, b_sid, "rejected", note="Too vague")
        open_hash(page, base, f"#/visit/{vid}"); page.wait_for_selector("[data-again]")
        assert page.locator("[data-again]").count() == 1 and "rejected" in page.inner_text("main")
        page.click("[data-again]"); page.wait_for_selector("h1:has-text('Wrap up')")
        assert page.is_checked(f'[data-cid="{b_cid}"]')   # preselected
        assert page.input_value(f'[data-text="{b_cid}"]') == "Second console reading was also 2.4."
        page.fill(f'[data-text="{b_cid}"]', "Second console reading was also 2.4; photo of the label attached to the visit.")
        page.click("button[type=submit]"); page.wait_for_selector("text=Wrapped up")
        again = until(lambda: [r for r in sources_of(app, vid) if r["cid"] == b_cid and r["st"] == "pending"], what="new pending share")
        assert len(again) == 1 and "photo of the label" in again[0]["text"]
        assert len([r for r in sources_of(app, vid) if r["cid"] == b_cid]) == 2   # the rejected one stays in history
        open_hash(page, base, f"#/visit/{vid}"); page.wait_for_selector("text=Shared · waiting for review")
        assert page.locator("[data-again]").count() == 0
        browser.close()
    assert not errors, errors


# ------------------------------------------------------------ (f) discard visit ---

def test_discard_visit_online_offline_and_when_something_was_shared(server):
    base, app = server
    errors, msgs = [], []
    with pw.sync_playwright() as p:
        browser = launch(p)
        ctx = new_ctx(browser); page = ctx.new_page(); watch(page, errors)
        page.on("dialog", lambda d: msgs.append(d.message))
        page.goto(base); login(page, "tech-rosa")

        # Synced visit: deleted from the server and this device.
        vid = start_visit(page, base, "Visit to discard")
        add_note(page, "a note", 1); wait_ops_sent(page, 2)
        assert q(app, "MATCH (v:Visit {id:$v}) RETURN count(v) AS n", v=vid)[0]["n"] == 1
        page.click("#discard-visit"); page.wait_for_selector("#start")
        assert "from the server and this device" in msgs[-1]
        assert q(app, "MATCH (v:Visit {id:$v}) RETURN count(v) AS n", v=vid)[0]["n"] == 0
        assert q(app, "MATCH (c:Capture)-[:IN_VISIT]->(:Visit {id:$v}) RETURN count(c) AS n", v=vid)[0]["n"] == 0
        assert ops(page) == [] and page.evaluate("async () => (await window.__decklog.box.all('visits')).length") == 0

        # A visit that never reached the server is removed locally, even offline.
        ctx.set_offline(True)
        vid2 = start_visit(page, base, "Never synced", wait_sync=False)
        add_note(page, "offline note", 1, wait_sync=False)
        page.click("#discard-visit"); page.wait_for_selector("#start")
        assert "never reached the server" in msgs[-1]
        assert ops(page) == [] and page.evaluate("async () => (await window.__decklog.box.all('captures')).length") == 0
        ctx.set_offline(False)

        # Something got shared meanwhile (from another device): the server refuses and the page says so.
        vid3 = start_visit(page, base, "Shared elsewhere")
        add_note(page, "note to share elsewhere", 1); wait_ops_sent(page, 2)
        cid = q(app, "MATCH (c:Capture)-[:IN_VISIT]->(:Visit {id:$v}) RETURN c.id AS id", v=vid3)[0]["id"]
        assert page.is_visible("#discard-visit")
        api_post(ctx, base, "tech-rosa", f"/api/visits/{vid3}/wrapup", {"items": [{"capture_id": cid, "share": True, "text": "Shared from elsewhere."}]})
        page.click("#discard-visit")
        page.wait_for_selector("text=cannot be discarded")
        assert q(app, "MATCH (v:Visit {id:$v}) RETURN count(v) AS n", v=vid3)[0]["n"] == 1
        page.wait_for_selector("text=Shared · waiting for review")
        assert not page.is_visible("#discard-visit")
        browser.close()
    assert not errors, errors


# ----------------------------------------------------------------- (g) layout ---

def test_review_cards_are_two_columns_on_desktop_and_nothing_scrolls_sideways_on_a_phone(server):
    base, app = server
    errors = []
    with pw.sync_playwright() as p:
        browser = launch(p)
        vid, sid, tctx = shared_visit_via_api(browser, base)

        rctx = new_ctx(browser, 1280, 800); rp = rctx.new_page(); watch(rp, errors)
        rp.goto(base); login(rp, "rev-ines")
        rp.goto(f"{base}/#/review"); rp.wait_for_selector(f'[data-f="f-{sid}"]')
        for sel in (f'[data-f="f-{sid}"]', "[data-r]"):
            card = rp.locator(sel).first
            ev, dec = card.locator(".rv-evidence").bounding_box(), card.locator(".rv-decide").bounding_box()
            assert ev["x"] + ev["width"] <= dec["x"] + 1, (sel, ev, dec)          # evidence left, decision right
            assert abs(ev["y"] - dec["y"]) < 40, (sel, ev, dec)                   # side by side, not stacked
        assert rp.evaluate("document.querySelector('main').getBoundingClientRect().width") > 900
        assert vid[:8] in rp.inner_text("main") and rp.locator(f'.idtag[title="{vid}"]').count() >= 1

        # Phone: no sideways scrolling on any main screen.
        ph = new_ctx(browser); pp = ph.new_page(); watch(pp, errors)
        pp.goto(base); login(pp, "tech-rosa")
        shots = {"home": "#/"}
        pp.goto(f"{base}/#/loc/{LOC}"); pp.wait_for_selector("#start"); pp.wait_for_selector("text=Related observations elsewhere")
        assert no_hscroll(pp), "location"
        tab = pp.locator(".tabs a").last.bounding_box()
        assert tab["x"] >= 0 and tab["x"] + tab["width"] <= 390, tab          # the last tab (Field page) is not clipped
        assert no_hscroll(pp) and "Field page" in pp.inner_text(".tabs")
        pp.goto(f"{base}/#/"); pp.wait_for_selector("text=Ships (5)"); assert no_hscroll(pp), "home"
        pp.goto(f"{base}/#/visit/{vid}"); pp.wait_for_selector("text=Captured (1)"); assert no_hscroll(pp), "visit"
        pp.goto(f"{base}/#/wrapup/{vid}"); pp.wait_for_selector("h1:has-text('Wrap up')"); assert no_hscroll(pp), "wrap-up"
        pq = new_ctx(browser); qp = pq.new_page(); watch(qp, errors)
        qp.goto(base); login(qp, "rev-ines"); qp.goto(f"{base}/#/review"); qp.wait_for_selector(f'[data-f="f-{sid}"]')
        assert no_hscroll(qp), "review"
        # On the phone the review card stays a single column.
        ev, dec = qp.locator(".rv-evidence").first.bounding_box(), qp.locator(".rv-decide").first.bounding_box()
        assert dec["y"] >= ev["y"] + ev["height"] - 1

        browser.close()
    assert not errors, errors


def test_wrapup_button_stays_tappable_with_a_keyboard_sized_viewport(server):
    base, app = server
    with pw.sync_playwright() as p:
        browser = launch(p)
        ctx = new_ctx(browser, 384, 693)
        api_login(ctx, base, "tech-rosa")
        vid = "v-keyboard-wrapup"
        api_post(ctx, base, "tech-rosa", "/api/visits",
                 {"id": vid, "location_id": LOC, "purpose": "Keyboard layout"})
        for number in range(4):
            response = ctx.request.post(
                base + "/api/captures", headers={"X-DeckLog-User": "tech-rosa"},
                multipart={"id": f"c-keyboard-{number}", "visit_id": vid, "kind": "note",
                           "text": f"Private observation {number}"},
            )
            assert response.ok, response.text()

        page = ctx.new_page()
        page.goto(f"{base}/#/wrapup/{vid}")
        first = page.locator('[data-card="c-keyboard-0"]')
        first.locator('input[name="share"]').check()
        wording = first.locator("textarea")
        edited = "The display worked after the update."
        wording.fill(edited)

        # A desktop browser can exercise the reduced layout height, while the physical
        # Android retest covers the native keyboard and visual viewport behavior.
        page.set_viewport_size({"width": 384, "height": 383})
        wording.evaluate("field => field.scrollIntoView({block: 'center'})")
        pw.expect(wording).to_be_focused()
        finish = page.get_by_role("button", name="Finish visit and send shared items for review")
        bounds = finish.bounding_box()
        assert bounds is not None
        assert 0 <= bounds["y"] and bounds["y"] + bounds["height"] <= 383, bounds

        # Use the visible coordinates to catch an overlay or an off-screen action.
        page.mouse.click(bounds["x"] + bounds["width"] / 2, bounds["y"] + bounds["height"] / 2)
        pw.expect(page.get_by_text("Wrapped up", exact=False).first).to_be_visible()
        shared = until(lambda: sources_of(app, vid), what="wrap-up reached review")
        assert [(item["cid"], item["text"]) for item in shared] == [("c-keyboard-0", edited)]
        browser.close()


@pytest.mark.parametrize("width,height,text_size", [(390, 844, 100), (375, 812, 200), (1280, 800, 100)])
def test_save_notice_avoids_header_and_focused_capture_action(server, width, height, text_size):
    base, _ = server
    with pw.sync_playwright() as p:
        browser = launch(p)
        ctx = new_ctx(browser, width, height)
        page = ctx.new_page()
        page.goto(base)
        login(page, "tech-rosa")
        vid = start_visit(page, base, "Notification layout")
        page.evaluate("size => document.documentElement.style.fontSize = size + '%'", text_size)
        ctx.set_offline(True)
        add_note(page, "Notification geometry check", 1, wait_sync=False)
        notice = page.locator("#notice[role=status] .toast")
        pw.expect(notice).to_have_text("Saved on this device")
        page.evaluate("window.scrollTo(0, 0)")
        page.wait_for_function("""() => {
            const toast = document.querySelector('.toast')?.getBoundingClientRect();
            return toast && toast.top >= document.getElementById('bar').getBoundingClientRect().bottom;
        }""")
        assert notice.bounding_box()["y"] + notice.bounding_box()["height"] <= height

        # Put the focused action close to the top, where a fixed overlay could cover it.
        action = page.locator("#addnote")
        action.focus()
        action.evaluate("el => window.scrollBy(0, el.getBoundingClientRect().top - 12)")
        action.press("Enter")
        pw.expect(notice).to_have_text("Type a note first")
        pw.expect(action).to_be_focused()
        t = notice.bounding_box()
        assert 0 <= t["y"] and t["y"] + t["height"] <= height
        for selector in ("#addnote", "#addphoto", "#addvoice", "#ptt", ".capture-keys"):
            b = page.locator(selector).bounding_box()
            apart = (t["y"] + t["height"] <= b["y"] or b["y"] + b["height"] <= t["y"]
                     or t["x"] + t["width"] <= b["x"] or b["x"] + b["width"] <= t["x"])
            assert apart, (selector, t, b, vid)
        browser.close()
