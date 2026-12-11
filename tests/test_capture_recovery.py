"""Browser regressions for interrupted capture saves and legacy local-only records."""
import base64
from pathlib import Path

import pytest

pw = pytest.importorskip("playwright.sync_api")

from test_e2e_browser import PHOTO, launch, login, ops, q, server, wait_ops_sent  # noqa: E402,F401
from test_e2e_more import api_login, open_hash, sources_of, start_visit  # noqa: E402

ABORT_CAPTURE_QUEUE_WRITE = """() => {
    // Abort the real IndexedDB transaction precisely when it stages the capture's send.
    for (const method of ['put', 'add']) {
        const persist = IDBObjectStore.prototype[method];
        IDBObjectStore.prototype[method] = function (value, ...args) {
            const request = persist.call(this, value, ...args);
            if (this.name === 'ops' && value.kind === 'capture' && !window.captureWriteAborted) {
                window.captureWriteAborted = true;
                this.transaction.abort();
            }
            return request;
        };
    }
}"""


def local_capture_ids(page):
    return page.evaluate("async () => (await window.__decklog.box.all('captures')).map(c => c.id)")


def server_captures(app, vid):
    return q(app, "MATCH (c:Capture)-[:IN_VISIT]->(:Visit {id:$v}) MATCH (c)-[:BY]->(u:User) "
                  "RETURN c.id AS id, c.kind AS kind, u.id AS owner, c.media <> '' AS media ORDER BY c.id", v=vid)


def reconnect(ctx, page):
    ctx.set_offline(False)
    page.evaluate("window.dispatchEvent(new Event('online'))")


def test_aborted_capture_queue_write_rolls_back_photo_and_retry_sends_once(server):
    base, app = server
    with pw.sync_playwright() as p:
        browser = launch(p)
        ctx = browser.new_context(viewport={"width": 390, "height": 844})
        page = ctx.new_page()
        page.goto(base)
        login(page, "tech-rosa")
        page.evaluate("navigator.serviceWorker.ready")
        vid = start_visit(page, base, "Interrupted save")
        ctx.set_offline(True)
        page.evaluate(ABORT_CAPTURE_QUEUE_WRITE)

        page.set_input_files("#photo", PHOTO)
        page.fill("#caption", "Inspection photo after retry")
        page.click("#addphoto")
        page.wait_for_function("window.captureWriteAborted === true")
        pw.expect(page.locator(".toast")).to_contain_text("failed")
        pw.expect(page.locator("#caption")).to_have_value("Inspection photo after retry")
        assert local_capture_ids(page) == []
        assert not [op for op in ops(page) if op["kind"] == "capture"]
        assert server_captures(app, vid) == []

        page.reload()
        page.wait_for_selector("#addphoto")
        assert page.locator("[data-cs]").count() == 0
        page.set_input_files("#photo", PHOTO)
        page.fill("#caption", "Inspection photo after retry")
        page.click("#addphoto")
        pw.expect(page.locator("[data-cs]")).to_contain_text("queued")
        cid, = local_capture_ids(page)
        page.reload()
        pw.expect(page.locator(f'[data-cs="{cid}"]')).to_contain_text("queued")
        reconnect(ctx, page)
        wait_ops_sent(page, 2)
        pw.expect(page.locator(f'[data-cs="{cid}"]')).to_contain_text("synced")
        assert server_captures(app, vid) == [{"id": cid, "kind": "photo", "owner": "tech-rosa", "media": True}]
        media = ctx.request.get(f"{base}/api/captures/{cid}/media")
        assert media.ok and media.headers["content-type"].startswith("image/")
        browser.close()


