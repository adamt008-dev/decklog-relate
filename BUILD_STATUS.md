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

**Publication, December 11, 2026.** The public GitHub repository has the required `relate` topic. The repository hosts the narrated film. Emma, the stock British English voice from Kokoro-82M v1.0, explains each step. The demo is also on YouTube at https://www.youtube.com/watch?v=zm6h9LHSGVw. I make the final Devpost submission myself. [Repository](https://github.com/adamt008-dev/decklog-relate) · [Narrated MP4](https://raw.githubusercontent.com/adamt008-dev/decklog-relate/main/demo/decklog-field-handoff.mp4) · [YouTube demo](https://www.youtube.com/watch?v=zm6h9LHSGVw)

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

* Physical Android handset: real camera and file picker, real microphone and hold gesture, on-screen keyboard over the wrap-up bar, safe-area insets, airplane-mode reload. Desktop Edge was tested with offline emulation and a simulated microphone. Steps are in the [README phone check](README.md#phone-check-android-over-usb-no-public-hosting).
* Not built: background sync while the browser is closed, password reset or self-service account creation (operator command only). Sign-in rate limits are in memory and reset on restart.
