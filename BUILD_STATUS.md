# Build status

## Submission readiness

Prepared December 10, 2026. The source is the Switchboard field-trial build, application revision `094c5c0`. The persistent [synthetic Relate store](demo/decklog-demo.rl) travels with the code. The [submission film](demo/decklog-field-handoff.mp4) is a 74-second screen recording in 1080p with British English narration and synchronized on-screen captions. It follows a single seeded visit through approval and the resulting one-page PDF. The entrant can use the [completed Devpost copy and media list](docs/DEVPOST_DRAFT.md) to fill the form.

| Judging criterion | Points | Where a judge can see it |
|---|---:|---|
| Relate and connected context | 30 | In Harbor Light’s Mission Brief, follow **CS-07 → Why is this related?**. Relate follows both installed consoles to their shared Navcon M7 model. The CLI prints that traversal and the TeleView T4 example. [Setup and graph inspection](README.md#inspect-the-graph) |
| Functionality and completeness | 25 | The film follows offline capture, selective sharing, reconnection, named approval and a cited PDF. Recorded browser checks also cover failed saves, retries and privacy. [Film](demo/decklog-field-handoff.mp4) · [Recorded results](#switchboard-field-trial-candidate--december-9-2026) |
| Usefulness | 20 | A crew about to board Harbor Light can see when a console workaround became obsolete, who approved the correction and where to check it. The reader takes the source IDs into the field. [Harbor Light brief](demo/sample-brief-harbor-light.pdf) |
| Documentation and reproducibility | 15 | Windows setup, a seeded store, a guided UI route, a read-only graph inspection command and 20 scored cases are included. [Run instructions](README.md#run-the-app) · [Answer key](eval/RESULTS.md) |
| Creativity | 10 | The same graph distinguishes an applicable sister-ship finding from similar wording on a different model. A second example links two cell sites through their displays. Removing a model edge drops the related finding and preserves local history. [Graph model](docs/GRAPH.md) · [Edge-removal regression](tests/test_brief_slice.py) |

These are the judging weights. The organizers award the scores. [Judging criteria and entry requirements](https://relate.devpost.com/rules)

**Publication, December 11, 2026.** The public GitHub repository has the required `relate` topic. The repository hosts the narrated film. Emma, the stock British English voice from Kokoro-82M v1.0, explains each step. The earlier caption-only cut remains on YouTube as an unlisted, embeddable video. Adam retains final Devpost submission. [Repository](https://github.com/adamt008-dev/decklog-relate) · [Narrated MP4](https://raw.githubusercontent.com/adamt008-dev/decklog-relate/main/demo/decklog-field-handoff.mp4) · [Earlier YouTube cut](https://www.youtube.com/watch?v=fa5RrHKLXfM)

## Switchboard field-trial candidate · December 9, 2026

Branch `codex/switchboard-field-trial`. Application commit `094c5c0` combines the review fixes at `9e3773f` with Switchboard at `bc6d23c` and adds three verified fixes.

| Check | Result |
|---|---|
| Full suite on the combined candidate | 96 passed, 0 skipped in 119.57s, including 15 real-browser cases. One Starlette test-client deprecation warning. |
| Standalone answer key | 20/20 across 6 lookups, 6 relationship cases and 8 traps. |
| Interrupted saves and recovery | A browser-aborted IndexedDB transaction rolled back both the photo and send operation. A legacy repair failure displayed “sync unconfirmed.” After retry, the original IDs and photo synced once under Rosa, ahead of the queued wrap-up. A second browser recognized the confirmed captures. |
| Reviewer and large text | Unrelated drafts and the text cursor survived a decision refresh. A changed source required a fresh review. Navigating away prevented the delayed queue redraw. Save feedback cleared the header and focused action at 375 px with 200% text. |
| Phone-width microphone fallback | With microphone access denied in Edge, the app explained the denial and synced a typed note once. The full suite separately exercised recording with a simulated microphone. |
| Privacy and export | Two edited wordings from a three-capture visit reached review. The unchecked image and private recording stayed private. Both resulting citations appeared in the approved PDF. All ten seeded locations produced a single Letter page. |
| Backup rehearsal | A closed synthetic working directory was backed up, restored elsewhere and reopened. The graph retained all three captures and both approved sources, original media bytes matched, and the reviewer still could not retrieve the private image. |

The full test command was `.venv\Scripts\python -m pytest -q -ra --tb=short`. The standalone scoring command was `.venv\Scripts\python eval\run_answer_key.py`. Both can be rerun from this worktree after `.\setup.ps1 -Dev`.

The December 10 field trial covers real camera and microphone hardware, gloves and glare, the handset keyboard, whether Rosa can predict the shared content, and whether a fresh reader can trace the printed citation.

## Earlier builds

Last updated 2026-12-09 (Eastern). Branch `codex/decklog-relate`.

**Last working commit:** see `git log -1`; the commit that added this file is the verified build. All checks below passed on it.

## Exact commands

```powershell
.\setup.ps1 -Dev                                   # venv + pinned deps (39 s from a clean clone)
.venv\Scripts\python -m pytest -q                  # 89 passed (includes real-browser E2E in Edge)
.venv\Scripts\python eval\run_answer_key.py        # 20/20, writes eval\RESULTS.md
.venv\Scripts\python -m decklog.cli inspect        # prints the graph proof queries
.\run.ps1                                          # http://127.0.0.1:8000
```

## Verified

| Check | Result |
|---|---|
| Handoff seed check (reopen; 5 ships / 5 sites; 11 locations, 31 visits, 75 captures, 65 sources, 65 findings) | pass, kept as `test_seed_is_idempotent_and_reopens` |
| Harbor Light brief: CS-07 via Navcon M7, CS-02 excluded, one-page PDF, edge removal keeps local history | pass |
| Alder Ridge brief: PC-03 via TeleView T4, CB-02 (T2) excluded, edge removal | pass |
| API: sessions, stale tab, idempotent visit/capture retries, parent-first, private captures, blank share, exactly-once approval, two reviewers, stale revision, withdrawal, rejection, audio deletion, cross-workspace isolation, media and PDF permissions | 10 tests pass |
| Browser E2E (Edge, 390 px): offline reload, offline visit + note + photo, reconnect, full duplicate replay, account switch with queued item, wrap-up, approve with edit, reject, report approval, coworker view, sign-out hides cached brief | pass |
| 20-case answer key | 20/20 |
| Clean clone: `setup.ps1 -Dev` on Python 3.14.0, full test suite, answer key, `run.ps1`, documented demo path driven through the UI | pass |
| Main checkout on Python 3.12.15 | pass |

## Not verified / pending

* Physical Android handset: camera capture, microphone permission, airplane-mode reload (steps in README).
* Real microphone recording (MediaRecorder) was not exercised; the voice upload and deletion paths are tested at the API level with a synthetic blob.
* Optional transcription: not implemented; typed transcript is the documented fallback.

## Next unfinished item

Physical phone check by Adam, then recording and submission (see docs/DEVPOST_DRAFT.md checklist).

## Review fixes (branch `claude/relate-review-fixes`, 2026-12-09)

Applied after a six-reviewer comparison against the original DeckLog. `pytest -q` gives 28 passed (the original 18 plus 10 regressions in `tests/test_review_fixes.py`); answer key 20/20.

* Server: reviewer-edited wording replaces the published source text (original kept as `submitted_text` for author and reviewers); `/api/path` refuses superseded findings; a second correction of the same finding gets 409 `target_superseded`; shared media on an approved source cannot be deleted; no new shares after the visit report is approved; malformed bodies and timestamps get 400; uploads are size-capped before parsing and photos are verified as real images; PDF falls back to no photo.
* Client: background sync no longer re-renders over unsaved input; blocked queue items can be retried or discarded; queued sends carry the owning user; offline sign-out is refused with a message; offline "Delete recording" is queued; cached views survive 5xx and captive portals; 44 px tap targets; push-to-talk release race.
* Packaging: dev dependencies pinned, Python version check in `setup.ps1`, README shows the Relate query and path screenshot.

## Open issues closed (same branch, 2026-12-09 evening)

`pytest -q` gives 89 passed, 0 skipped; answer key 20/20.

* Sign-in: scrypt passwords, lockout per client address and user, a per-address cap, an account-wide progressive delay, IPv6 /64 bucketing, optional `DECKLOG_TRUSTED_PROXIES`, hashed 14-day sessions, `python -m decklog.cli set-password <user_id>`. `run.ps1` starts demo mode, which lists the synthetic personas and shows the shared demo password from `demo/demo-credentials.json`; `run.ps1 -NoDemoLogin` is the normal mode (no user listing, operator-set passwords only, refuses to start if the demo password is still in `data/credentials.json`).
* Workflow: issue list limited to the location kind; visits with nothing published are hidden from other people and the owner can discard them; a withdrawn or rejected share can be shared again; a share after report approval proposes report v2 (v1 stays official until v2 is approved; an emptied v2 is removed).
* Client: wrap-up and visit screens work from any device; share-again and discard-visit actions; wrap-up cards with a share switch and a "Sharing N of M" bar; two-column reviewer layout at 900 px and wider; photo button, inline visit purpose, toast position, contrast.
* Browser tests now cover outbox discard, queued recording delete, push-to-talk (fake microphone), wrap-up on a second device, share again, discard visit, and layout at 390 px and 1280 px.

Still needs a physical phone: real camera and file picker, real microphone and hold gesture, on-screen keyboard over the wrap-up bar, safe-area insets, airplane-mode reload.

Not done: sign-in has no password-reset or account-creation screen (operator command only), and rate limits are in memory, so they reset on restart. Known residual: limiter state for made-up user ids is evictable while real accounts' state is protected, so an attacker with hundreds of addresses could flush it and, in theory, tell real ids from made-up ones by lock lifetime; the per-address cap (20 failures per 5 minutes) is what makes this expensive.
