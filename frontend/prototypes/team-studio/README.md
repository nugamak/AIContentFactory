# Workflow Studio – team template and header comparison

[Issue #280](https://github.com/nugamak/AIContentFactory/issues/280) · [Navigation inventory and prior UX research](../../../docs/WORKFLOW_STUDIO.md)

This design study is isolated from the installed application. The same PR retains its existing opt-in route. No route imports this folder. Use the existing frontend dependencies, then run these commands from `frontend/prototypes/team-studio`.

```sh
node ../../node_modules/typescript/bin/tsc -p tsconfig.json
node --experimental-strip-types --test graph.test.mjs
node build.mjs
node smoke.mjs
```

Open `out/Team-Studio.html` in a browser. The smoke check uses an installed Playwright Chromium browser. Set `STUDIO_BROWSER=msedge` to choose Edge. The document includes local fonts and third-party notices. Its CSP blocks network connections. Files in `out` are disposable. No credentials, real clips or production data are required. The user menu switches between headers A and B and between RU and EN. Use the two-letter content language next to the account to distinguish content preferences from UI language.

## What to try

1. Choose Gaming, then AI content team. Provide a brief, a source basis and a reference for the owner's inspection. Open Scriptwriter and add three scene actions. The sample text belongs to this local plan. Never enter credentials.
2. Select Video generator, choose a Wan profile and inspect its requirements. Switch to Professional. Move nodes, change the dialogue source from Script to Hook, detach the input and reconnect compatible ports. The inspector provides keyboard controls for the same connections.
3. Save a version. Run the preflight with and without a required connection. Inspect the dry-run checks, then restore a version. A valid plan allows a text export for the stock Agent template. Local checks never start a job. A working stock Agent still requires a separate handoff.
4. Copy the structure into Food. Confirm that choices, free text, media, rights, credentials, approvals, schedules, versions and grants are absent. Return to Gaming to verify the original draft. A storage error disables context changes and offers a local backup.
5. Use Home to try the other templates. The idea, licensed source, custom board and optional externally rendered 3D plan use the existing Workflow Studio component, graph factory and storage. The new branching template has a separate local schema to protect previous drafts. A production rollout needs a migration to one versioned graph contract.
6. In the isolated QA instance only, choose a saved render under Test node → Master check. Explicit reuse requires a current edit, a READY technical check and unblocked rights. Verify browser decoding, inspect provenance and open the exact run and clip in the stock Review. Select Current master there. Neither decoding nor the checklist grants approval.

## Acceptance boundaries

| Area | Evidence and remaining work |
| --- | --- |
| Navigation | Five destinations and System. Ctrl/Cmd K searches roles, tools, jobs and clips. Existing editors and deep links remain authoritative. No change to the glass sidebar in #272 or landing in #269. |
| One team graph | Ten roles map to twelve nodes, including voice and rights. Simple and Professional share one document. Team connections are typed, with alternate dialogue input, parallel voice and footage paths, and mandatory joins. General condition programming remains outside this prototype. No animated execution edges without a run association. |
| Account | Local documents are keyed by account ID. The UI shows saved state, history, available provider information, schedule and other accounts' active counts when readable. Local storage does not provide authorization or server persistence. |
| Dry run | Checks graph cycles, socket compatibility, required links and author fields. Reads routing, gateway, worker, disk, free VRAM and budget evidence where available. Unknown execution cost stays unknown. No credit, model or resource reservation. File provenance, weight inventory and sufficient memory must be revalidated by Factory before execution. |
| Evidence | DEMO is the design context. READY describes the specified individual check. NEEDS_SETUP prevents assuming execution availability. UNAVAILABLE covers missing services. The manager reads account jobs and the analyst aggregates their actual states. No invented social metrics. History separates local checks from server jobs. |
| Quality and safety | The author checks speech boundaries, frame continuity, rights and the current master. Review and destination restrictions stay in Factory. Publishing remains disabled here. No credentials, weight download, schedule changes, AI inference or approvals. |
| Lab | The standalone file has no live access. A separate local Windows test fixture supplied the same-origin marker and constrained every write to the isolated, explicitly confirmed emergency hold with no cancellation. No harness, nonce or user media ships here. Do not mount the prototype against production. |
| Rollout | Assess the layout, then consolidate the schema under a feature flag. Bind immutable account-scoped versions to the existing queue and exact artifacts. Demonstrate a newly executed local chain through Review before enabling any execution. External APIs and publishing require separate acceptance. |

### UX references and verification

The seven owner-supplied AI Company OS examples informed the role → task → output hierarchy. The supplied Lucent Dashboard reference informed compact circular controls, separation of content account and operator, and resource visibility. Only design principles were used. No office illustration, outside logo, example metrics, or third-party screenshot is redistributed. Factory artwork, tokens and already installed dependencies are reused.

The Windows lab compared both headers with folded and expanded navigation at 1440, 1024 and 390 CSS pixels. A uses 82, 82 and 116 px with folded navigation. B uses 128, 128 and 168 px. At 390 px, A shows three complete roles and B shows two. Prefer A by default and retain B for a permanently visible search field. Additional layout checks covered 320 and 768 px. These were browser checks on Windows, with simulated viewport widths.

For the private acceptance recording, Gaming RU used a saved, explicitly identified 1080 × 1920 MP4. The player in stock Review requested the same artifact ID. The Wan selection was a plan only. The 50-node stress fixture repeated the actual React Flow node renderer for four team graphs and two more nodes, with 49 edges. A short playback sample lost 1 of 214 frames at idle and 0 of 218 frames with background NVDEC/NVENC on an RTX 3060 Laptop. These samples cover video-codec activity only. Test again with real generation and longer sessions before production.
