# 90-second walkthrough

[Watch the 74-second DeckLog Relate demo](../demo/decklog-field-handoff.mp4). The captioned submission film follows Rosa’s offline visit, Ines’s approval and the cited one-page brief.

For this recording, the browser used a disposable copy of the synthetic store. The final PDF was exported from that same visit and checked for the new source HL-10 and supporting source CS-07 before editing. This keeps the capture, decision and document consistent across cuts. For publication, the existing on-screen captions carry the story across all eight chapters. The upload copies the original H.264 picture stream. The private edit used the Microsoft Mark system voice for narration. The publication export contains one video stream and uses no soundtrack.

Setup before recording: stop the server if it is running, run `.venv\Scripts\python -m decklog.cli reset` (it moves the data folder, which fails while the server holds the store open), then start with `.\run.ps1` so the store is fresh (it starts in demo mode: the sign-in screen lists the personas and shows the shared demo password, which is stored in `demo\demo-credentials.json`; `-NoDemoLogin` hides the list and needs passwords set with `decklog.cli set-password`). Optional pre-roll: `.venv\Scripts\python -m decklog.cli inspect` prints the graph proof queries. Browser at phone width (DevTools device toolbar, 390 × 844) for the technician; a normal window for the reviewer. Target: about 90 seconds, under 2 minutes with the optional offline insert.

| Time | Screen | Say |
|---|---|---|
| 0:00–0:10 | Persona picker → Rosa Vance → **Use demo password** → Sign in → Ships (5), Cell sites (5) | "DeckLog captures what field technicians learn and hands it to the next crew. Everything you see comes from live queries on a Relate graph." |
| 0:10–0:25 | MV Harbor Light → Mission Brief | "Harbor Light's brief cites every line by note ID and date. Under related observations is CS-07 from MV Coral Spire: the old chart-sync workaround is obsolete after the 2.4 update." |
| 0:25–0:35 | Tap **Why is this related?** on CS-07 | "Here is the actual path Relate returned: Harbor Light has a Navcon M7 console, Coral Spire has the same model, and an approved finding there cites CS-07. Silver Tern mentions chart sync too, but on an older M5, so it doesn't inherit this. CS-02, the old advice, is history only." |
| 0:35–0:55 | Back → **Start visit here** → type a note → **Wrap up** → tick Share, edit wording, choose Bridge console, issue Chart sync, corrects HL-04 → **Finish visit and send shared items for review** | "Rosa records a private note. At wrap-up she decides what travels and rewrites it in shareable words. Her original stays private." |
| 0:55–1:10 | Switch account → Ines Calder → Review queue → **Approve** | "Ines, a named reviewer, sees only the shareable wording, what it would replace, and the supporting Coral Spire evidence. Approval is one transaction, and approving twice changes nothing." |
| 1:10–1:20 | Harbor Light brief → new note in Known here, HL-04 in history; Field page → Version 2; Timeline → approved by Ines | "The brief changed, the field page has a new version with the old one kept, and the timeline names the approver." |
| 1:20–1:30 | Alder Ridge → brief → PC-03 from Pine Crossing; **Brief PDF** | "The same design works for cell sites: Alder Ridge gets Pine Crossing's PC-03 through the shared TeleView T4, while a look-alike note on a different model is excluded. One page, printable, every line cited." |

Optional offline insert (10–15 s, after 0:35): DevTools → Network → Offline → reload → start a visit and save a note (shows *queued*) → back Online → the item shows *synced*.
