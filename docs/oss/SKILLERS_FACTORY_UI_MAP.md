# Skillers reference map for the Factory workspace

This addendum updates the [previous UX and access proposal, #193](https://github.com/nugamak/AIContentFactory/pull/193) against Factory `main` at `7198278f04980146e98f7f462b6e896b635ea43a`. It also uses the locally accepted [Daily template route, #196](https://github.com/nugamak/AIContentFactory/pull/196) at `639a274e3f29bfb82710feb2aa1982e8b03a4f43`. The 30 indexed PNGs, their index and the original UI brief were checked byte for byte against the owner's archive. The private Russian matrix links directly to the images and browser receipts. This design document uses the same reference IDs and describes Factory's own UI.

[Beta07 workflow gaps and acceptance](SKILLERS_BETA07_GAPS.md) records the two verified product gaps from the baseline and the separate implementation slices.

## Evidence and route map

**B** identifies an anonymous browser observation with a REA receipt. **R01–R30** identify the owner-supplied screenshots. **U** identifies an unverified transition, private behavior, marketing assertion or proposed Factory behavior. A control on a screenshot establishes its visible state. It takes an executed action to establish a transition, and a recorded completed job to establish a result.

REA ran through the registered `rea-agents 6.7.0` MCP server and its `rea-playwright-browser-scenario` provider version `1`. The tool started empty, provider-owned profiles in Chromium `159.0.4402.55` from Edge and confirmed process cleanup. The observations concern public navigation and form controls. The desktop paywall, account contents and provider quotes behind sign-in are reference evidence. [REA source](https://github.com/morluto/rea)

| ID | Surface | Direct evidence and scope |
| --- | --- | --- |
| B1 | [Home](https://skillers.pro/) | Fresh REA `ev_ea7413c7955b93c9a4beeb64c8263643448cac7ea95e3c2f3d9ee2decef1089a`. The Russian origin serves a task field, shortcut buttons, anchored navigation, galleries, an audio shelf and tiers. Copy about model selection and pricing is a public claim. |
| B2 | [Recut](https://skillers.pro/recut) | Fresh REA `ev_43ee7e55c8cb6e293ac4ed259c19f8a41c00a1d7ce493845fde3ac5e3b4e4d47`. The public form has a source field, count, caption and speech controls. With an empty source, the sign-in-and-edit action is disabled. The comparison gallery is display evidence. |
| B3 | Public actions | The vertical-video shortcut opened registration with a SuperHero destination and a prompt parameter. The Recut count visibly changed from one to two, then the caption menu expanded to three choices. REA IDs `ev_81aa9f367f903e189ff8283618806d86480ce33fa9639afadb125d600e154087` and `ev_04d7a7a909a5f1cf86a4e6e237d66b63e3baa646a56c63363f049630b7d21216`. |
| B4 | Account entry routes | Models, templates, SuperHero, publishing, balance and API profile settled at login with the requested destination. A brief empty document at the model path resolved to login. REA IDs `ev_82d43b06ff57f48724de1e4120e157f84c10f2efea5430c317ceda9328b7def8` and `ev_7e85d4b1dba56b5c67a002c31a4b471a21a7705288dbcb4ba8665e5393b3ba47`. |
| B5 | Desktop and API product references | [Encore](https://skillers.pro/encore) and [the Academy lesson](https://skillers.pro/academy/encore) settled at anonymous login. R30 supplies the Windows application view. REA `ev_82f2dc7fba589e5038c877f10f0637414aef38df16d77f29f10f5ca6632e4eab`. |
| B6 | Voice filter | Selecting Voice changed the public audio shelf's selected tab. Playback was outside the observation. REA `ev_5b2f6c9e591b2336caf8d74efdf0937b82746bb6d404c05c8145c4e0f2b2872f`. |

[Sanitized REA receipts](skillers-public-rea-receipt.json) record 28 steps, 25 accessibility snapshot hashes, anonymized paths and provider cleanup across eight complete scenarios.

```mermaid
flowchart LR
  H[Anonymous home] --> G[Gallery, categories, audio and tiers]
  H --> S[Sign-in or registration]
  R[Public Recut form] --> C[Count and caption controls]
  R --> E[Sign-in affordance and disabled empty submission]
  D[Public Encore and API links] -.-> P[Private application surfaces]
  S -.-> W[Archived workspace with projects, skills, files and schedules]
  W -.-> A[Archived account connections and publishing]
  P -.-> X[Archived desktop trial gate]
```

Solid edges describe public UI relationships. Dashed edges express archived screens and entry relationships with the signed-in, installed or paid transition still unverified. A login `next` value establishes a destination hint only. The authorized material does not show content surviving a real login, completed generation or purchase, or the implementation of the entitlement service.

## Screen-to-Factory matrix

Account routes below use `/a/:slug`. **Current** means the checked main unless #196 is named. The acceptance column describes the proposed Factory behavior.

| Ref / screen | Reference actions, states and evidence | Factory destination / current | Increment and acceptance |
| --- | --- | --- | --- |
| R01 Main composer | B1/B3: anonymous task textbox and quick actions. R01: personalized greeting. U: post-login brief retention. | Workspace Agent generates a local editable draft with an explicit save. | Link a public entry to the existing composer. A shortcut fills a local draft, with the brief kept out of the URL and the queue idle until confirmation. |
| R02 Services and trends | B1: example strip and navigation. R02: grouped service tiles, plan entry and carousel. U: downstream parameter retention. | Workspace catalog and Discovery exist. | Route tiles by task and use owned examples. Keyboard navigation reaches the right task or a named setup state. |
| R03 One brief to video | B1: product claim and CTA. U: model selection and quote calculation. | Agent planning and saved storyboard, #196 template preflight. | Show an editable plan, then the named provider and known charge, unknown estimate or block before action. A draft generates no queue job. |
| R04 Model-family showcase | B1: examples with aspect ratios and model labels. U: device capability and model execution. | Creative Library and Providers. | Filter an owned showcase by format/task. A sample and a runnable local preset have distinct labels. |
| R05 Desktop product introduction | R05/B5: product-brief examples, desktop links and promo. U: installation, transcription from supplied assets and actual rendering. | Windows launcher, versioned Creative Library references and #196. | Offer a product-shot preset for owned screenshots. Saving and reopening the draft retains provenance. Use the launcher already shipped by Factory. |
| R06 Style presets | R06: selected style and embedded preview. B1 supplies the public surface. U: style application behind the gate. | Creative Library style cards and pinned shot parameters. | Preview a Factory style card using owned material. Applying a card changes only the draft; the saved version changes on confirmation. |
| R07 Assistant interoperability | B1/B5: public integration promotion and account-profile destination. U: transport, authentication and tool execution. | Providers and Connections offer current diagnostics. | Show supported setup links as readiness states. Selecting an unavailable integration makes no tool call. |
| R08 Video gallery | B1: example gallery and destinations. R08: differently cropped model thumbnails. U: generating these examples from an empty form. | Content Library, Review and provider metadata. | A card states its task, aspect ratio and actual availability. Opening an owned result resolves its retained version. |
| R09 Audio gallery | B1/B6: audio shelf and Voice tab selection. R09: selected player, list and waveform. U: sample reuse rights. | Daily narration WAV, existing Piper paths and artifact playback. | Present real owned audio with labelled voice or music category. A missing file has a truthful empty player. |
| R10 Capability catalog | B1: sections and links. R10: tag taxonomy. | Workspace Skills and Models views. | Use a task filter with an explicit active state and clear action. Keyboard selection returns focus to the result region. |
| R11 Footer/model index | B1: links by family and grouped navigation. R11: full model and tool index. | Factory landing, help and account navigation. | Group links by task, files, setup and support. Each public link resolves to a supported route or documented boundary. |
| R12 Social scheduling | R12: calendar, no connection, draft composer and add-media state. B4: anonymous boundary. U: connected schedule and sending. | Social Hub, mock scheduling, rights and exact-artifact Review. | Create and reopen a mock draft against its approved version. A missing connection states the reason and the queue performs zero live publishes. |
| R13 Tiers | B1: public tiers. R13: limits and tier comparison. U: active subscription and enforcement. | `/access` is a local sandbox, `/costs` is an operational view. | Render approved fixture plans and explicit demo labels. A plan selection cannot itself authorize a hosted action. |
| R14 Charges and credits | R14: units by modality, examples and empty operation history. B4: balance access boundary. U: conversion, charging and reconciliation. | Providers/Costs show policy and ledger information. | Preflight uses one quote snapshot with units, inputs and expiry. Unknown pricing blocks paid execution; fixtures do not create ledger entries. |
| R15 Recut entry | B2/B3: empty source, counts and caption options. R15: signed-in balance state. U: edit execution. | Authorized video ingest and Review. | Route a supported input to ingest. Missing source or grant blocks work, with known duration and format explained. |
| R16 Recut comparison | B2: public source and four display examples. R16: variant comparison and step summary. U: clip selection quality and generated outputs. | Retained Review revisions and exact masters. | Switch between two retained variants and download each matching master. Display the selected range and version. |
| R17 Catalog, base models | R17: image cards, format limits, capability and shown starting cost. B4: catalog entry. U: actual readiness. | Workspace Models and Providers. | Distinguish a known provider profile from an installed runner. Only supported input options are selectable. |
| R18 Catalog, alternative video | R18: alternate models, plain cards and auxiliary operations. B4: catalog entry. U: provider failover. | Local tools and provider contracts. | State prerequisites and the effect on the plan when explicitly changing provider. No silent model substitution. |
| R19 Catalog, transformations | R19: avatar, motion transfer, replacement and style categories. U: output quality and rights for each. | Avatar Studio, stage planning and stored references. | Give each supported task its own eligibility and permissions. Unsupported transforms stay descriptive. |
| R20 Catalog, extended outputs | R20: mixed lengths, resolutions, audio hints and partial rows. U: advertised output in real operation. | Model capabilities and setup. | Cards separate format metadata from current runtime support. Grid reading order and controls hold at 320 px. |
| R21 Tools navigation | R21: multi-group tools menu. B1: anonymous top-level section navigation. U: closed menu interactions when signed in. | Existing sidebar groups and workspace entry. | Route from concise task groups to existing tools; escape closes the dropdown and returns focus. |
| R22 Project workspace | R22: project chooser, briefs, budget indicator, files, memory entry and empty history. B4: anonymous workspace entry. U: private persistence and agent memory. | Account-scoped Workspace Agent and versioned Creative Library plans. | Reopen one exact version by ID. Account switch clears draft scope and cancels pending requests; a project never owns a second queue or balance. |
| R23 Create navigation | R23: task and modality groups with direct tool entries. U: private menu rendering and cross-link parameters. | Workspace direct links and Creative Library. | Task, template and direct editor entry converge on the same saved storyboard and Daily/Review path. |
| R24 Connections | R24: social cards and connect states, direct-delivery option. U: authorization, permission scopes and delivery. | `/connections`, `/providers` and account Social Hub. | Show local prerequisites separately from external destinations. A mock readiness test performs zero external authorizations. |
| R25 Recurring tasks | R25: empty recurring view and configure actions. U: recurrence execution and spending. | Daily profile/tick jobs and social scheduling. | Keep one authoritative schedule per existing scope. A dated one-off respects saved profile and occupied date. Cancellation updates the same queue item. |
| R26 Template collection | R26: search, categories, catalog/personal tabs and start/details. B4: template entry. U: execution and personal storage. | Workspace Skills and Creative Library workflow cards. | Search supported cards, inspect required media and create a draft with a pinned template ID/version. |
| R27 Product, voice and sound templates | R27: varied template cards and output hints. U: execution and licensing for sound or video. | Product storyboard and Daily WAV/Piper routes. | Version one ready voice or product preset. Unsupported sound formats offer an explicit setup or alternative known route. |
| R28 Creative template variants | R28: multiple visual treatments and short-video concepts. U: runtime quality and installed models. | Storyboard and qualified avatar/video presets. | Surface only available paths as runnable. Provider failure leaves the frozen plan open for correction. |
| R29 Empty preview entries | R29: cards with thumbnail placeholders and clipping option. U: result generation. | Content Library and Review. | An empty card stays a placeholder until the exact artifact exists. The detail action identifies inputs and limitations. |
| R30 Desktop access gate | R30: used-trial screen, option selection, recheck action and account change. B5: marketing only. U: browser callback, provider credentials, payment and entitlement backend. | Factory `/access` sandbox and Windows launcher. | Run local and hosted-capability fixtures separately. Refresh queries the authority; deny, expired session and offline preserve local projects and downloads. |

## UI brief additions

### A single handoff into Daily and Review

1. Agent planning creates an editable draft inside one ContentAccount. A template opens an editable draft pinned to a workflow card. Direct editor entry opens the existing editor. The navigation stores the account, document ID and saved version as appropriate. Brief text lives in the working draft and saved document.
2. Save the storyboard using the existing Creative Library API. Show the pinned version, shot count and duration with the active account. For supported saved templates, #196 supplies the existing Daily preflight. Its launch checks the FFmpeg/ffprobe files, pinned Inter font, stopped queue, available date and existing Daily profile, shows zero external provider charges and revalidates the quote before preparation and render. A dated assignment occupies the existing slot. Scheduled accounts use the existing Daily profile route.
3. Keep the existing provider and cost facts authoritative. A readiness check can establish file presence. An actual worker run establishes execution. For a future priced provider, the proposed review step must bind provider/model, input parameters, known maximum and currency, expiration, workspace and user-confirmed budget. Unknown unit cost or a changed price returns to the confirmation step. This proposal shares the current provider policy and ledger when implemented.
4. Render through `DailyAssembly` and the CPU queue. Preserve rights, the exact saved revision, and the Review decision linked to the exact artifact. Test that the download bytes match the returned artifact digest. The #196 reference covers 15 seconds of synthetic media, local FFmpeg and Whole Review. Account switching, changed input and a newly assembled master each exercise their own state and approval requirements.

### Desktop access contract proposal

The checked main ships `factory/desktop.py` with local browser launch and `/access`. The local access sandbox uses a disposable trial identity, in-memory one-time challenge, loopback session and zero paid capacity. Its expiry, logout and failed exchange are already testable. It is the integration point for an access status presentation. [Current sandbox](../WORKSPACE_ACCESS.md)

```mermaid
flowchart TD
  L[Windows launcher] --> O[Local workspace]
  O --> H[Choose a hosted capability]
  H --> B[System browser sign-in]
  B --> C[Loopback callback and one-time exchange]
  C --> E[Check workspace entitlement]
  E -->|Granted| W[Return to the requested hosted action]
  E -->|Plan denial| P[Factory access screen]
  E -->|Offline, stale or invalid| U[Retry or continue locally]
  P -->|Refresh| E
  P -->|Continue locally| O
  U --> O
```

For production, propose a short-lived sign-in attempt with state and PKCE S256, the system browser and an ephemeral literal-loopback listener scoped to that attempt. Match the attempt, issuer and callback, exchange the code once and close the listener on completion, expiry or cancellation. Use the platform credential store for hosted session secrets. Keep the mapped hosted workspace distinct from the local ContentAccount, and accept a capability result only if both the scope and the active workspace generation still match. [OAuth for native apps](https://www.rfc-editor.org/rfc/rfc8252#section-7.3) · [OAuth security practice](https://www.rfc-editor.org/rfc/rfc9700)

Reuse the [proposed entitlement schema and fixtures from #193](https://github.com/nugamak/AIContentFactory/pull/193). The server checks authenticated identity, membership, capability, plan, limits and freshness. A `401` requests sign-in, `403` reports the scoped access failure, `429` carries retry timing and `503` or offline exposes a retry state. Permit only the active response to unblock the shown hosted action. Actual metered execution must do its own server-side entitlement, idempotency and budget check. The local test gate can show mock plans and repeat the authority check without creating a payment or credit.

Acceptance includes browser cancel, expired or replayed code, wrong callback state/issuer, expired session, wrong workspace or capability, scope switch during refresh, local restart, trial exhausted, active plan, hold/disabled/insufficient quota, blocked payment link, and a refresh that still denies access. Verify that already retained local masters remain playable and downloadable in every offline or denied case. R30 supplies only the visible trial gate and check action.

### Original Factory layout and tokens

Use the [base token sheet](../../frontend/src/styles/tokens.css), the workspace's existing [studio UI](../../frontend/src/layout), and the Factory Film mark. The graphite canvas uses `--bg #11131B`, panels use `--surface-0 #151821` and `--surface-1 #1B1E28`, primary actions use `--accent #FF5800` with `--text-on-accent #11131B`, and focus uses `--focus` with `--accent-2 #FF854C`. Text, borders, semantic status, spacing and type use the current symbols. Use the app's account sidebar with a scoped list and work area. Distinguish plan status by label and affordance. Use owned material and the existing status icons. Review 1440/1366/390/320 px, RU/EN, reduced motion, tab order, menu Escape and no horizontal overflow.

A local visual fixture used the exact Factory token sheet and Film favicon from the checked main. Edge exercised both panels at 1440, 1366, 390 and 320 px, including quote blocks, continued denial on refresh, offline local access and keyboard focus return. The fixture generated zero HTTP requests and is evidence for layout and state presentation. The application behavior remains covered by the existing sandbox and #196 tests.

## Implementation order and handoff

| Slice | Owner / existing entry | Handoff and acceptance gate |
| --- | --- | --- |
| 1. Link and catalog | Application integrator, Workspace and account shell | Route inventory, owned card examples and state copy. Existing Projects/Skills/Models remain usable and account-switch tests pass. |
| 2. Template and task confirmation | Existing Creative Library → #196 → Daily → Whole Review | Integrate #196 first. Connect new template shortcuts to its saved-revision preflight. Witness one signed-off synthetic 15-second master with a matching downloadable hash. |
| 3. Media and scheduled drafts | Existing Content, Review, Social Hub and Daily profiles | Add justified catalog links and empty-state copy. A real licensed local clip and two stored edits reopen correctly. Mock publication produces zero live dispatches and requires exact Review approval. |
| 4. Access UI fixture slice | Existing `/access` and Windows launcher | Render approved fixtures, including failed refresh and account-scope changes. Local Review remains available during failed sign-in. |
| 5. Production identity and entitlements | Separate integration decision | Confirm identity provider and capability/billing boundaries, then implement the callback and server authorization test plan. Real payments, publication and connections remain separate operator decisions. |

The application integrator owns ordering and merge into `main`. The OSS workstream supplies the evidence, rights-preserving references and small acceptance cases for each slice. The `vercel-labs/skills` audit remains the next ranked source in the independent queue.
