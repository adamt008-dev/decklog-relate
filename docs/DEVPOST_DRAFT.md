# DeckLog Relate · Devpost entry

## Project overview

**Project name**

DeckLog Relate

**Tagline**

Field crews capture notes offline. Relate connects approved fixes across ships and cell sites that use the same equipment model.

**Gallery thumbnail**

Use the [project thumbnail](img/devpost-thumbnail.png). The diagram shows why Coral Spire’s finding appears in Harbor Light’s brief.

## Submission links

| Devpost field | Link |
|---|---|
| Code repository / Try it out | [DeckLog Relate on GitHub](https://github.com/adamt008-dev/decklog-relate) |
| Video demo link | https://www.youtube.com/watch?v=C_WI2KkoH-g |

## Project story

### Inspiration

A technician coming aboard MV Harbor Light finds an old note telling the crew to restart a console when chart sync stalls. Another ship has already learned that the latest update fixed the problem. How can the next technician see that correction, know whether it applies to this console, and find the person who approved it?

### What it does

DeckLog gives a technician a Mission Brief before a visit and a private place to collect notes, photos and voice memos during it. Rosa can lose signal, record what happened, rewrite one observation for the next crew and keep her photo private. When the connection returns, reviewer Ines sees the wording Rosa chose. Approving the correction updates the brief and keeps the previous advice in its history. The visit report has its own review decision.

On Harbor Light, open **Related elsewhere** and follow source **CS-07**. The finding came from MV Coral Spire, where chart sync recovered after a console update. Each ship has its own console, but both are Navcon M7s. That shared model explains why Coral Spire’s finding reaches Harbor Light. Silver Tern’s similar symptom on a Navcon M5 stays outside that path. A crew can follow the same reasoning at Alder Ridge cell site, where Pine Crossing’s source **PC-03** concerns the TeleView T4 display. A one-page PDF carries the source IDs and dates into the field.

### How I built it

Relate runs inside a Python service and persists the domain graph in one file. The graph records the equipment installed at each location, its model, visits, sources, findings and reviews. Cypher traversals produce the brief. One transaction records an approval, supersedes the old finding when appropriate, and creates the next field-page version. I included a seeded synthetic store so judges can open the exact graph behind the examples.

A service worker keeps the browser app available offline. IndexedDB saves each capture and its queued send together. On reconnect the app sends the visit, its captures and the sharing choices in order. FastAPI serves the application and ReportLab renders the brief. A judge can run the entire workflow on a laptop without an API key.

### Challenges and accomplishments

An interrupted save once left a photo on the device with no queued upload, while the screen said it had synced. I changed the save transaction and added recovery for existing records. In the browser regression, the original photo synced exactly once. In another recorded check, two edited observations from a three-capture visit reached review. The private recording and unchecked photo stayed private, and the approved PDF cited both observations.

The verified candidate passed 97 automated tests, including 16 real-browser cases, and all 20 graph answer-key cases. Each of the ten seeded field locations exported to a single Letter page. These results use synthetic records.

I tested DeckLog on a Samsung SM-S938U running Android 17 and Chrome 158. In airplane mode, with the USB route to the server disconnected, I reopened a saved brief and captured a note. It survived an offline reload and synced exactly once after reconnection. I approved its shared wording and followed the citation on the phone. I also captured a rear-camera photo and recorded and replayed a voice memo. Both stayed private. With the keyboard open in portrait, I edited the first and last of four notes and tapped the fully visible Finish button once. Both edits reached review, and the two unselected notes stayed private.

### What I learned and what’s next

A shared equipment model is a useful reason to surface another crew’s observation. Keeping the source ship and approval attached gives the reader enough context to decide whether to act on it. In a regression check, removing the model relationship removed Coral Spire’s finding from Harbor Light’s brief while Harbor Light’s own history stayed available.

Next I want to see whether a technician using a physical handset can predict exactly what the reviewer will receive, and whether a new reader can trace a printed citation without coaching.

### Origin, tools and AI assistance

I built DeckLog Relate as a solo project during the Relate by Neo4j Hackathon. The idea of capturing field notes offline and turning them into searchable, cited briefs, along with the local-first outbox pattern, came from my earlier personal note-taking idea. I designed and built the entire application for this hackathon, including the Relate graph model, Python/FastAPI backend, IndexedDB offline outbox, Switchboard UI, fixtures, and tests.

I directed the architecture and interface design. Anthropic Claude helped me write most of the code, synthetic fixtures, and documentation. I used OpenAI ImageGen for a visual design reference. OpenAI Codex helped me implement the Switchboard interface, harden offline capture and reviewer drafts, verify the build, and edit the demo. I recorded the demo in my app with synthetic data, exported its PDF, and used HeyGen Creative Studio to narrate it with a clone of my own voice. The running app has no runtime AI dependency. I use typed transcripts for voice notes.

## Built with

Relate (relate-db), Cypher, Python, FastAPI, Uvicorn, ReportLab, Pillow, JavaScript, HTML, CSS, IndexedDB, Service Workers, Playwright, pytest

## Gallery and upload details

| Field | Asset | Caption or description |
|---|---|---|
| Video | [YouTube demo](https://www.youtube.com/watch?v=C_WI2KkoH-g) (paste `https://www.youtube.com/watch?v=C_WI2KkoH-g` into Devpost) · [Narrated MP4 download](https://raw.githubusercontent.com/adamt008-dev/decklog-relate/main/demo/decklog-field-handoff.mp4) | **DeckLog Relate — An offline field visit becomes a cited brief.** Follow Rosa aboard Harbor Light, see what Ines receives when the visit syncs, and trace the approved PDF back to its source. |
| Screenshot 1 | [Harbor Light Mission Brief](img/harbor-light-brief-phone.png) | The Mission Brief shows the crew which findings are known at this location and which came from related equipment. |
| Screenshot 2 | [Why CS-07 is related](img/related-path-phone.png) | Two ships have separate Navcon M7 consoles. The shared model connects Coral Spire’s approved finding to Harbor Light. |
| Screenshot 3 | [Review queue](img/review-queue-desktop.png) | Ines sees the proposed correction, the advice it would replace and the supporting evidence before deciding. |
| Screenshot 4 | [Alder Ridge Mission Brief](img/alder-ridge-brief-phone.png) | Field crews can use the same Mission Brief at a cell site, with findings and sources tied to the installed equipment. |

## Before clicking Submit

1. Open **My projects** for the Relate by Neo4j Hackathon and confirm the entrant or team details.
2. Use the two [submission links](#submission-links) in the repository and video fields. The public repository carries the required `relate` topic. Keep it public and tagged through the winner announcement.
3. Add the thumbnail and screenshots above, preview the embedded film, and check the story and disclosures.
4. Review the entry terms and submit by **Friday, December 11, 2026 at 9:00 p.m. Eastern**. Save the Devpost confirmation or project URL.

The [event checklist](https://relate.devpost.com/), [official rules](https://relate.devpost.com/rules) and [Devpost form guide](https://help.devpost.com/article/126-know-your-submission-steps) describe the submission and judging requirements. The local mapping from criteria to artifacts is in the [build record](../BUILD_STATUS.md#submission-readiness).
