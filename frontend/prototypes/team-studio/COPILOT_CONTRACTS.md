# Workflow Studio and Copilot integration proposal

This is a handoff for the primary integrator and OSS. Everything below the UI boundary is a proposed contract. There is no new HTTP handler, scheduler, provider, or execution path in this change.

## Decision and scope

Continue [#279](https://github.com/nugamak/AIContentFactory/pull/279) under [#280](https://github.com/nugamak/AIContentFactory/issues/280). The branch includes the [glass rail](https://github.com/nugamak/AIContentFactory/pull/272). Its common ancestor with the reviewed Beta19 baseline is `6cb624c`. Rechecked [origin/main after #281](https://github.com/nugamak/AIContentFactory/commit/e989167bdbec4540fe4492c4e5bce1abbac5b6e4) before submitting. That integration adds Creative Library transaction work and an offline ASR timing diagnostic without any new frontend delta. Checked [Beta19](https://github.com/nugamak/AIContentFactory/commit/1497ec45ba7e7ffbf831f9f2d5349e0185e3889b) separately. The frontend delta since that ancestor is Daily's motion and diction option and its test. Keep that profile, seed semantics and pronunciation handling in Daily. Never infer the profile from pixel dimensions. [Landing](https://github.com/nugamak/AIContentFactory/pull/269) remains independent.

The [complete route and editor inventory](../../../docs/WORKFLOW_STUDIO.md#existing-screens-and-migration-map) still applies. These are entry points, with the original URLs as the fallback. Home, simple steps, React Flow and proposed edits all share one account document in this study. The earlier opt-in canvas and stored linear projects remain accessible. Converge these formats through an explicit migration before enabling the studio in AppShell.

| Primary item | Existing destinations and shortcuts | Role of the header |
| --- | --- | --- |
| Home | Dashboard, Workspace Agent / Skills / Projects, templates, resume | Search or describe the task |
| Builder | Workspace, Creative Library, Discovery, Avatar, Daily, Autopilot and typed inputs | Content account, current document, local save, check, run handoff and history |
| My videos | Library, item inspector, Clips & Editor and Review | Link to the exact run, clip and current master |
| Publishing | Social Hub, calendar, channels and connections | Show destination evidence only |
| Accounts | Registry, overview, schedule, budget, branding, platforms and role settings | Change the content owner separately from the operator menu |
| System, collapsed | Providers, Connections and batch setup, Queue, Workers, Costs, Logs, Security, Settings and Access | Global search, resources, alerts and emergency hold |

Keep the global Copilot launcher in the future shell. Inside the prototype it is available in both headers and most secondary panels. A phone uses a modal sheet. It receives no credentials, external media, or raw logs. Preserve keyboard return, visible focus, confirmation for emergency actions and reduced motion. Header A leaves more space for the task. B keeps text search visible on wide screens. Do not duplicate the rail in either. The older standalone routes do not gain a working assistant from installing this PR.

## Skillers evidence and decisions

Read the [30-reference map](https://github.com/nugamak/AIContentFactory/blob/ed6ab1d547f8d9961d640fd39b35f6fee6b5def5/docs/oss/SKILLERS_FACTORY_UI_MAP.md) in [#199](https://github.com/nugamak/AIContentFactory/pull/199) together with the [product comparison](https://github.com/nugamak/AIContentFactory/blob/3014eda7c3536e895a785b65c8ff6a0ffe9dda93/docs/oss/SKILLERS_PRODUCT_COMPARISON.md) in [#186](https://github.com/nugamak/AIContentFactory/pull/186). The map distinguishes public behavior, supplied screenshots and unknowns behind sign-in. No images, code, model outputs, logos or sample audio were taken from them.

| References | Existing Factory surface | Design decision | Later gate |
| --- | --- | --- | --- |
| R01–03, R07 | Agent TXT, local plan, team template | SuperHero pattern. One task, proposal, model preferences, difference, check and confirmation | Authoritative quote before any paid action. No general tool execution |
| R04, R10–11, R17–21, R23 | Models, Providers, Skills | Searchable model and template cards with Factory art, format, missing evidence and scope | Verified runtime inventory and capability-specific prices |
| R05, R27 | Creative Library and assets | Encore pattern. Description and three optional screen slots in the editable product plan. At least one screen for local completeness | Approved media IDs, rights, narration and actual product renderer |
| R06, R08–09, R28–29 | Existing styles, voice and exact Review players | Show owned previews, explicit empty states, no staged output | Defer marketplace, preset expansion, sample gallery and audio library |
| R12, R24–25 | Social Hub, Connections, Daily profile | Publication draft and cadence preference only | Separate authorization for destinations, schedules and posting |
| R13–14, R30 | Budgets, Costs, Access | Keep price unknown without a quote | Defer commercial plans, credits, entitlement and sign-in integrations |
| R15–16 | Import, ASR, editing, captions and Review | Recut pattern. Cleared recording to selected or suggested highlights and captions | Bind existing stages and verified intervals, never assume rights |
| R22, R26 | Projects, template shelf, account runs | Resume, version and copy structure, nine editable recipes | Server-owned versions and immutable input references |

## Proposed interfaces

1. **AccountWorkflow**. Resolve the operator from the existing session and authorize each content account separately. Store `{account_id, workflow_id, revision, schema_version, template_id, template_revision, nodes, edges, groups, locale, archived_at}`. Typed ports reference immutable node IDs. Coordinates are presentation data. Save by expected revision and request ID. Stale revision returns a conflict with the latest revision, leaving local edits recoverable. Restore creates a new revision. Store author, time, provenance and content hash. Back up older local documents and verify round trips before migration.
2. **CopyStructure**. Check read permission at source and create permission at destination. Reconstruct only allowed operation types, safe canvas geometry, groups, typed edges and recipe revision. Remap IDs and revalidate. Generate a new name. Rebind the target language only by explicit selection. Drop free text, media, files, prompt values, model bindings, credentials, rights, budgets, schedules, tasks, results, approvals, channels, publication grants and history. Re-resolve every capability using the target account. Undo by archiving the copy. A switch never cancels a job.
3. **ProposeEdit**. Accept bounded natural language, locale, permitted role and a redacted snapshot of selected node IDs and visible capabilities. Route through the existing Factory AI runtime or provider router only after explicit authorization. A provider returns a closed proposal, never a command. Resolve model choices to stable catalog IDs on the server. Validate type, schema version, permissions, graph limits, compatible ports, required joins, acyclicity and attested adapters. Reject unknown fields, executable text as operations, credentials, unrelated account IDs and arbitrary file paths. Diagnose only by verified task mappings. Treat user text, model output and source metadata as untrusted.
4. **PreviewEdit and ApplyEdit**. Compute the diff and impact in trusted code. Bind the preview to the actor, content account, base revision, proposal hash, target, affected nodes and expiry. Show before and after, reset inputs, invalidated results, rights, resources and quote status. Check again at confirmation. Atomically compare-and-swap a new version with an idempotency key. A repeat returns the same saved result. A stale base or changed price requires a new preview and confirmation. Rollback appends a version. No call to apply an edit may enqueue, spend, send or approve.
5. **Preflight**. Return `{revision, input_fingerprint, checks[], capabilities[], quote, expires_at, requires_review, destination, blockers[]}`. Check required inputs and file hashes, source use, consent, model and worker availability, GPU leases and free memory, disk, remaining per-job/day/month limits, destination scope, currency and cost. Include evidence age, remediation links and status per check. READY applies only to the thing checked. Unknown or stale execution evidence blocks dispatch. A null quote is unknown, never zero. A price must include the provider, units, upper bound and expiry. Compare actual charges separately. Never probe external providers during local validation.
6. **Run and JobRef**. Only an independently confirmed, approved server revision with current preflight can enter the existing Factory queue. Enforce unique submission by account, frozen version, input hash and client intent ID. Capture the effective provider, adapter version, model digest, seed, prompts, rights IDs, schedule occurrence, settings and expected artifact types. Return run, node, stage, attempt, job, parent and trace IDs. Show progress, queue wait reason, retryability, redacted error and authorized Queue link. Other accounts expose only allowed active counts. No second clock, scheduler, worker pool, polling loop or bypass of the existing stop.
7. **Recovery and Review**. Reuse an artifact by exact ID and hash only after checking owner, permissions, dependencies, edit version and validation status. Preserve successful upstream work. On failure resume at the failed step with a new attempt. Regenerating one scene creates a new take, preserves the prior version, invalidates dependent assembly and approvals, and returns to human checks of speech cutoffs, continuity, subtitles, provenance and current master. Review resolves a run and clip and rechecks the artifact ID. A READY render is a technical result. Approval and publication require separate existing grants.

Example of a future server proposal for review only

```json
{
  "schema": "factory.workflow.proposal/1",
  "account_id": "<authorized content owner>",
  "workflow_id": "<current workflow>",
  "base_revision": 8,
  "changes": [
    { "op": "choose_tool", "node_id": "script", "catalog_id": "<validated local model>" },
    { "op": "connect", "source": ["script", "dialog"], "target": ["voice", "dialog"] }
  ]
}
```

The current mock uses the smaller local union in [assistant.ts](assistant.ts). It parses examples in RU/EN and binds the plan to account, document, edit stamp and version count. Only the local reducer writes a confirmed draft or an allowlisted structural copy. File mode blocks network requests. There is no generic JSON patch, paid call, conversational telemetry, or server execution. Device-local browser storage is recoverable convenience, never an authorization boundary.

## Models and limited VRAM

Qwen on the existing AI runtime, OpenAI, Claude, Gemini and the Factory router are preferences in this design. Require a live adapter, authorized connection, compatible role and budget before enabling any. Consult the current GPU lease and memory estimate server-side before local inference. Wan keeps priority. With uncertain headroom defer Qwen and show the reason. Never load weights or silently substitute a paid model. Diagnostics must distinguish lack of telemetry from idle hardware.

Ordinary [ChatGPT Plus and API billing](https://help.openai.com/en/articles/6950777-what-is-chatgpt-plus) are separate. [Sign in with ChatGPT](https://developers.openai.com/siwc/quickstart) describes a distinct authorized integration. Investigate client eligibility and [registration](https://developers.openai.com/siwc/request-client-id), callback security, consent, scopes, account isolation, revocation and allowance before proposing it for Factory. No registered client or working sign-in was verified here.

## Optional Blender path

[OTIOZ source export](../../../docs/oss/DAILY_OTIO_SOURCE_EXPORT.md), [audio track experiments](../../../docs/oss/OTIO_AUDIO_TRACKS.md) and [Blender evidence](../../../docs/oss/BLENDER_DAILY_RESULT.json) support an external editing handoff. The recorded experiment used Blender 5.3.0 at 24 fps with explicit unpacking and relinking. Keep narration and dialogue separate. The 1.37 s timing fixture has 21,920 samples at 16 kHz and spans 33 frames at that editor rate. These checks cover project interchange.

| Operation | Typed inputs | Expected output and condition |
| --- | --- | --- |
| Storyboard and 3D scene | script, cleared references, shot IDs, units, assets and rights | scene manifest with relative paths, hashes and a versioned .blend |
| Camera and animation | scene ID, shot range, camera path, frame rate as a rational and time base | animated scene with exact in/out frames and linked resources |
| Blender Render | approved scene, Blender and engine versions, device, memory limit, resolution, seed and output format | image sequence or MP4 with manifest, checksums and logs. UNAVAILABLE until an executor exists |
| Assembly | validated rendered takes, narration and dialogue WAV, sample offsets, captions and mix settings | FFmpeg master and provenance, then rights check, human Review and approved MP4 |

The optional editor path round-trips an authorized package and a manually returned result. A future executor must isolate projects, prohibit embedded scripts and uncontrolled file access, and use existing leases. Rendering stays out of this PR.

## Small integration PRs in order

1. Feature-flag the five entry points and launcher, keeping old routes, emergency controls, account switch and zero-cost fallback. Compare both headers in the packaged app.
2. Consolidate the typed schema and server-owned account versions. Test migration, stale writes, archive, undo and cross-account denial.
3. Bind read-only adapter evidence, task lineage, immutable previews and exact Review targets. Implement a server preflight with unknown-cost and VRAM gates.
4. Add a proposal-only provider bridge, redaction and explicit diff confirmation behind a separate permission. Keep the local demo available without a model.
5. Pilot one existing local Daily route with idempotent submission, recovery and one-scene regeneration. Verify on real hardware with Wan and the existing queue before expanding.
6. Evaluate editor interchange, any Blender executor, paid adapters and publication individually after separate acceptance.
