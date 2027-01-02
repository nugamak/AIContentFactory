# Account-aware Workflow Studio

For the installed application, follow the [offline video walkthrough with screenshots](OFFLINE_VIDEO_WALKTHROUGH.md).

**Recommendation — an opt-in planning surface.** Keep the existing editors and runtime as the execution and approval authorities. Test whether a user can get to a useful storyboard with one task choice, a brief and a check. A graph may be technically connected while rights, adapters or budget still prevent execution.

Reviewed against [main at 6cb624c](https://github.com/nugamak/AIContentFactory/commit/6cb624c973cdb34d29491c1fc0daf4b4d489928f), including the integrated glass sidebar. Entry points are `/workflow-studio` and `/a/:slug/workflow-studio`. A valid account is required. The former uses the existing account redirect. The latter is lazy, outside `AppShell` and inside the existing `AccountProvider` and `AccountScope`. There is no change to default navigation, landing, server, worker or publication code.

## Navigation decision

[Routes](../frontend/src/App.tsx) distinguish global tools from account screens. [AccountContext](../frontend/src/layout/AccountContext.tsx) derives the slug from the URL. The remembered account supplies a link target on global pages. [AppShell](../frontend/src/layout/AppShell.tsx) and [the menu definitions](../frontend/src/layout/nav.ts) expose many destinations at once. In the baseline with upcoming features hidden there are 21 links in the navigation. The primary conflict is between choosing a task, configuring infrastructure and inspecting results.

| New destination | First decision | Expert access |
| --- | --- | --- |
| Home | Idea, licensed footage, 3D or blank. Resume the selected account's drafts. | Active job counts, archive, all tools |
| Builder | Edit a plan or examine runs. The account remains visible. | Type-safe wiring, node search, single group, minimap, versions |
| My videos | Which clip and which master? | Current artifact, exact Review link and full library |
| Publishing | Which destination is actually connected? | Mode, auth states, Social Hub and Connections. No send control here. |
| Accounts | Which owner, content language, timezone and daily cap? | Switch in the top bar. Open the full account configuration. |
| System | Open on demand. Search by label or path. | Three collapsible sets of links. All 30 shortcuts stay accessible in both modes. |

Simple mode starts with templates and one inspector. Professional adds connection operations, grouping and the minimap. A blank board and the phone list expose non-pointer wiring in either mode. The menu closes with Escape. Small screens use the same graph as a list, with the destination of each wire. A full desktop canvas is unnecessary on a phone.

## Existing screens and migration map

`A/` means `/a/:slug/`. This is a source inventory of the current UI contracts. It does not certify external accounts, cost limits or a successful production run. "Editor" keeps ownership of the action. "Node" opens that editor. "System" is an advanced shortcut. Remove no URL or safety control during this phase.

| Existing route or tab | Working surface and overlap | Proposed owner and entry | Preserve |
| --- | --- | --- | --- |
| `/` | Fleet overview, startup, telemetry and jobs overlap Workers, Queue and Autopilot | Home summary + System dashboard | Server stop controls and runtime truth |
| `/accounts` | Registry and selection overlap the shell picker | Accounts editor + top switch | Known accounts and stable IDs |
| `A/`, `A/overview` | Overview, status, sources, licensed import and links overlap Dashboard | Accounts editor + Source node | Rights, status, ingestion checks |
| `A/platforms` | YouTube channels and account targets overlap Connections | Accounts and Publishing | Account-specific grants |
| `A/schedule` | Schedule and timezone summary overlaps Daily | Accounts detail | Displayed configuration, no second timer |
| `A/budget` | Job, daily and monthly limits overlap Costs | Accounts detail | Limits and actual spend remain distinct |
| `A/settings` | AI role targets and rights information overlap Providers | Accounts detail | Account policy stays separate from global settings |
| `A/workspace?tab=agent` | Topic, TXT and three-shot draft, optional model proposal. Overlaps Creative | Brief node → Factory Agent editor | Explicit model request and plan save |
| `A/workspace?tab=skills` | Task shortcuts overlap template shelf | Home templates, System link | Preserve task-specific links |
| `A/workspace?tab=models` | Model inventory overlaps Providers | Inspector summary + System | Actual routing and availability |
| `A/workspace?tab=projects` | Saved projects and episodes overlap library and Daily | Home resume, My videos | Stable plan IDs and versions |
| `A/creative-library` | Characters, camera, styles, lighting, recipes, references, storyboard and workflow presets overlap Agent | Script and Shots nodes → dedicated editor | Rights, plan version and digest. A preset is not an executable graph. |
| `A/daily` | Manual assignment, automation profile, schedule, episode status, scenes, approved takes, voice, graphics, recovery and Review handoff | Video, Voice and Edit nodes → Daily editor | Existing scheduler, preflight, GPU exclusion, manual path, OTIO and exact result |
| `A/autopilot` | Cross-stage session summary overlaps Daily, Discovery and Queue | Home status and System | Real pause, simulation and worker states |
| `A/discovery?view=results`, `profiles`, `settings` | Search results, filters and profile controls overlap source intake | Source editor via tools | Quota, account filters and source rights |
| `A/avatar` | Rig, speech and avatar tools overlap voice and media preparation | Separate expert editor | Existing supported media and models. No Blender claim. |
| `A/review?run=…&clip=…` | Clips & Editor, trims, framing, subtitles, audio, immutable edits and master review | My videos + Review node → editor | Matching edit, exact artifact, viewed evidence, rights and human decision |
| `A/content` | Content inventory overlaps Review and projects | My videos library | Item identity, filters and actual availability |
| `A/content/:id` | Inspector, quality and gate details overlap Review | Open from library | Preserve demo indicators and item-level diagnostics |
| `A/branding` | Branding resources overlap composition and graphics | Accounts + expert editor | Account-specific assets and approval boundaries |
| `A/social` | Social Hub connects templates, calendar, destinations and simulation. Overlaps Daily and Connections | Publishing editor | MOCK operations remain labelled. No live-send inference. |
| `/connections` | Platform registry, picker and enrollment overlap account channels | Publishing + System | Auth and operator boundaries |
| `/connections/batch` | Batch planning and mock setup overlap Connections | System, advanced | Explicit scope and simulation limits |
| `/queue?account=…&job=…` | Stage, state, attempts and diagnostics overlap all progress views | Runs links to existing Queue | Owner, retries, locks, cancellation and job identifiers |
| `/providers` | Router, local tools, gateway, provider checks and cost limits overlap Models | Inspector links to System | Secret handling, caps, separate checks and explicit downloads |
| `/workers` | Worker health, GPU and locks overlap dashboard | System | GPU coordination and real lease state |
| `/costs` | Usage view overlaps account budget | System | Recorded costs, currency and period |
| `/logs` | Filtered diagnostics overlap job details | System | Redaction and filters |
| `/security` | CSRF, credential, logging and rights status | System | Current evidence and protections |
| `/settings` | Interface language, upcoming items, machine configuration and Doctor | System | Existing preferences and explicit diagnostics |
| `/access` | Plan and access sandbox | System | Demo status, no paid activation |
| `A/planner`, `generators`, `templates`, `analytics`, `experiments`, `learning`, `community` | Optional coming-soon screens | Existing shell with upcoming items enabled | Keep links and placeholder labels |
| `/landing` | Independent marketing surface | Outside studio | Language and independent bundle |

Preserve redirects from `/accounts/:slug` and `/accounts/:slug/:tab`, `/discovery`, `/autopilot`, `/content`, `/content/:id`, `/branding` and old upcoming links. Unknown slugs and unknown tabs must still fail closed. The menu links to parent editors for internal sections and details. It never guesses an item, plan or version ID.

## Reference study and reuse boundaries

Public pages were examined in Edge at 1440 and 390 CSS pixels, with REA used for the public ViFiX surface. Only public interactions, documentation and examples were evaluated. No private workspace, account enrollment or authenticated editor is claimed.

| Source | Observation and design decision | Scope of reuse |
| --- | --- | --- |
| [ViFiX](https://vifix.art/#canvas) | The public walkthrough annotates a connected media board. Selecting an example provides context before the mechanics of editing. Start with illustrated task cards and short notes next to previews. The public mobile page is insufficient evidence of touch editing. | No reuse grant verified. No copied images, source or branding. |
| [n8n](https://n8n.io/) and [workflow executions](https://docs.n8n.io/workflows/executions/single-workflow-executions/) | Changing the example, including Daily News Digest, makes the whole path recognizable. Separate design and execution history. Preserve a clear distinction between a checked draft and an executed version. | [Sustainable Use License and enterprise exclusions](https://github.com/n8n-io/n8n/blob/master/LICENSE.md). Observation only. |
| [Make](https://www.make.com/) and [Router](https://help.make.com/router) | Task-led template entry precedes configuration. Routing needs ordered conditions and an explicit fallback. Avoid shipping an ambiguous branch or parallelism control before the executor defines it. | [Service terms](https://www.make.com/en/terms-and-conditions). No editor or template assets reused. |
| [Comfy](https://www.comfy.org/) and [subgraphs](https://docs.comfy.org/interface/features/subgraph) | A keyboard-adjustable comparison makes media results inspectable. Compress repeated work into a named step with accessible internals. Keep model parameters in an inspector. | [Frontend](https://github.com/Comfy-Org/ComfyUI_frontend/blob/main/LICENSE) and [core](https://github.com/Comfy-Org/ComfyUI/blob/master/LICENSE) have GPLv3 license texts. No code imported. |
| [React Flow examples](https://reactflow.dev/examples), [validation](https://reactflow.dev/examples/interaction/validation), [drag and drop](https://reactflow.dev/examples/interaction/drag-and-drop), [accessibility](https://reactflow.dev/learn/advanced-use/accessibility) | Dragging moved a node in the live demo. A rejected connection left the count unchanged while a compatible one added a wire. Keep that feedback and offer a non-drag selector for touch and keyboard. | [MIT](https://github.com/xyflow/xyflow/blob/main/LICENSE), © 2019–2025 webkid GmbH. `@xyflow/react` 13.1.0 is the only new direct runtime dependency. Keep the notice and attribution. No paid examples. |

React Flow provides coordinates, selection, focusable nodes, handles, viewport and minimap. Factory owns ports, graph validation, visual cards, SVG illustrations, inspectors and all account and execution semantics. [Board](../frontend/src/workflow/Board.tsx) converts a v13 changeset into local moves. A ResizeObserver fits the visible canvas after the rail, panel or window changes. The package is imported only by the optional route. The existing React 19, TypeScript, Vite 8, CSS tokens and icons remain.

## Acceptance walkthrough

1. **Idea → script → shots → video → voice → edit → Review.** Choose the first card, enter a topic and optionally three action lines, select Check. The board saves a local version and checks types, completeness and the Agent line limit. Choose Open Factory Agent, paste the topic or import the TXT, then use its no-AI template. This is a manual, inspectable transfer of text only. Creative Library opens on Camera without a plan, so its root link would be a poor first handoff. Creative Library and Daily remain the owners of composition, saving, rights, worker selection and actual execution.
2. **Licensed source → ASR → Shorts → captions → Review.** The source node opens the existing account import. A checked wire cannot attest to ownership, language support or installed weights. Inspect the result in Clips & Editor. A local preview never grants usage rights.
3. **Blender/3D → animation → MP4 render → FFmpeg → Review.** The first three steps are external planning. A licensed MP4 can enter the current import. There is no Blender executor here. Do not promise automatic render submission.
4. **Account boundary.** Set a model profile in Professional, save, then use the workflow menu to copy to another account. Reopen the original. The copy has fresh IDs, the same node kinds, positions, topology and group, a generated name and empty inputs. Notes, media, model choices, versions, credentials, rights, budgets, schedules, Review and publication grants stay behind. A duplicate in the same account retains draft text and settings but receives new IDs. Rename, archive, recover and restore an earlier checkpoint. Restoring first checkpoints current work.
5. **Editor tests.** Drop nodes on an empty canvas or add them by keyboard. Enter or Space selects, arrows move a selected node. Connect an output by handle or choose a compatible input. Search existing and available nodes. Fold a consecutive group, zoom, fit and inspect the list on a phone. Reduced motion disables prototype transitions. An optional image or local MP4/WebM preview lives in a temporary object URL, released on removal, account or board change.
6. **Results.** Open Runs to see the account's latest 50 actual jobs, job links and attempts separately from local checks. Other accounts expose counts of RUNNING and LEASED jobs in a bounded window of 100 via the existing global read API. A dash means unavailable. The UI never exposes controls for these other jobs. My videos reads the current account's Review inbox. Playback requires an unblocked READY artifact matching the current edit. The link carries both run and clip. Playback in the prototype cannot count as a Review decision.

## Boundaries for implementation

The [graph](../frontend/src/workflow/graph.ts) models one typed chain, with one input, one output per step where applicable, one group and one final human Review. The [live adapter](../frontend/src/workflow/Live.tsx) uses existing GET resources only. Provider and session signals are hints. A live worker cannot establish that Wan weights, memory, a remote API or a publishing destination are ready. Offline, paused, MOCK, unknown and unsupported states must remain visible.

Local storage is scoped by Factory account ID and browser origin. Drafts are device-local. Local storage is neither an authorization boundary nor a shared version store. The app checks for malformed data, storage failures and stale writers, blocks account switching on conflict and offers a JSON backup of in-memory drafts. This is best effort. There is no atomic cross-tab transaction, server history, automatic conflict merge or JSON import. Avoid confidential data here. Only the current Factory editors can authorize resources. Temporary media stays outside saved versions.

### Proposed server contract before real execution

- Authorize every read and write by operator and account. Use immutable `(account_id, workflow_id, version)` records plus a separate mutable draft revision. Require expected revision on writes, return conflict with the current revision, fork explicitly to resolve it. Copy by allowlist on the server, revalidating source read and destination write permissions. Rebind every destination reference.
- Validate a schema-versioned definition and canonical digest independently of layout. Snapshot the content language, model and adapter versions, recipe and plan digests, exact asset hashes, evidence of rights, seeds where available, time zone, policy, budget reservation and effective caps. Reference grants by scoped IDs, never embed credentials. Record the actual runtime and resulting hashes. A replay can reproduce inputs without guaranteeing identical pixels.
- Preflight each node against supported capabilities. Require an explicit action before any real submission. Resolve one existing Daily or licensed-import operation with a stable idempotency key and correlate workflow version, execution, node, existing job IDs, attempts and artifacts. No general graph executor, polling scheduler, duplicate worker pool, implicit download or speculative provider probe. Keep current locks, retries, recovery, cancellation and kill switch. Fail closed on unknown status or missing rights.
- Derive a bounded, server-authorized per-account activity summary instead of trusting client filtering of global jobs. Only show an execution under a workflow once that correlation exists. The output link must resolve the exact account, run, clip, edit and master. Recheck rights and approval after any edit or replay. Publishing remains a separate operator action.

### Rollout and rollback

1. Compare the opt-in board with Workspace in a moderated test. Newcomers should reach a local three-shot plan without a technical screen and explain whether money was spent. Experts should find an existing job and the exact Review master, switch accounts and explain the copy exclusions. Record completion, wrong-account actions, assistance and time. No human usability results are claimed here.
2. Implement account-owned drafts, revisions, restore and read-only capability summaries behind a flag. Add negative cross-account, stale revision, blocked rights and missing artifact cases. Refuse execution until those tests pass.
3. Enable one approved Daily recipe through the existing pipeline only after provenance, budgets, GPU coordination and recovery tests. Then evaluate licensed Shorts separately. Keep Blender external pending an adapter. Keep publishing outside the board.
4. Integrate the accepted navigation into the existing glass rail only after parity tests for every destination, history, keyboard focus, mobile and both languages. Until then rollback is removal of the optional route and its dependency. No data migration or server rollback is necessary for this PR.

## Evidence and limits

Run `npm run typecheck`, `npm run test:unit`, `npm run build` and Playwright for `e2e/workflow-studio.spec.ts` and `e2e/studio-shell.spec.ts` in `frontend` with the repository's served frontend. The automated route tests use fixtures. A separate Windows check used Edge with a copied beta database, local media and a read-only HTTP guard. No real job submission, model generation, billing, weight download, approval or publication was exercised. The master was an existing account result. No previously completed job is claimed as a board execution.

| CSS width | Current dashboard and Workspace | Optional studio |
| --- | --- | --- |
| 1440 | 21 navigation links, resource and project information | Five primary buttons plus System. Three task choices. All seven story nodes and inspector fit. |
| 1024 | Same destinations with less space | Canvas fits again after resize. Full text in inspector, zoom for small card labels. |
| 390 | Existing drawer and original routes | Task cards, all seven steps as a scrollable list, per-step dialog and non-drag wiring. |

The browser check measured zero horizontal page overflow on these six new views and the six corresponding baseline views. The planning entry takes three actions on desktop (choose, type, check). A phone adds closing the step sheet. Reaching a real plan still requires the explicit text handoff and existing editor. This comparison measures structure and interaction paths, not a conversion or speed improvement. Screenshots of the local test data are distributed privately.
