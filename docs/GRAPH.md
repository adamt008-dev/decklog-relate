# DeckLog Relate graph contract

Relate (`relate-db==1.6.0`, single `.rl` file) is the authoritative store. Search,
timelines, briefs and the PDF are derived from live queries. Every node carries
`id` (unique per label) and `ws` (workspace id); every read filters on `ws`.

## Nodes

| Label | Key properties | Notes |
|---|---|---|
| `Workspace` | `id`, `name` | `ws-demo` (ten places) and `ws-iso` (isolation tests) |
| `User` | `id`, `ws`, `name`, `role` (`technician`/`reviewer`) | synthetic, local-only personas |
| `Location` | `id`, `ws`, `kind` (`ship`/`cell_site`), `name`, `code`, `aliases` (list), `area_label` | `code` is the vessel call name or site ID |
| `Equipment` | `id`, `ws`, `label`, `aliases` (list), `area` | an installed instance; `area` is a deck or a cabinet |
| `Model` | `id`, `ws`, `name`, `cls` | equipment model; `cls` is the equipment class |
| `Visit` | `id`, `ws`, `date`, `started_at`, `ended_at`, `status` (`open`/`ended`), `purpose` | `id` is client-generated for field visits |
| `Capture` | `id`, `ws`, `kind` (`note`/`photo`/`voice`), `text`, `caption`, `media`, `transcript_by`, `created_at` | PRIVATE to its author |
| `Source` | `id`, `ws`, `date`, `text`, `status` (`pending`/`approved`/`rejected`/`withdrawn`), `audience` (`workspace`), `media` | technician-authorized shareable wording; readable IDs such as `CS-07` |
| `Finding` | `id`, `ws`, `text`, `status` (`pending`/`approved`/`rejected`/`superseded`/`withdrawn`), `kind` (`observation`/`correction`), `date` | official only when `approved` |
| `Issue` | `id`, `ws`, `label`, `keywords` (list) | local issue/fix topic used by search and conflicts |
| `Review` | `id`, `ws`, `decision` (`approved`/`rejected`), `at`, `note`, `edited` | audit record |
| `DocRevision` | `id`, `ws`, `doc` (`page`/`report`), `version`, `title`, `body`, `status` (`proposed`/`approved`/`rejected`), `at` | living page versions and visit reports |

## Relationships

```
(User)-[:MEMBER_OF]->(Workspace)
(Location)-[:IN_WORKSPACE]->(Workspace)
(Location)-[:HAS_EQUIPMENT]->(Equipment)-[:OF_MODEL]->(Model)
(Visit)-[:AT]->(Location)          (Visit)-[:BY]->(User)
(Capture)-[:IN_VISIT]->(Visit)     (Capture)-[:BY]->(User)
(Source)-[:SHARED_FROM]->(Capture) (Source)-[:FROM_VISIT]->(Visit)   (Source)-[:BY]->(User)
(Finding)-[:EVIDENCED_BY]->(Source)
(Finding)-[:ABOUT]->(Location)     (Finding)-[:CONCERNS]->(Equipment)
(Finding)-[:REPORTS|FIXES]->(Issue)
(Finding)-[:CORRECTS]->(Finding)          pending correction -> finding it would replace
(Finding)-[:SUPERSEDES]->(Finding)        newer -> older; older gets status `superseded`
(Finding)-[:CONFLICTS_WITH]->(Finding)    unresolved disagreement between approved findings
(Review)-[:DECIDES]->(Finding|DocRevision) (Review)-[:BY]->(User) (Review)-[:CITES]->(Source)
(DocRevision)-[:DOCUMENTS]->(Location)    (DocRevision)-[:REPORT_OF]->(Visit)
(DocRevision)-[:PREVIOUS]->(DocRevision)  (DocRevision)-[:CITES]->(Source)
(DocRevision)-[:PROPOSED_BY]->(User)
```

## The related-observation path

```
(here:Location)-[:HAS_EQUIPMENT]->(:Equipment)-[:OF_MODEL]->(m:Model)
      <-[:OF_MODEL]-(other_eq:Equipment)<-[:HAS_EQUIPMENT]-(other:Location),
(f:Finding {status:'approved'})-[:CONCERNS]->(other_eq),
(f)-[:EVIDENCED_BY]->(s:Source {status:'approved'})
```

A correction is proposed as `(new:Finding {status:'pending'})-[:CORRECTS]->(old)`.
Approval deletes that edge and creates `(new)-[:SUPERSEDES]->(old)` in the same
transaction; rejection or withdrawal deletes it and leaves `old` untouched. A
withdrawn source marks its finding `withdrawn`.

A finding reaches another location only through a shared `Model`. A keyword match
on a different model has no path and is excluded. Removing one `OF_MODEL` edge
removes the related observation while local history stays.

## Read rules

1. Filter by `ws` first, then by status/audience, before ranking or rendering.
2. Coworkers and reviewers read `Source.text` only. `Capture.text`, audio and
   unshared media are returned only to the capture's author.
3. Briefs, search, reports and PDFs use `approved` findings with an `approved`
   source; `superseded` findings appear only in history.