def test_legacy_captures_recover_once_under_their_owner_and_keep_original_ids(server):
    base, app = server
    photo = base64.b64encode(Path(PHOTO).read_bytes()).decode("ascii")
    with pw.sync_playwright() as p:
        browser = launch(p)
        ctx = browser.new_context(viewport={"width": 390, "height": 844})
        page = ctx.new_page()
        page.goto(base)
        login(page, "tech-rosa")
        page.evaluate("navigator.serviceWorker.ready")
        vid = start_visit(page, base, "Recover older drafts")
        rosa = page.evaluate("window.__decklog.me")

        # Leave legacy captures without send operations and a queued wrap-up that needs them.
        page.evaluate("""async ({vid, photo}) => {
            const {box, me} = window.__decklog;
            const common = {owner: box.ownerKey(me), visitId: vid, created_at: new Date().toISOString(),
                            transcript_by: ""};
            await box.put("captures", {...common, id: "c-legacy-note01", kind: "note",
                                       text: "Recovered typed observation"});
            const bytes = Uint8Array.from(atob(photo), value => value.charCodeAt(0));
            await box.put("captures", {...common, id: "c-legacy-photo01", kind: "photo",
                                       caption: "Recovered inspection photo", blob: new Blob([bytes], {type: "image/png"})});
            await box.enqueue(me, {kind: "wrapup", visitId: vid, payload: {items: [
                {capture_id: "c-legacy-note01", share: true, text: "Recovered observation for review"},
                {capture_id: "c-legacy-photo01", share: true, text: "Recovered photo caption", share_media: true},
            ]}});
        }""", {"vid": vid, "photo": photo})

        open_hash(page, base, "#/login")
        login(page, "tech-malik")
        page.reload()
        page.wait_for_selector("text=Ships (5)")
        page.evaluate("window.__decklog.sync()")
        assert not [op for op in ops(page) if op["kind"] == "capture"]
        assert set(local_capture_ids(page)) == {"c-legacy-note01", "c-legacy-photo01"}
        assert server_captures(app, vid) == []

        # Return to Rosa with the previously signed-in visit open and the server unreachable.
        api_login(ctx, base, "tech-rosa")
        page.evaluate("me => localStorage.setItem('decklog.lastUser', JSON.stringify(me))", rosa)
        ctx.set_offline(True)
        open_hash(page, base, f"#/visit/{vid}")
        # Even when repair cannot be persisted, the retained local rows must never say synced.
        page.add_init_script(f"""(() => {{
            if (sessionStorage.getItem("abort-repair")) ({ABORT_CAPTURE_QUEUE_WRITE})();
        }})()""")
        page.evaluate("sessionStorage.setItem('abort-repair', 'yes')")
        page.reload()
        page.wait_for_function("window.captureWriteAborted === true")
        for cid in ("c-legacy-note01", "c-legacy-photo01"):
            pw.expect(page.locator(f'[data-cs="{cid}"]')).to_contain_text("sync unconfirmed")
        assert [op["kind"] for op in ops(page)] == ["visit", "wrapup"]

        page.evaluate("sessionStorage.removeItem('abort-repair')")
        page.reload()
        for cid in ("c-legacy-note01", "c-legacy-photo01"):
            pw.expect(page.locator(f'[data-cs="{cid}"]')).to_contain_text("queued")
        page.reload()
        pw.expect(page.locator("[data-cs]")).to_have_count(2)
        assert sorted(op["captureId"] for op in ops(page) if op["kind"] == "capture") == [
            "c-legacy-note01", "c-legacy-photo01"
        ]

        reconnect(ctx, page)
        wait_ops_sent(page, 4)
        page.reload()
        pw.expect(page.locator('[data-cs="c-legacy-photo01"]')).to_contain_text("synced")
        assert len([op for op in ops(page) if op["kind"] == "capture"]) == 2
        assert server_captures(app, vid) == [
            {"id": "c-legacy-note01", "kind": "note", "owner": "tech-rosa", "media": False},
            {"id": "c-legacy-photo01", "kind": "photo", "owner": "tech-rosa", "media": True},
        ]

        sources = sources_of(app, vid)
        assert sorted((row["cid"], row["st"]) for row in sources) == [
            ("c-legacy-note01", "pending"), ("c-legacy-photo01", "pending"),
        ]

        other = browser.new_context()
        fresh = other.new_page()
        fresh.goto(base)
        login(fresh, "tech-rosa")
        open_hash(fresh, base, f"#/visit/{vid}")
        pw.expect(fresh.locator('[data-cs="c-legacy-note01"]')).to_contain_text("synced")
        pw.expect(fresh.locator('[data-cs="c-legacy-photo01"]')).to_contain_text("synced")
        assert local_capture_ids(fresh) == [] and ops(fresh) == []
        browser.close()
