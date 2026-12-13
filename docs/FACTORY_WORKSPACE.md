# Factory workspace · route and interaction map

Baseline 5d77046ce16f2bd3183313c6f0e4a2c9bbc06883. The reference set was inspected locally. The numbered rows below refer to the 30 indexed images. Screens, third-party branding, sample faces, prices and media stay outside the repository. This document distinguishes current services from design targets.

## Identity

Use frontend/src/styles/tokens.css and graphite-studio.css, the film mark in Sidebar and frontend/public/favicon.svg. Graphite is the canvas. Molten Orange identifies one primary action per region. Retain the current landing and the dashboard.

| Role | Tokens and source values |
|---|---|
| Background, navigation, panel, elevated | --bg #11131B, --surface-0 #151821, --surface-1 #1B1E28, --surface-2 #222632, --surface-3 #292E3A |
| Text, secondary, supporting | --text #E8EAED, --text-2 #AEB5C4, --text-3 #929BAD |
| Primary, primary text, link and keyboard focus | --accent #FF5800, --text-on-accent #11131B, --accent-2 #FF854C |
| Dividers and interactive borders | --line #333848, --line-2 #414758, --line-3 #535B6E, --line-control #737B90 |
| Success, warning, error, information, demonstration | --ok #68D5A1, --warn #F4C457, --danger #FF8188, --info #85BBFC, --demo #D78CFF |

Use Inter and JetBrains Mono. Preserve the 256 px studio rail, 64 px header, 960 px drawer breakpoint, reduced motion tokens, menu focus and native fields. Do not rely on a status color alone.

## Two layouts within the existing account shell

```text
Film / Factory   | Account switcher                   System
                 | Agent    Skills    Models    Projects    Access
Account links    |      What would you like to make?
                 |      [ Brief or local text attachment    ]
                 |      [ Project   Local   API cap 0  Plan ]
                 |      [ Editable scenes 1 / 2 / 3         ]
Factory links    |      [ Confirm save     Continue in Daily ]
```

```text
Menu     Account      Status
Agent  Skills  Models
Projects   Access
Search tasks
All   Video   Audio   Edit
[Original preview         ]
[Inputs and availability  ]
[Open task]      [Details]
```

## Interaction inventory

| Image | Observed structure | Factory destination and boundary |
|---|---|---|
| 01 | Task field above quick actions | Account workspace, preview before any save |
| 02 | Service tiles with examples | Filter by task, no promotional entitlements |
| 03 | One prompt and a single action | Open composer from dashboard |
| 04 | Mixed aspect examples | Describe actual input and output ratios |
| 05 | Desktop product demonstration | Existing /landing and local launcher, no remote binary link |
| 06 | Style choice beside preview | Creative Library style cards and saved plan |
| 07 | Integration explanation | /providers for authorized configurations only |
| 08 | Model badges on previews | Distinguish an installed model from a supported profile |
| 09 | Selected sound and track list | Daily WAV and Piper, no music engine claim |
| 10 | Compact capability filters | Keyboard-accessible category buttons |
| 11 | Catalogue by modality | Models, cost and setup links |
| 12 | Calendar, selection and composer | Existing account social calendar and queue, no live publication |
| 13 | Tier comparison | Sandbox access and local mode, no invented pricing |
| 14 | Units and costs | /costs and provider policy, unknown stays unknown |
| 15 | Source and cut controls | Account overview ingest with source rights |
| 16 | Versions side by side | /review with exact run, item, version and master |
| 17 | Model previews | Video profile, GPU requirements |
| 18 | Text-only provider entries | External routes require verified credentials and authorization |
| 19 | Task tags | Explicitly unavailable image generation where no service exists |
| 20 | Partial rows | Responsive intrinsic grid with stable reading order |
| 21 | Multi-column tools | Link to existing tools instead of duplicating sidebar sections |
| 22 | Account, instructions and shortcuts | Project-scoped composer and explicit confirmation |
| 23 | Creation menu | Direct tool links alongside templates |
| 24 | Platform tiles and connection actions | /connections, /providers, account social. No OAuth in this pass |
| 25 | Schedule empty state | Existing Daily profile and recurring controls |
| 26 | Searchable templates | Original previews, inputs, action and disclosure |
| 27 | Voice, product and sound | WAV workflow separated from unsupported music |
| 28 | Visual scenario list | Editable three-scene plans and Avatar Studio |
| 29 | Compact empty previews | No stock results or fabricated availability |
| 30 | Browser sign-in and status refresh | Explicit sandbox only. Backend determines state, offline Review remains available |

## Ownership and acceptance

A project in this slice is a versioned Creative Library plan inside one ContentAccount. The account owns characters, grants, files, jobs, runs and Review decisions. The account path controls scope. A project does not create another account, scheduler, queue or paid balance. The creative-library API provides documents and revisions. The social/daily API owns preparation, immutable inputs and job results. The existing provider checks inspect local prerequisites. Local file checks alone cannot prove inference. /workers, /queue, /content, /costs and /settings remain authoritative.

Direct Chat, catalogue and editor routes must converge at saved revisions. Confirm every write, separate the no-cost planning step from any compute, and retain explicit rights and Review decisions. Persist no hidden agent memory. Test navigation, changed account, failed requests, long labels, keyboard, 320/390/1366/1440 layouts and exact master download. Commercial identity, entitlement authority and prices require an operator-approved provider.
