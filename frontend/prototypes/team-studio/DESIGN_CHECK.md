# Design review against #280

Scope is the isolated study in [#279](https://github.com/nugamak/AIContentFactory/pull/279) at 49008c3 and its [Director extension](https://github.com/nugamak/AIContentFactory/pull/283) at 88c5dac. The checked main was e989167. [#280](https://github.com/nugamak/AIContentFactory/issues/280) takes precedence. [Route inventory](../../../docs/WORKFLOW_STUDIO.md#existing-screens-and-migration-map) and [approval boundaries](COPILOT_CONTRACTS.md) still apply. The actual shell, Daily, providers, queue, render, publication and landing stay independent.

## Gap analysis before changes

| Priority and status | Evidence | Decision and verification |
| --- | --- | --- |
| P0 REAL | [Shell routes](../../src/App.tsx), [Agent](../../src/workspace/Agent.tsx), [Creative Library](../../src/creative/CreativeLibrary.tsx), [account context](../../src/layout/AccountContext.tsx), Daily, Review | KEEP. Stable URL and operator identity, exact revision and artifact, local stop policy. Verify same-account links with Windows QA data. |
| P0 DEMO | graph.ts, Canvas.tsx, Shell.tsx, assistant.ts, Checks.tsx | KEEP both views of the same graph, typed ports, nine recipes, draft per account, shape-only copy, stale revision, diff, confirm and Undo. Keep offline checks distinct from server validation. Test with smoke.mjs, graph and assistant suites. |
| P0 IMPROVE | Catalog.tsx and Copilot.tsx had separate text fields, only the model wish list and no shared preview | ADAPT a single composer. Preview locally, scope by account and document, clear temporary files on context change, cancel in-flight reads. Test failure, cancellation, blocked inputs, keyboard and context changes. |
| P1 IMPROVE | data.ts already reads queue, review, status and telemetry in the opt-in lab. Home lacks actionable status. | ADAPT one compact summary. Only known scope, price and measured duration. Open existing surfaces. No sample numbers offline. |
| P1 IMPROVE | Home illustration and AI button | ADAPT optional original Orbit shortcuts using lightweight drawing and explicit interaction. Preserve the still fallback, reduced motion and keyboard operation. Compare MP4 playback and a 50-node fixture. |
| P0 DEMO | #283 DirectorStudy.tsx, director.ts, QwenProposal.tsx, DirectorControls.tsx | KEEP the separate three-shot study and existing proposal schema. Confirm locally. No synthetic render. Verify cross-branch compatibility privately. |
| P1 IMPROVE | CreativeLibrary.tsx filters name, ID and current text. It omits detail fields. Compiler resolves light cues before the preset. | ADAPT search terms and effective shot diff in a future integration. The independent [Director review](#direction-and-reference-rights) is retained. No production edits. |
| P0 DEFER | Job.pipeline_id and pipeline_step identify queue work. Neither identifies a versioned edge in this local draft. | DEFER [Ballmac Animated Beam](https://ui.ballmac.com/components/animated-beam). Keep edges still until the server supplies a matching account, workflow revision, run, edge and attempt. Never infer progress from unrelated jobs. |
| P0 DEFER | No verified Copilot invoke contract, research tool, durable graph executor or automatic Blender renderer | Offer only actual capabilities. No microphone, paid calls, web research, real scheduling or execution through chat. Keep Blender and OTIOZ manual. |
| P2 SKIP | Separate landing #269, Glass Sidebar #272, prior dashboard designs | Keep the glass rail. Skip Liquid Glass V2, remote agents, WebGL, particle fields, pricing and geography. Keep landing studies separate. |

## Direction and reference rights

Use lighting, composition, camera moves, palette and contrast from the [existing catalog](../../../factory/backend/creative/catalog.json). The current search misses “Gold and black” and one of two styles with handheld motion. Keep mood as the author's intention. Avoid converting mood to an actor's emotion automatically. In the 3 × 5 s Mira example a new camera or style changed only the second prompt. A lamp cue overrode a replacement light card without warning. Compare compiled prompts before a user confirms a scene change. A cue conflict should point to the earlier scene. Do not clear the author's settings implicitly.

Use the current storyboard for small selections. If repeated selection becomes a real problem, save references to cleared cards scoped to the account and project. A planning collection must never populate character inputs implicitly. In the [compiler](../../../factory/backend/creative/compiler.py#L73-L80), an absent binding list selects all eligible references. An explicit empty list selects none. Keep rights, source evidence, allowed purpose, saved character revision and Review independent.

[ShotDeck](https://community.shotdeck.com/introducing-the-all-new-shotdeck/) suggests precise search. Respect its [terms](https://api.shotdeck.com/welcome/terms) and [image guidance](https://help.shotdeck.com/content/how-can-i-use-the-images-on-shotdeck/). [Eyecandy](https://eyecannndy.com/) suggests short explanations of visual techniques. [Film Vibes](https://filmvibes.io/) specifies non-commercial reference and educational use. [Cosmos](https://www.cosmos.so/) informs private selection. [Ads of the World](https://www.adsoftheworld.com/about) suggests grouping by brief. No harvesting, redistribution, embedding, indexing or model input.

## Reuse boundaries

- [Skillers research](https://github.com/nugamak/AIContentFactory/pull/199) and [comparison](https://github.com/nugamak/AIContentFactory/pull/186). Privately reviewed R01–30 against the prior mapping. Keep one task, templates, editable projects, model capabilities, licensed Recut and existing Social/Daily links. Encore is a product plan only. Skip payment, credit, MCP and entitlement claims.
- Nod approvals, source-aware preferences and reviewed procedures stay server proposals. Freefall preview, Write.md scoped edits and OpenSkydive conflict handling use the existing bounded preview and revision checks. No external runtime, CrossDesk or silent learning. The earlier partial consultations were design input, not a visual certification.
- Glassy Dashboard informs the operational summary. No accounting projection or unverified production totals. Skip Cobalt runtime, Liquid Metal, Reflect, Reliefwave, Particle Drift, Mesh Text, Glowing Particles, Vortex, Lava, COBE, Vitra, Juice and continuous Neon Border. Keep Wave Arcs, Tactile and carousel studies separate from Studio.
- Roadmap for the primary integrator only. Verify official Hugging Face origin, license, runtime format, size, VRAM and pinned checksum before any explicitly authorized download and activation. HackLocal, Pirate Face and Sentinel7/h3 confer no installation authority.

## Local acceptance after the changes

This update changes only the standalone study. The installed route still presents the earlier experiment. The static export has no network access. The read-only Windows exercise served the study beside the isolated #272 application with a copy of the QA data and no workers. The two surfaces opened the same manually selected existing 1080 × 1920 artifact in Review. No new episode, approval or delivery was produced.

- Frontend and study type checks and builds passed. The frontend had 14 passing unit tests and seven existing route tests. The standalone study had 52 passing unit tests, 20 offline layouts, and eight Composer cases per browser. The private combination with #283 passed 60 tests including the base suite and six Director walkthroughs. No changes were made to #283.
- Headless Windows Edge 159 and Chrome 158 each checked 40 layouts across both UI languages, both headers, both navigation states and widths 320, 390, 768, 1024 and 1440. No document overflow or overlapping header controls was observed. Prefer A. Two first-row recipes fit at 320 × 756 and four at 1440 × 900. Keyboard-only editing, attachment removal, visible focus, Undo, account change, cancellation, provider failure, failed persistence and stale sessions were exercised. The QA catalog returned seven text entries and no eligible chat model. Exercise the local parser in DEMO only.
- An isolated rendering fixture repeated the node component up to 50 cards and 49 edges beside the same MP4. Two approximately 10-second samples per browser and revision ran in opposite orders. Edge dropped 4 of 618 frames at the prior head and 0 of 605 after. Chrome dropped 0 of 606 before and 0 of 611 after. Median system GPU use was 10% in both Edge samples combined per revision and 9% to 11.5% in Chrome. Renderer main-thread time stayed near 0.29% in Edge and 0.20% in Chrome. These brief device-wide measurements do not establish a performance gain.
- Background NVDEC/NVENC transcoding in Edge produced 0 of 303 drops in the new study. No animation remained active on the idle board or home screen. A simulated busy GPU job on another account prevented Orbit motion. No Wan inference ran. Repeat under an actual production lease before rollout.

The next decision belongs to the integrator. Require a server-owned revision and account permissions, explicit resource and price checks, idempotent job admission and artifact reuse, a compiled ShotPlan diff, and a production-package trial behind a feature flag. Existing [contracts](COPILOT_CONTRACTS.md) cover the proposed handoff.

### Follow-up on video during interaction

The preceding samples used a stationary viewport. Six drags during playback exposed a separate bottleneck even with more than 5 GiB free on the RTX. The renderer on this Windows laptop was Intel UHD via ANGLE/D3D11 in both browsers. NVIDIA telemetry reflects the discrete GPU across applications, not the browser graphics cost.

Hint only the single React Flow viewport for compositing while the canvas is active or hovered with a pointing device. Restore the default when the pointer leaves. No persistent layer per node, motion loop, graph mutation or new dependency. The smoke check verifies the hint and its release.

| Browser | Previous study 49008c3 | Composer 5885a76 | Interaction fix, two repeats |
| --- | --- | --- | --- |
| Edge | 78 / 401 dropped | 76 / 389 dropped | 8 / 661 dropped, 29.65 displayed fps |
| Chrome | 88 / 395 dropped | 82 / 387 dropped | 8 / 626 dropped, 29.70 displayed fps |

Identical scripted pointer paths finished faster, so denominators differ. This is a playback improvement with residual drops, not a CPU optimization. Main-thread task time as a fraction of the window changed from 9.76% to 12.97% in Edge and 9.82% to 11.38% in Chrome versus the Composer commit. Recheck under real editing and model load before enabling by default.
