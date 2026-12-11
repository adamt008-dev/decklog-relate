# DeckLog Relate

Field technicians on ships and cell sites learn things that the next crew needs: that a console update made an old workaround obsolete, or that a status screen's timestamp can lie. DeckLog lets a technician capture notes, photos and voice memos during a visit, even without signal, then choose exactly what to share. A named reviewer approves what becomes official. **Relate** stores the whole story as a graph (location, installed equipment, equipment model, visit, private capture, shared source, finding, review, document version), and every Mission Brief line is produced by a live graph query with a source ID and date.

The key query: Harbor Light has a bridge console of model Navcon M7. Coral Spire has the same model, and an approved finding there cites note **CS-07**. Harbor Light's brief shows CS-07 as a *related observation from MV Coral Spire*. Silver Tern also mentions "chart sync", but on an older Navcon M5, so there is no graph path and it does not inherit that conclusion. The same design links cell sites: Alder Ridge sees Pine Crossing's **PC-03** through the shared TeleView T4 display.

**Start here.** Watch the technician lose signal, save her work, choose what to share, and hand the next crew a cited brief. Then follow source CS-07 yourself using the steps below. [Download the 74-second narrated demo with captions](https://raw.githubusercontent.com/adamt008-dev/decklog-relate/main/demo/decklog-field-handoff.mp4) · [Demo on YouTube](https://www.youtube.com/watch?v=C_WI2KkoH-g) · [Run the app](#run-the-app) · [Sample Harbor Light brief](demo/sample-brief-harbor-light.pdf)

## How Relate powers this

DeckLog Relate runs Relate embedded in the Python server, in **single-file mode**. This lets a judge take the same fleet graph from one machine to another, reopen it, and inspect the relationships without a separate database service or account. The checked-in store holds the synthetic starting state. The app opens a working copy in `data/decklog.rl` so a reviewer's decision persists across restarts and the next judge can start from the same evidence. [Seeded Relate store](demo/decklog-demo.rl) · [Graph model](docs/GRAPH.md)

```cypher
MATCH (here:Location {id:'loc-harbor-light'})-[:HAS_EQUIPMENT]->(:Equipment)-[:OF_MODEL]->(m:Model)
      <-[:OF_MODEL]-(other_eq:Equipment)<-[:HAS_EQUIPMENT]-(other:Location)
WHERE other.id <> here.id
MATCH (f:Finding {status:'approved'})-[:CONCERNS]->(other_eq)
MATCH (f)-[:EVIDENCED_BY]->(s:Source {id:'CS-07', status:'approved'})
RETURN here.name AS brief_for, m.name AS shared_model, other.name AS source_ship, s.id AS source
```

Deleting one `OF_MODEL` edge makes CS-07 disappear from Harbor Light's brief while Harbor Light's own history stays, proven by `test_removing_shared_model_edge_drops_related_finding_keeps_history` in `tests/test_brief_slice.py`.

![Harbor Light Mission Brief on a phone-width screen](docs/img/harbor-light-brief-phone.png)

![The Relate path behind CS-07 on a phone-width screen](docs/img/related-path-phone.png)

![Reviewer queue on a desktop screen](docs/img/review-queue-desktop.png)

All data is synthetic. Five fictional ships and five fictional cell sites, plus a tiny isolation workspace for privacy tests.

## Run the app

Use Windows 10/11 and Python 3.12, 3.13 or 3.14. The verified environments were Windows 11 with Python 3.12.15 and 3.14.0. Setup downloads the pinned Python packages. The app then runs locally without an API key or a paid service.

On the project's GitHub page, choose **Code → Download ZIP** and extract it, or clone it with the HTTPS URL under **Code**. Open PowerShell in the folder containing `setup.ps1` and `run.ps1`.

```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
powershell -ExecutionPolicy Bypass -File .\run.ps1
```

Open **http://127.0.0.1:8000**. Select **Rosa Vance**, then **Use demo password** and **Sign in**. Open **MV Harbor Light → Mission Brief → Related elsewhere**. Find **CS-07** and select **Why is this related?** to see how both ships connect to the Navcon M7 model. `run.ps1` also accepts `-Port` (for example `-Port 8001`) and `-NoDemoLogin` (see below).

The first start copies the seeded judge store `demo\decklog-demo.rl` into `data\decklog.rl`. Your demo work stays in `data\`. Restarting keeps it. To start again from a clean demo, run `.venv\Scripts\python -m decklog.cli reset`, which archives `data\` instead of deleting it.

macOS or Linux (verified on Linux with Python 3.12; macOS untested):

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m decklog.server --demo-login      # then open http://127.0.0.1:8000
.venv/bin/python -m decklog.cli reset                # start again from the clean demo store
```

### Synthetic demo personas

Signing in needs a password. The server checks it (scrypt hash, constant-time compare), then issues an HttpOnly, SameSite=Strict session cookie (also `Secure` over HTTPS) that lasts 14 days. Five wrong passwords for one user ID from one client address within five minutes lock that pair for five minutes (the real user can still sign in from another address), and 20 failures from one address across any user IDs lock that address for five minutes. After 10 failures for one account from any addresses in 15 minutes, that account only accepts an attempt every 2 seconds, doubling to 30 seconds (never a long lock; a successful sign-in clears it; an address that signed in as that user within 30 days, remembered as a hash in `data/known_clients.json`, skips this delay but keeps its own five-failure lock). Made-up user IDs follow the same limits, so responses do not reveal which IDs exist, but their state is kept in separate evictable maps. IPv6 clients are grouped by /64. The address is the socket peer; `X-Forwarded-For` is ignored unless that peer is listed in `DECKLOG_TRUSTED_PROXIES` (comma-separated IPs or CIDRs) or `--trusted-proxy` (repeatable), in which case the right-most entry that is not itself a trusted proxy is used. The default is no trusted proxies.

There are two modes:

* **Demo mode** (default for `run.ps1`; otherwise `python -m decklog.server --demo-login` or `DECKLOG_DEMO_LOGIN=1`). The sign-in screen lists the six synthetic personas below and shows the shared demo password with a "Use demo password" button. The password is in `demo/demo-credentials.json`, and every persona uses it. On the first demo start the server writes `data/credentials.demo.json` (hashes only, never the plaintext) with that password for every user in the store. Demo mode reads only that file; credentials an operator set in `data/credentials.json` are not used in demo mode. To re-create the demo file, stop the server and delete it.
* **Normal mode** (`run.ps1 -NoDemoLogin`, or start the server without the flag). `GET /api/personas` returns an empty list, so the sign-in screen is just a user ID and password, and no credentials are created. This mode reads only `data/credentials.json`, never the demo file, so the demo password does not work here. The server refuses to start (exit code 2) if any entry in `credentials.json` accepts the demo password, for example one left in an older local data directory; delete it or set new passwords. An operator sets passwords:

  ```powershell
  .venv\Scripts\python -m decklog.cli list-users
  .venv\Scripts\python -m decklog.cli set-password tech-rosa   # prompts twice, minimum 10 characters
  ```

  `set-password` also reads one line from stdin when it is not a terminal (for scripts), takes effect in a running server, and signs that user out everywhere.

Wrong password, unknown user and a user with no password all return the same 401 `bad_credentials`.

| Persona | Role | Workspace |
|---|---|---|
| Rosa Vance | technician | DeckLog demo fleet |
| Malik Osei | technician | DeckLog demo fleet |
| Ines Calder | reviewer | DeckLog demo fleet |
| Jonah Reyes | reviewer | DeckLog demo fleet |
| Tam Ibarra | technician | Isolation test workspace |
| Uma Dell | reviewer | Isolation test workspace |

## The 90-second path

1. Sign in as **Rosa Vance**. Open **MV Harbor Light**. The brief shows local history and, under *Related observations elsewhere*, **CS-07 · 2026-11-12 · MV Coral Spire**. Tap **Why is this related?** to see the actual Relate path.
2. **Start visit here**. Type a note, add a photo with a caption. Each item shows *saved on device · queued* until it syncs.
3. **Wrap up**. Tick *Share* on one note, rewrite it as the shareable wording, pick *Bridge console*, issue *Chart sync stall*, and *Corrects HL-04*. Everything unticked stays private.
4. Switch account to **Ines Calder**. Open the review queue. She sees only the shareable wording, what it would replace, and supporting evidence (CS-07). Edit if needed, then **Approve**.
5. Reopen Harbor Light. The new note is in *Known here*, HL-04 is listed as history only, the field page is version 2, and the timeline names the approver.
6. Open **Alder Ridge**: PC-03 from Pine Crossing arrives through the TeleView T4 model, and Copper Bend's look-alike note on a TeleView T2 does not.

See [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) for narration.

## Verify

```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1 -Dev
.venv\Scripts\python -m pytest -rs -q
.venv\Scripts\python eval\run_answer_key.py
```

macOS or Linux:

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt     # browser tests use an installed Chrome or Edge, else they skip
.venv/bin/python -m pytest -rs -q
.venv/bin/python eval/run_answer_key.py
```

* `pytest` runs 97 tests: the seed and brief slice, the API workflow and permissions, sign-in and sessions, the review-fix and open-issue regressions, the 20-case answer key, and 16 real-browser cases (offline flow, capture recovery and atomic saves, discard, queued recording delete, push-to-talk with a fake microphone, wrap-up on a second device, share again, reviewer drafts, keyboard-visible wrap-up, layout and large-text save feedback; they use installed Microsoft Edge or Chrome through Playwright and skip if neither is found; `.venv\Scripts\python -m pytest -rs` shows whether it was skipped).
* `eval\run_answer_key.py` scores 20 cases (6 lookups, 6 relationship queries, 8 traps) across both domains and writes [eval/RESULTS.md](eval/RESULTS.md). Current result: **20/20**.

### Inspect the graph

```powershell
.venv\Scripts\python -m decklog.cli inspect
```

On macOS or Linux: `.venv/bin/python -m decklog.cli inspect`.

This prints the proof queries against `demo\decklog-demo.rl`: the Harbor Light → Navcon M7 → Coral Spire → CS-07 path, the superseded CS-02, the pending HL-09 correction, the same-keyword/different-model trap, the Alder Ridge → TeleView T4 → PC-03 path and the unresolved Maple Hollow disagreement. The graph contract is in [docs/GRAPH.md](docs/GRAPH.md).

Sample output generated from the judge store: [demo/sample-brief-harbor-light.pdf](demo/sample-brief-harbor-light.pdf) and [demo/sample-brief-alder-ridge.pdf](demo/sample-brief-alder-ridge.pdf). Rebuild them with `.venv\Scripts\python -m decklog.cli build-demo`.

## What it enforces

* **Privacy at the server.** The acting user always comes from the session cookie. Private captures, raw wording, recordings and unshared photos are returned only to their author. Coworkers read approved shareable wording only. Pending, rejected and withdrawn items stay out of briefs, search, PDFs and other users' source pages. Workspaces are isolated in every query, including media and PDF endpoints.
* **Stale tabs.** Mutating requests name the user the tab believes it is. After an account switch elsewhere, the old tab gets `identity_changed`, acts on nothing, and refreshes.
* **Exactly-once review.** Approval is one Relate transaction: the finding and source status, the review record, the supersession edge and a new field-page version. A second approval returns `already`. A different decision from a second reviewer gets a conflict. The reviewer must name the source revision they read. If the technician edited or withdrew it meanwhile, nothing is published.
* **Offline capture.** The app shell is cached by a service worker. Visits, notes, photos and voice recordings go into IndexedDB before any network attempt, under the signed-in technician's key. Sync sends the visit first, then its captures, then the wrap-up, with stable client IDs so retries never duplicate. Another user's queue is never sent under the wrong identity. The capture and its send operation commit together. Opening the app repairs older local-only captures under their original owner and capture ID. “Synced” requires a server confirmation or a completed send operation.
* **Evidence in every line.** Each brief line carries its source ID, date and, for related observations, the other location's name. An unresolved disagreement shows both sources. Equipment with no approved record is listed as missing evidence.

## Phone check (Android over USB, no public hosting)

Camera, microphone and service workers need a secure context; `localhost` qualifies, a LAN IP over plain HTTP does not.

1. Start the server with `.\run.ps1` (port 8000).
2. On the PC, open `chrome://inspect/#devices` in Chrome, enable **Discover USB devices** and **Port forwarding**, and add the rule device port `8000` → `localhost:8000`.
3. On the phone (USB debugging on), open **http://localhost:8000** in Chrome. The phone needs `localhost` for the secure context; on the PC itself use http://127.0.0.1:8000 as everywhere else in this README, so PDF source links stay on the signed-in origin.
4. Sign in, save the location brief, take a photo and record and replay a voice note. Try denying microphone permission and saving a typed note.
5. To test offline capture, enable airplane mode and unplug the USB cable or disable its port forwarding. Verify a fresh server request fails, reload the saved app, capture offline, and check the queue. Reconnect using the same device port and confirm each item syncs once. Chrome forwards this connection over the cable even when wireless networking is unavailable. [Chrome USB port forwarding](https://developer.chrome.com/docs/devtools/remote-debugging/local-server/)

## Origin, stack and credits

I built DeckLog Relate as a solo project during the Relate by Neo4j Hackathon. The idea of capturing field notes offline and turning them into searchable, cited briefs, along with the local-first outbox pattern, came from my earlier personal note-taking idea. I designed and built the entire application for this hackathon, including the Relate graph model, Python/FastAPI backend, IndexedDB offline outbox, Switchboard UI, fixtures, and tests.

I directed the architecture and interface design. Anthropic Claude helped me write most of the code, synthetic fixtures, and documentation. I used OpenAI ImageGen for a visual design reference. OpenAI Codex helped me implement the Switchboard interface, harden offline capture and reviewer drafts, verify the build, and edit the demo. I recorded the demo in my app with synthetic data, exported its PDF, and used HeyGen Creative Studio to narrate it with a clone of my own voice. The running app has no runtime AI dependency. I use typed transcripts for voice notes.

* [Relate](https://pypi.org/project/relate-db/) `relate-db==1.6.0`, embedded graph database (single `.rl` file). All live relationships, approval state and the evidence trail.
* FastAPI 0.166 + Uvicorn 0.56, ReportLab 5.1 for the PDF. Plain HTML/CSS/JavaScript client with no build step. pytest, httpx, pypdf and Playwright for tests.
* The Switchboard interface bundles Archivo Narrow and Atkinson Hyperlegible Next (SIL Open Font License) and Tabler Icons (MIT). See [asset licenses](web/static/asset-licenses.txt).
* The synthetic label-plate photo is generated by `tools/make_fixture_media.py`.

## Known limits

* Tested on one physical Samsung SM-S938U (Android 17, Chrome 158). A saved brief and queued note survived an airplane-mode reload. After reconnecting, the note synced once and appeared in the next crew’s brief after approval. Rear-camera capture and microphone recording, replay and private sync passed. With the portrait keyboard open, the full Finish button stayed visible while editing. A single tap sent both edited notes for review. [Handset test results](BUILD_STATUS.md#physical-android-handset)
* Upload while the browser is closed (background sync) is not implemented. Queued items send when the app is open and online.
* Single-process server by design (Relate's Python connection is owned by one thread).
* Demo mode publishes one shared password for synthetic accounts on purpose, so judges can try the app. Do not run `--demo-login` on a network you do not control, and do not put real people or data in it. Outside demo mode, accounts exist only when an operator sets a password.
* Sign-in is a small built-in layer: no password reset, no self-service password change, no multi-factor, and only basic brute-force limits (they are per client address and user ID and in memory, so they reset on restart, and behind a reverse proxy every client shares the proxy's address unless you configure trusted proxies). Sessions and password hashes are JSON files in `data/`, protected only by file permissions. Serve over HTTPS if it is reachable beyond localhost. This is a hackathon build, not a production deployment.
