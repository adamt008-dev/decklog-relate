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
| Video demo link | [Earlier caption-only YouTube cut](https://www.youtube.com/watch?v=fa5RrHKLXfM). Replace this URL with the narrated YouTube upload before submitting. [Download the narrated film](https://raw.githubusercontent.com/adamt008-dev/decklog-relate/main/demo/decklog-field-handoff.mp4) |

## Project story

### Inspiration

A technician coming aboard MV Harbor Light finds an old note telling the crew to restart a console when chart sync stalls. Another ship has already learned that the latest update fixed the problem. How can the next technician see that correction, know whether it applies to this console, and find the person who approved it?

### What it does

DeckLog gives a technician a Mission Brief before a visit and a private place to collect notes, photos and voice memos during it. Rosa can lose signal, record what happened, rewrite one observation for the next crew and keep her photo private. When the connection returns, reviewer Ines sees the wording Rosa chose. Approving the correction updates the brief and keeps the previous advice in its history. The visit report has its own review decision.

On Harbor Light, open **Related elsewhere** and follow source **CS-07**. The finding came from MV Coral Spire, where chart sync recovered after a console update. Each ship has its own console, but both are Navcon M7s. That shared model explains why Coral Spire’s finding reaches Harbor Light. Silver Tern’s similar symptom on a Navcon M5 stays outside that path. A crew can follow the same reasoning at Alder Ridge cell site, where Pine Crossing’s source **PC-03** concerns the TeleView T4 display. A one-page PDF carries the source IDs and dates into the field.

### How we built it

Relate runs inside a Python service and persists the domain graph in one file. The graph records the equipment installed at each location, its model, visits, sources, findings and reviews. Cypher traversals produce the brief. One transaction records an approval, supersedes the old finding when appropriate, and creates the next field-page version. We ship a synthetic store so judges can open the exact graph behind the examples.

A service worker keeps the browser app available offline. IndexedDB saves each capture and its queued send together. On reconnect the app sends the visit, its captures and the sharing choices in order. FastAPI serves the application and ReportLab renders the brief. A judge can run the entire workflow on a laptop without an API key.

### Challenges and accomplishments

An interrupted save once left a photo on the device with no queued upload, while the screen said it had synced. We changed the save transaction and added recovery for existing records. In the browser regression, the original photo synced exactly once. In another recorded check, two edited observations from a three-capture visit reached review. The private recording and unchecked photo stayed private, and the approved PDF cited both observations.

The verified candidate passed 96 automated tests, including 15 real-browser cases, and all 20 graph answer-key cases. Each of the ten seeded field locations exported to a single Letter page. These results use synthetic records. The physical handset trial is still pending.

### What we learned and what’s next

A shared equipment model is a useful reason to surface another crew’s observation. Keeping the source ship and approval attached gives the reader enough context to decide whether to act on it. In a regression check, removing the model relationship removed Coral Spire’s finding from Harbor Light’s brief while Harbor Light’s own history stayed available.

Next we want to see whether a technician using a physical handset can predict exactly what the reviewer will receive, and whether a new reader can trace a printed citation without coaching.

### Prior work, tools and AI assistance

We built DeckLog Relate during the contest. We adapted the offline queue algorithm from Adam’s earlier DeckLog app (`app/outbox.js`, commit `d4cf1eeb`). Its saved-brief idea, several screens and privacy test scenarios informed the workflow. The README identifies each reused piece. An earlier contest build supplied the initial graph store code, seed logic, fixtures and graph contract.

Adam directed the project and selected the interface design. Anthropic Claude helped write most of the code, synthetic fixtures and documentation. OpenAI ImageGen supplied the design reference. OpenAI Codex implemented the interface, repaired offline capture and reviewer drafts, verified the combined build, and helped produce the demo and submission materials. All locations, field records and the generated equipment-label image are synthetic. The submission film uses our own app capture, exported PDF and synchronized on-screen captions. We generated the narration locally with Kokoro-82M v1.0 using its stock British English voice, Emma. Bundled interface fonts and icons are credited in the repository. The running app uses typed transcripts for voice notes and has no runtime AI dependency.

## Built with

Relate (relate-db), Cypher, Python, FastAPI, Uvicorn, ReportLab, Pillow, JavaScript, HTML, CSS, IndexedDB, Service Workers, Playwright, pytest

## Gallery and upload details

| Field | Asset | Caption or description |
|---|---|---|
| Video | [Narrated film with captions](https://raw.githubusercontent.com/adamt008-dev/decklog-relate/main/demo/decklog-field-handoff.mp4) · [Earlier caption-only cut on YouTube](https://www.youtube.com/watch?v=fa5RrHKLXfM) | **DeckLog Relate — An offline field visit becomes a cited brief.** Follow Rosa aboard Harbor Light, see what Ines receives when the visit syncs, and trace the approved PDF back to its source. |
| Screenshot 1 | [Harbor Light Mission Brief](img/harbor-light-brief-phone.png) | The next crew opens Harbor Light’s brief to see its approved findings and the sources behind them. |
| Screenshot 2 | [Why CS-07 is related](img/related-path-phone.png) | Two ships have separate Navcon M7 consoles. The shared model connects Coral Spire’s approved finding to Harbor Light. |
| Screenshot 3 | [Review queue](img/review-queue-desktop.png) | The reviewer sees the proposed wording, the advice it would replace and the evidence before deciding. |
| Screenshot 4 | [Alder Ridge Mission Brief](img/alder-ridge-brief-phone.png) | The same graph also connects cell sites through the installed TeleView T4 display. |

## Before clicking Submit

1. Open **My projects** for the Relate by Neo4j Hackathon and confirm the entrant or team details.
2. Use the two [submission links](#submission-links) in the repository and video fields. The public repository carries the required `relate` topic. Keep it public and tagged through the winner announcement.
3. Add the thumbnail and screenshots above, preview the embedded film, and check the story and disclosures.
4. Review the entry terms and submit by **Friday, December 11, 2026 at 9:00 p.m. Eastern**. Save the Devpost confirmation or project URL.

The [event checklist](https://relate.devpost.com/), [official rules](https://relate.devpost.com/rules) and [Devpost form guide](https://help.devpost.com/article/126-know-your-submission-steps) describe the submission and judging requirements. The local mapping from criteria to artifacts is in the [build record](../BUILD_STATUS.md#submission-readiness).
