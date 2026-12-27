# Living 3D guide

## Installed Home

On the standard dashboard, turn on **Copilot robot** in **Start production**. This per-browser setting (`aicf.home.robot`) defaults to off. The button opens the displayed account's existing Factory Agent in Workspace. With no account it opens Accounts. Neither action submits a task. Control Center and editor routes do not mount the guide.

The runtime and reservation reader are shared in `frontend/src/guide`. The app imports the 3D renderer only when the guide is enabled, visible and allowed by the GPU and motion checks. Three.js 0.180.0 is pinned locally. Its MIT notice ships as `three.LICENSE.txt`. A failed import or WebGL context leaves a usable SVG shortcut until remount. Keyboard, reservation, motion and fallback checks are in `frontend/e2e/home-guide.spec.ts`.

## Offline study

Team Studio remains a separate demonstration. The default `node build.mjs` uses an empty renderer slot. The optional living build resolves the pinned package in frontend/node_modules or a local 0.180.0 directory specified by KD_THREE_ROOT. Only the study includes gesture controls and the simulated load switch. Its Copilot and mock job controls are not imported by the dashboard.

Run from `frontend/prototypes/team-studio` after the normal frontend setup.

```powershell
node --experimental-strip-types --test guideEvent.test.mjs living/motion.test.mjs
node build.mjs --living
$env:STUDIO_BROWSER = "msedge"
node living/smoke.mjs
$env:STUDIO_BROWSER = "chrome"
node living/smoke.mjs
```

Open `out/Living.html?view=home&robot=demo` locally. Enable Orbit if it was previously hidden. The DEMO strip replays one gesture, enlarges the same canvas or changes camera-relative orientation. Choose Showcase to test the full turn. The busy switch tests the static fallback. Job reactions here are demonstrations. The document's CSP blocks connections. The button in the study opens its existing Copilot panel. Try `robot=on` to check the conservative fallback with no telemetry.

## Ownership and behavior

The optional live guide reads `GET /api/workers?gpu_only=true` every 250 ms after the previous
read finishes, only while Orbit is visible, in view, motion-enabled and, in the study, outside a modal.
The dashboard shares its existing recent jobs query with the guide. The snapshot is specific
to the current installation. It contains only the configured lock name, its state (no row
before first use), and a reservation flag. This flag covers GPU leases across accounts and
unresolved local ComfyUI submissions, even if a worker has left. It never grants permission
to start work. No process enumeration, prompt, PID or job ID is needed for this read.

An active reservation, LOCKED, RECOVERING, STALE, unknown data or a timeout keeps the SVG.
Before resuming, check telemetry and confirm the registry again in case a new lease started.
The worker's own cooldown still applies. Polling does not guarantee synchronous notification
or observation of a lease shorter than a poll. Offline demos do not subscribe.
Run `node --experimental-strip-types --test reservation.test.mjs` and the workers tests in
`tests/test_api.py` to exercise this contract.

The SVG stays mounted. The first successful WebGL draw marks its canvas ready.
CSS restores the SVG on removal of that canvas, without waiting for passive
effect cleanup. The browser smoke check samples DOM mutations during handoffs.
These observations cannot certify physical display timing.

- Orbit controls visibility, the dialog, OS motion preference and the existing GPU guard. Robot handles freshness and account-scoped job transitions. Switching accounts remounts the whole guide to forget in-progress cues. A single observed running attempt may yield one success or failure signal. No signal grants permission to run anything.
- Only the local study supplies gesture controls. Enter, Space, taps and actual clicks use the original button handler. Demo control clicks stay within the strip. Off retains the button. Economy, reduced motion, missing resources and WebGL loss keep the original static SVG. A lost context stays disabled until remount.
- The director owns a single one-shot lane, gaze, bounded frame requests and the next idle wake-up. Input and task changes interrupt the current clip. Local typing, drags, foreground media and modal decisions suppress gestures. No elapsed time or pending gesture is replayed after suspension. No LLM is involved.
- Balanced caps the buffer at 480 px wide and DPR 1.5. Showcase caps it at 960 px and DPR 2. Both target at most 30 animated frames per second. A resize or pose inspection can request a separate still. Fallback, unmount and loss dispose geometry, materials, maps, the renderer and listeners. The smoke check retains the previous context long enough to verify actual context loss.
- The shell, visor, articulated fingers and shoulder, elbow and wrist pivots extend the existing local Motion-lab spatial study. One set of geometry supplies all views. The KD badge uses the existing KadrMark image. Material capture textures are generated locally at 256 px and the two badges at 160 × 112. No screen effects, asset downloads or HDR map.

## Research and attribution

The optional artifact embeds Three.js and its MIT notice and emits `Living-notices.txt`. No example characters, code or third-party models are distributed. Design references informed the following decisions.

- [Metal](https://github.com/MengTo/Skills/tree/main/agent-skills/3d/3d-metal-material), [turnaround](https://github.com/MengTo/Skills/tree/main/agent-skills/game-development/character-turnaround-sheet), [hands](https://github.com/MengTo/Skills/tree/main/agent-skills/procedural-film/animate-human-and-robot-hands) and [rig](https://github.com/MengTo/Skills/tree/main/agent-skills/game-development/character-rig) informed the material separation, four fixed views and rigid joints.
- [Three.js RobotExpressive](https://threejs.org/examples/webgl_animation_skinning_morph.html) and [AnimationAction](https://threejs.org/docs/pages/AnimationAction.html) informed release and return timing. This small procedural rig uses explicit rotations.
- [BrandBot](https://github.com/Aidan945/brandbot) and [BoopFace](https://github.com/CX-ArtLab/BoopFace) informed gaze and separate eye timing. [Jelly Baby](https://github.com/scottstts/Jelly-Baby) was a motion reference only. No GPL code was imported.

## Acceptance boundary

Run the browser checks against the optional build. A visibility event and WebGL startup failure are injected. Offscreen movement and explicit context loss use browser APIs. Mobile sizes are touch emulation. The offline harness cannot certify an installed Factory.exe, production resource telemetry, physical phone behavior or concurrent GPU inference. Before enabling the guide outside the lab, verify those boundaries with the main integrator on a pinned build.
