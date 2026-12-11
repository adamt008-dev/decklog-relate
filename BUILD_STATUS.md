# Build status

## Submission readiness

Updated December 11, 2026. The persistent [synthetic Relate store](demo/decklog-demo.rl) travels with the code. The [submission film](demo/decklog-field-handoff.mp4) is a 74-second screen recording in 1080p with narration generated from my own voice clone and synchronized on-screen captions. It follows a single seeded visit through approval and the resulting one-page PDF. I keep the [Devpost story and media list](docs/DEVPOST_DRAFT.md) with the project.

| Judging criterion | Points | Where a judge can see it |
|---|---:|---|
| Relate and connected context | 30 | In Harbor Light’s Mission Brief, follow **CS-07 → Why is this related?**. Relate follows both installed consoles to their shared Navcon M7 model. The CLI prints that traversal and the TeleView T4 example. [Setup and graph inspection](README.md#inspect-the-graph) |
| Functionality and completeness | 25 | The film follows offline capture, selective sharing, reconnection, named approval and a cited PDF. Recorded browser checks also cover failed saves, retries and privacy. [Film](demo/decklog-field-handoff.mp4) · [Recorded results](#switchboard-field-trial-candidate--december-9-2026) |
| Usefulness | 20 | A crew about to board Harbor Light can see when a console workaround became obsolete, who approved the correction and where to check it. The reader takes the source IDs into the field. [Harbor Light brief](demo/sample-brief-harbor-light.pdf) |
| Documentation and reproducibility | 15 | Windows setup, a seeded store, a guided UI route, a read-only graph inspection command and 20 scored cases are included. [Run instructions](README.md#run-the-app) · [Answer key](eval/RESULTS.md) |
| Creativity | 10 | The same graph distinguishes an applicable sister-ship finding from similar wording on a different model. A second example links two cell sites through their displays. Removing a model edge drops the related finding and preserves local history. [Graph model](docs/GRAPH.md) · [Edge-removal regression](tests/test_brief_slice.py) |

These are the judging weights. The organizers award the scores. [Judging criteria and entry requirements](https://relate.devpost.com/rules)

**Publication, December 11, 2026.** The public GitHub repository has the required `relate` topic. The repository hosts the narrated film. I narrated the demo using a HeyGen clone of my own voice. The demo is also on YouTube at https://www.youtube.com/watch?v=C_WI2KkoH-g. I make the final Devpost submission myself. [Repository](https://github.com/adamt008-dev/decklog-relate) · [Narrated MP4](https://raw.githubusercontent.com/adamt008-dev/decklog-relate/main/demo/decklog-field-handoff.mp4) · [YouTube demo](https://www.youtube.com/watch?v=C_WI2KkoH-g)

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

## Physical Android handset

On December 11, 2026, I tested the field workflow and media on release `ae0fecb`, then retested the wrap-up keyboard fix on the same Samsung SM-S938U running Android 17 and Chrome 158.0.8127.107. The phone used its own Chrome, a USB connection to a loopback server and a disposable copy of the seeded store.

| Check | Observed result |
|---|---|
| Offline and reconnect | With Android airplane mode on and the USB server route removed, a fresh API request failed. Harbor Light’s saved brief and CS-07 opened after reload. A typed note survived a second offline reload with the same queued IDs. After reconnecting and reloading twice, the server showed one visit and one note with the original capture ID. |
| Review and evidence | Ines approved the shared rewrite as HL-10. Malik’s brief showed it, retained HL-04 as superseded and displayed the live CS-07 path to the correct console. The private wording stayed out of the review and coworker screens. |
| Camera, microphone and privacy | Android’s native rear camera returned a JPEG. Chrome granted one-time microphone access and a two-second hold produced a playable voice memo. Both saved with media on the server. The author could fetch both files, while another technician received 404 for each. |
| Portrait keyboard | In the original layout, the keyboard obscured the Finish button. After the fix, at 384 CSS pixels wide with 383 pixels of usable height, the focused field and the entire 66-pixel button were visible while editing the first and fourth notes. I tapped Finish with the keyboard open. The server received exactly the two edited notes for review. |

The keyboard regression also runs in the automated browser suite using the reduced layout height. Only functional results are published. The handset photo and voice memo stay in the private test environment.

## Exact commands

```powershell
.\setup.ps1 -Dev                                   # venv + pinned dependencies
.venv\Scripts\python -m pytest -rs -q             # full suite, including real-browser cases in Edge or Chrome
.venv\Scripts\python eval\run_answer_key.py        # 20/20, writes eval\RESULTS.md
.venv\Scripts\python -m decklog.cli inspect        # prints the graph proof queries
.\run.ps1                                          # http://127.0.0.1:8000
```

On macOS or Linux use `.venv/bin/python` in place of `.venv\Scripts\python` (see the README).

## Pending

* Other handset and browser combinations, a gallery-library selection, display-cutout variations, gloves and glare, and an uncoached field trial remain unverified. Repeat the [phone check](README.md#phone-check-android-over-usb-no-public-hosting) to evaluate another device.
* Not built: background sync while the browser is closed, password reset or self-service account creation (operator command only). Sign-in rate limits are in memory and reset on restart.
