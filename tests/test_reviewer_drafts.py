"""The review queue keeps unrelated edits across a decision's refresh."""

from test_e2e_browser import launch, pw, server  # noqa: F401
from test_e2e_more import api_post, reviewer_ctx, shared_visit_via_api


def test_review_refresh_keeps_other_drafts_and_focus(server):
    base, _ = server
    with pw.sync_playwright() as playwright:
        browser = launch(playwright)
        try:
            visit_id, sid, technician = shared_visit_via_api(browser, base, "The display date was checked.")
            deciding_visit = "v-review-drafts"
            deciding_capture = "c-review-drafts"
            api_post(technician, base, "tech-rosa", "/api/visits",
                     {"id": deciding_visit, "location_id": "loc-harbor-light"})
            capture = technician.request.post(
                base + "/api/captures", headers={"X-DeckLog-User": "tech-rosa"},
                multipart={"id": deciding_capture, "visit_id": deciding_visit, "kind": "note",
                           "text": "The console started successfully."},
            )
            assert capture.ok, capture.text()
            deciding_sid = api_post(technician, base, "tech-rosa", f"/api/visits/{deciding_visit}/wrapup",
                                    {"items": [{"capture_id": deciding_capture, "share": True,
                                                "text": "The console started successfully."}]})["created"][0]
            reviewer = reviewer_ctx(browser, base)
            page = reviewer.new_page()
            page.goto(f"{base}/#/review")
            deciding = page.locator(f'[data-f="f-{deciding_sid}"]')
            other = page.locator(f'[data-f="f-{sid}"]')
            wording = other.locator("textarea")
            note = other.locator("input")
            report = page.locator(f'[data-r="report-{visit_id}"] textarea')
            related_report = page.locator(f'[data-r="report-{deciding_visit}"] textarea')

            report.fill(f"Keep this report draft [{sid}].")
            related_report.fill("This draft used the original wording.")
            deciding.locator("textarea").fill("Verify chart sync after the console starts.")
            deciding.get_by_role("button", name="Approve").click()
            page.get_by_text("Field page now version 2", exact=False).wait_for()
            wording.fill("Keep this finding draft.")
            note.fill("Keep this review note.")
            note.evaluate("(input) => input.setSelectionRange(5, 9)")

            deciding.wait_for(state="detached")

            pw.expect(wording).to_have_value("Keep this finding draft.")
            pw.expect(note).to_have_value("Keep this review note.")
            pw.expect(note).to_be_focused()
            assert note.evaluate("(input) => [input.selectionStart, input.selectionEnd]") == [5, 9]
            pw.expect(report).to_have_value(f"Keep this report draft [{sid}].")
            pw.expect(related_report).to_have_value(f"- Verify chart sync after the console starts. [{deciding_sid}]")
            pw.expect(page.locator(f'[data-r="report-{deciding_visit}"] [role="status"]')).to_contain_text(
                "Review the updated report"
            )
        finally:
            browser.close()


def test_review_refresh_reloads_a_changed_source_and_respects_navigation(server):
    base, _ = server
    with pw.sync_playwright() as playwright:
        browser = launch(playwright)
        try:
            _, sid, technician = shared_visit_via_api(browser, base, "Initial technician wording.")
            reviewer = reviewer_ctx(browser, base)
            page = reviewer.new_page()
            page.goto(f"{base}/#/review")

            item = page.locator(f'[data-f="f-{sid}"]')
            wording = item.locator("textarea")
            wording.fill("Reviewer draft based on the previous source.")
            api_post(technician, base, "tech-rosa", f"/api/sources/{sid}/edit",
                     {"text": "Updated technician wording."})
            item.get_by_role("button", name="Approve").click()
            pw.expect(item.get_by_role("status")).to_contain_text("The technician changed")
            pw.expect(wording).to_have_value("Updated technician wording.")
            pw.expect(item.get_by_role("button", name="Approve")).to_have_attribute("data-rev", "2")

            item.get_by_role("button", name="Approve").click()
            pw.expect(item.get_by_role("status")).to_contain_text("Field page now version")
            page.goto(f"{base}/#/")
            heading = page.get_by_role("heading", name="Locations")
            pw.expect(heading).to_be_visible()
            # Let the queue's delayed refresh run after we've already left it.
            page.wait_for_timeout(1800)
            pw.expect(heading).to_be_visible()
            pw.expect(page.get_by_role("heading", name="Review queue")).to_have_count(0)
        finally:
            browser.close()
