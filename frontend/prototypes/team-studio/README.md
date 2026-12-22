# Workflow Studio, template library and Factory AI Copilot

[Optional Living 3D Copilot study, controls and tests](living/README.md)

[Design scope and decisions](./DESIGN_CHECK.md) · [Issue #280](https://github.com/nugamak/AIContentFactory/issues/280) · [Navigation inventory and prior UX research](../../../docs/WORKFLOW_STUDIO.md)

This design study is isolated from the installed application. The same PR retains its existing opt-in route. No route imports this folder. Use the existing frontend dependencies, then run these commands from `frontend/prototypes/team-studio`.

```sh
node ../../node_modules/typescript/bin/tsc -p tsconfig.json
node --experimental-strip-types --test graph.test.mjs assistant.test.mjs
node build.mjs
node smoke.mjs
```

Check the shared input, local attachment policy and provider filtering with `node --experimental-strip-types --test composer.test.mjs` and `node composer-smoke.mjs`. Attachments are memory-only previews. A provider catalog entry does not grant chat access. Use DEMO to edit a draft without calling any model.

Open `out/Team-Studio.html` in a browser. The smoke check uses an installed Playwright Chromium browser. Set `STUDIO_BROWSER=msedge` to choose Edge. The document includes local fonts and third-party notices. Its CSP blocks network connections. Files in `out` are disposable. No credentials, real clips or production data are required. The user menu switches between headers A and B and between RU and EN. Use the two-letter content language next to the account to distinguish content preferences from UI language.

## Acceptance entry

Open the generated file with a fresh browser profile. Home starts with four cards and a task field. All nine recipes open editable typed plans. The older opt-in route is still the earlier canvas. No shell, sidebar, landing, production provider or worker integration is included in this iteration. See [integration contracts, Skillers map, proposed APIs and rollout](COPILOT_CONTRACTS.md).

1. In Gaming RU choose Video from an idea. Add a brief and rights note. Switch between the same steps and graph. Use AI in the top bar. The explicitly labeled DEMO is a deterministic local interpreter with examples, no LLM.
2. Ask “Use Qwen for script, Gemini for frames, Wan 288 × 512 for video and Piper for voice”. Inspect before and after, check the proposal, then confirm. The editor records versions before and after the edit. Use the workflow menu to undo. A new task from Home creates a separate plan. A request to change a saved workflow from the editor displays the reset warning. A daily preference never changes the schedule.
3. Check workflow shows local structural findings and unmet requirements. Run opens manual handoff only. The optional Blender path is a plan for an external editor. No server preflight, quote, inference, or graph execution is implied. Files selected in the product plan keep only a name and a SHA-256 digest on device. Reattach the matching screen after reload.
4. Ask to copy the workflow to Food EN and change language. Review the destination, confirm and verify that the new project has no brief, evidence or chosen models. Return to Gaming to see the source. Diagnosis reports only authorized task evidence. The offline sample has no live jobs or media.

## Other paths

1. Choose Gaming, then AI content team. Provide a brief, a source basis and a reference for the owner's inspection. Open Scriptwriter and add three scene actions. The sample text belongs to this local plan. Never enter credentials.
2. Select Video generator, choose a Wan profile and inspect its requirements. Switch to Professional. Move nodes, change the dialogue source from Script to Hook, detach the input and reconnect compatible ports. The inspector provides keyboard controls for the same connections.
3. Save a version. Check the graph with and without a required connection. Inspect the local findings, then restore a version. The manual handoff on a complete script plan allows a text export for the stock Agent template. Local checks never start a job. A working stock Agent still requires a separate handoff.
4. Copy the structure into Food. Confirm that choices, free text, media, rights, credentials, approvals, schedules, versions and grants are absent. Return to Gaming to verify the original draft. A storage error disables context changes and offers a local backup.
5. Use Home to try the other templates. The idea, cleared source, product, voice, avatar, recut, external 3D, delivery and team plans share the same graph schema. The original custom board uses the existing Workflow Studio component and its own storage to protect previous drafts. A production rollout needs a migration to one versioned graph contract.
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

The previous team-only Windows lab at `9b86841` compared both headers with folded and expanded navigation at 1440, 1024 and 390 CSS pixels. A uses 82, 82 and 116 px with folded navigation. B uses 128, 128 and 168 px. At 390 px, A shows three complete roles and B shows two. Prefer A by default and retain B for a permanently visible search field. Additional layout checks covered 320 and 768 px. These were browser checks on Windows, with simulated viewport widths.

For the private acceptance recording, Gaming RU used a saved, explicitly identified 1080 × 1920 MP4. The player in stock Review requested the same artifact ID. The Wan selection was a plan only. The 50-node stress fixture repeated the actual React Flow node renderer for four team graphs and two more nodes, with 49 edges. A short playback sample lost 1 of 214 frames at idle and 0 of 218 frames with background NVDEC/NVENC on an RTX 3060 Laptop. These samples cover video-codec activity only. Test again with real generation and longer sessions before production.


### Earlier Copilot acceptance run at 49008c3

On Windows with Edge 159, both UI languages, both headers, folded and open Glass Sidebar or drawer, and widths 320, 390, 768, 1024 and 1440 produced 40 combinations without observed header control overlaps or horizontal document overflow. At 1440 / 1024 / 390 with folded navigation, A used 83 / 83 / 114 CSS px and B used 122 / 119 / 165. Prefer A. In the packaged test instance the stock navigation contained 23 links, versus five main choices and collapsed System in the study. These are scripted observations, with no user timing study.

Type checks and builds passed for both frontend and prototype. All 14 frontend and 45 prototype unit tests passed. Seven original route Playwright tests passed with fixtures. The offline smoke test covers 20 layout states plus draft and proposal flows. Additional private Windows checks verified all nine graphs, keyboard focus, reload, undo, missing providers, stale-tab protection and account copy. A saved 1080 × 1920 clip matched the exact stock Review artifact. The QA host used the isolated Windows package from the glass sidebar integration, a copied test database, no workers and same-origin reads. The prototype was served alongside that UI. This does not certify a newly packaged Beta19 installer or a new Daily run.

The rendering fixture repeated the current node renderer on a 50-node, 49-edge board. Edge reported 0 dropped of 215 frames with ordinary playback and 0 of 215 during concurrent NVDEC/NVENC transcoding. The 12-node control dropped 2 of 216 frames. Repeating in reverse order for 15.73 s per sample produced 0 of 470 and 0 of 471 drops, respectively, with no background transcode. No continuous animation was active. No Wan inference ran. Repeat under a real GPU lease and during a longer editing session before deciding on production performance.

## Canvas input check

After the build, run `node canvas-smoke.mjs` once with `STUDIO_BROWSER=msedge` and once with `STUDIO_BROWSER=chrome`. Drag empty space to pan, drag a node to move it, hold Space for the hand tool or to pan with a trackpad scroll. Wheel and pinch zoom around the pointer or gesture. Fit frames the current layout without resetting it. The check uses Playwright mouse input and Chromium touch emulation on the standalone page.

## Interaction study — ready videos, workflow and Copilot

Use the existing Accounts screen. A fine pointer highlights one card rim. No poster tint, hover video request, per-card listener or frame loop. Focus and playback keep their original handlers. The glint has a fixed light source because repeated pointer updates made the 100-account scroll test slower. Error, missing master, no results and unknown delivery retain their original copy and actions.

The shared Board stylesheet gives selection a static outline and hover one short reflection. The effect carries no job semantics. With [#347](https://github.com/nugamak/AIContentFactory/pull/347) at `f7c87dfc`, runtime signals still come from the existing observation of §M. The hover effect respects the board's motion budget, including static, small-scale and hidden modes. Selection, hover and drag do not create executions. No extra node polling. Paused and arbitrary graph states remain demonstration cases outside the bound contract.

### Team Studio only

The existing Orbit remains the default. This study reuses the robot geometry from [#311](https://github.com/nugamak/AIContentFactory/pull/311) commit `54a32df9`. Do not reapply that older Orbit patch when combining branches. No import from the packaged application.

From this directory, build as above and run `node guide-smoke.mjs` with `STUDIO_BROWSER=msedge`, then open `out/Team-Studio.html?view=home&robot=demo`. Test Copilot and Models by pointer and keyboard. The guide opens the same conversation. Offline gestures have no queue events. The optional local study with `robot=on` requires recent telemetry and a free GPU for motion. Hidden tabs, dialogs, reduced motion and offscreen placement suspend motion. The guide is confined to Home, away from board dragging. It never submits, approves or invokes a provider. Only an observed job transitioning from running to a terminal state in the same account and attempt can trigger a finish or failure gesture. Try `node --experimental-strip-types --test guideEvent.test.mjs`.

### Reference decisions

Reviewed the [MengTo/Skills instructions](https://github.com/MengTo/Skills) and [repository MIT notice](https://github.com/MengTo/Skills/blob/main/LICENSE). Used gradient-border-flashlight and shade-glass-button-press for bounded rim and press ideas, add-mouse-driven-orbit for gaze, project-scan-ui for a single pass, and optimize-web-animations for measurement. No imported code, example assets, packages, shaders, remote instructions or new runtime. The 3D landing tour remains separate.
