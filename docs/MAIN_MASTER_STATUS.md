# KadrDeck main integration log

## 2026-12-21 · Reconciliation and first executable connection

The shipping baseline is [main 8cd4adaa](https://github.com/nugamak/AIContentFactory/commit/8cd4adaa30a3e4d5923a530bd48417f342657154) with [CI 581](https://github.com/nugamak/AIContentFactory/actions/runs/50032823767).
The development baseline is [#315](https://github.com/nugamak/AIContentFactory/pull/315)
at `c3eb4438383f0a086fcbcf40ba1512896c8a8ade` (tree `1fb8ad826f61c123f59e0b3c9e11fe1e92967ef6`).
It already contains the story and assembly work. The previous installed retake
check was on 885e4346. Later changes on #315 were test-only. Preserve that
package and all historical masters. The separate cut experiment b585e411
is deferred, without installed acceptance.

### Ownership and dependency order

- Main owns backend contracts, integration and release verification. [Contract H](WORKFLOW_CONTRACT.md#h-saved-daily-edition-and-a-replaceable-local-finalizer)
  is the handoff for OSS and design. No second editor, queue, scheduler or account store.
- OSS owns [qualification](oss/AUTONOMOUS_STATE.md) and [backlog](oss/AUTONOMOUS_OSS_BACKLOG.md).
  Accept evidence per adapter. Source review, standalone runs, installed integration
  and owner decisions are different results. #286 supplies evidence, #289 precedes
  #296 and #298. Check the original prompt, freezes and both slots on the same candidate.
- Design owns the shell and Studio. Keep #299 separate until a combined run with the
  disk fixture fix (9d79f5e). Its Windows Discovery failure was DISK_CRITICAL,
  Ubuntu and Web passed. #311 must bind saved revisions before it can claim execution.
- Reconcile #291 with #293 loopback tests and #274 → #302 Review. Offer checks
  cannot approve a master. Leave #267 for listening and #269 for visual acceptance.
  Conflicts are for integration branches. Do not edit contributor branches.
- Integrate in dependency order after checking reviews, exact combined checkout
  on all three hosted jobs and installed acceptance where applicable. A clean
  merge calculation or a green branch alone does not qualify a new combination.

### Product sequence

| Area | Keep | Gap and next check |
| --- | --- | --- |
| Connections | ProviderRegistry, settings, existing credentials and Daily probes | First trusted local FFmpeg bindings below. Extend with explicit per-account policies and adapter tests before external API or MCP. Unknown cost blocks execution. |
| Workflows | CreativeVersion, Daily template and story binding, frozen packet, CPU/GPU queue and take cache | Pin input, cost, port and executable identity. Prove save, switch, restart, exact download and rights failure. No arbitrary canvas execution. |
| Accounts | ContentAccount, separate destinations, account limits, kill switch, slots, supervisor | Show live state for several profiles and exercise 10/40/100 offline. Confirm fairness, failures, retries and DST separately from posting. |
| Pipelines | Discovery, ingest, ASR, Shorts, owned Daily, FFmpeg and Review | Qualify editable recipes with one allowed source at a time. Start with Daily and Shorts. News sources and ad material require provenance and expiry checks. |
| Distribution | Social Hub schedules, receipts, budgets, decision bound to exact bytes | Mock routing only. Preserve WHOLE_PUBLICATION_UNAVAILABLE. Official accounts, scopes, quotas, consent, reconciliation and owner permission remain gates. |
| Release | Loopback guards, local setup and backups | Test a separate installed profile. App and host stay on, stage choices repeat after restart. No clean-machine, Windows autostart, public release or revenue claim. |

### Execution map for the first candidate

~~~text
ContentAccount ─ scoped ProviderRegistry → factory.tools/1 → Daily saved edition
                                      ↓ explicit save
Creative Library ← daily_export version + packet, source and capability SHA
                                      ↓ explicit run + zero external budget
Daily CPU lease → verify source and grants → TakeCache → FFmpeg → verified bytes
                                      ↓ separate handoff
EditDocument → Review render → exact download   |   no approval or delivery
~~~

| Contract | Implementation | Acceptance |
| --- | --- | --- |
| Local trusted tools | [registry](../factory/backend/ai/registry.py), [connections](../factory/backend/services/connection_tools.py) | [Scope, changed builds and prices](../tests/test_edit_workflow.py). No executable path, endpoint or key in client input. |
| Saved execution | [form](../frontend/src/pages/DailyEditWorkflow.tsx), [API](../factory/backend/api/routes/social_daily.py), [binding](../factory/backend/services/edit_workflow.py) | [Browser fixtures](../frontend/e2e/daily-edit-workflow.spec.ts), then installed FFmpeg on a copy of an authorized edit. Switch 96 → 128, replay both, verify source, segment hashes, two jobs and two Review links. |
| Shared execution | [queue](../factory/backend/jobs/queue.py), [assembly](../factory/backend/services/daily_assembly.py), [encoder](../factory/backend/creative/reference_cut.py) | [Assembly](../tests/test_daily_assembly.py), [Review](../tests/test_whole_review.py). No new stage, database migration, scheduler, model or external credential. |
| Existing automation | [two slots](../factory/backend/services/social_daily.py), [story](../factory/backend/services/story_workflow.py), [account snapshot](../factory/backend/services/autopilot.py) | [Slots](../tests/test_daily_slots.py), [story](../tests/test_story_workflow.py). Keep scenario production independent of manual export. |
| Publication gate | [whole Review](../factory/backend/services/whole_review.py), [Social Hub](../factory/backend/api/routes/social.py) | Never schedule or send a whole cut from this tool. Destination identity is independent of the production profile. |

`FACTORY_DAILY_EDIT_CONNECTIONS` is an optional server-side map such as
`{"gaming":["ffmpeg-aac96","ffmpeg-aac128"],"food":[]}`. When supplied,
absent accounts have no local export connections. Without it both trusted
profiles are available. The list is checked at binding, submission and worker
dispatch. A catalog check identifies a build, not a successful encode. New
adapters require explicit port, permission, cost and runtime checks. No MCP
or remote adapter is inferred from this local capability.

### Snapshot of open work

110 open PRs at discovery, 49 heads already ancestors of main. Earlier heads already reachable from main are SUPERSEDED for integration. Other pre-265 branches are DEFER pending a specific dependency.

SUPERSEDED · #173, #168, #125, #99, #98, #95, #94, #93, #92, #91, #90, #89, #88, #86, #85, #84, #83, #82, #81, #80, #79, #78, #77, #76, #75, #74, #73, #72, #71, #70, #69, #67, #66, #65, #64, #63, #62, #59, #58, #56, #55, #54, #53, #52, #51, #50, #49, #48, #46

DEFER · #201, #200, #199, #193, #188, #187, #186, #184, #158, #153, #152, #150, #147, #146, #144, #143, #140, #137, #136, #135, #134, #131, #130, #68

For recent work, tree columns show merge-tree results against main and
the #315 stack. “ancestor” means the commit is already included there.
CI links refer to the recorded head on its original base only. INTEGRATE
means queued for combined checks. It is not a merge or release decision.

| PR | Parent | State | Head | CI | Main | Stack | Disposition | Scope |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| [#265](https://github.com/nugamak/AIContentFactory/pull/265) | main | Ready | 321e098c3f | [530 success](https://github.com/nugamak/AIContentFactory/actions/runs/49372688855) | fb09b4e4 | a29f13d3 | DEFER | OSS · Trace missing dialogue and compare topic-guided S1 cuts offline |
| [#267](https://github.com/nugamak/AIContentFactory/pull/267) | main | Draft | 8be559a19b | [535 success](https://github.com/nugamak/AIContentFactory/actions/runs/49771953965) | b94c962b | 99a6ad79 | BLOCKED | Review · flag possible speech cuts and show read-only boundary options |
| [#269](https://github.com/nugamak/AIContentFactory/pull/269) | main | Draft | 68c61776a5 | [538 success](https://github.com/nugamak/AIContentFactory/actions/runs/49795398954) | conflict | conflict | BLOCKED | Build the cinematic Factory landing for original video and rights-cleared Shorts |
| [#270](https://github.com/nugamak/AIContentFactory/pull/270) | main | Ready | 388c6df464 | [540 success](https://github.com/nugamak/AIContentFactory/actions/runs/49820788151) | d7c036f6 | 0042978c | DEFER | Record account-scoped stem provenance at source import |
| [#273](https://github.com/nugamak/AIContentFactory/pull/273) | main | Ready | 6bb48ed232 | [544 success](https://github.com/nugamak/AIContentFactory/actions/runs/49839173140) | b8a51a26 | daab0fb5 | ADAPT | Discovery · check a pasted YouTube result before uploading an original |
| [#274](https://github.com/nugamak/AIContentFactory/pull/274) | main | Ready | a190d46008 | [545 success](https://github.com/nugamak/AIContentFactory/actions/runs/49841751910) | e960a175 | 525ada84 | ADAPT | Review · find Discovery topic words across suggestions and cue the original preview |
| [#275](https://github.com/nugamak/AIContentFactory/pull/275) | main | Ready | 6be455e750 | [547 success](https://github.com/nugamak/AIContentFactory/actions/runs/49858452527) | 9bc49a79 | a0397894 | DEFER | OSS · diagnose missing speech from the cut itself without subtitles |
| [#279](https://github.com/nugamak/AIContentFactory/pull/279) | main | Draft | dc0fad9a37 | [565 success](https://github.com/nugamak/AIContentFactory/actions/runs/49955297745) | c12355d9 | ancestor | KEEP | Prototype an opt-in, account-aware Workflow Studio for Factory |
| [#283](https://github.com/nugamak/AIContentFactory/pull/283) | #279 | Draft | 88c5dace85 | [560 success](https://github.com/nugamak/AIContentFactory/actions/runs/49929558170) | 59b82ff6 | 5dc7de80 | DEFER | Study AI Director in Copilot and document approval boundaries |
| [#286](https://github.com/nugamak/AIContentFactory/pull/286) | main | Ready | 9d79f5efd9 | [575 success](https://github.com/nugamak/AIContentFactory/actions/runs/49983155827) | 9a7d5101 | 37596446 | INTEGRATE | OSS · verify three KadrDeck monetization workflows offline |
| [#289](https://github.com/nugamak/AIContentFactory/pull/289) | main | Ready | 1701856487 | [580 success](https://github.com/nugamak/AIContentFactory/actions/runs/50027569081) | 92c88668 | 96697aeb | INTEGRATE | Daily · start three editable original video briefs from an owned prop |
| [#291](https://github.com/nugamak/AIContentFactory/pull/291) | main | Ready | d784b3ea43 | [579 success](https://github.com/nugamak/AIContentFactory/actions/runs/50027566218) | 85fe2fab | fc5471a2 | ADAPT | Review · check source rights, offer and exact link for the selected master |
| [#292](https://github.com/nugamak/AIContentFactory/pull/292) | main | Draft | f8f2f593c4 | [587 success](https://github.com/nugamak/AIContentFactory/actions/runs/50042364049) | 46694dc8 | ancestor | KEEP | Daily · rehearse two scheduled original stories for one owned PNG through Review |
| [#293](https://github.com/nugamak/AIContentFactory/pull/293) | main | Draft | 7def4e4ebc | [588 success](https://github.com/nugamak/AIContentFactory/actions/runs/50045083021) | ee5496b0 | ancestor | KEEP | Desktop · validate loopback requests and filter sensitive diagnostic values |
| [#294](https://github.com/nugamak/AIContentFactory/pull/294) | #279 | Draft | 0fd6e39c14 | [586 success](https://github.com/nugamak/AIContentFactory/actions/runs/50041969276) | be89e2fc | ancestor | KEEP | Fix Workflow Studio canvas drag, pointer zoom and Fit View |
| [#295](https://github.com/nugamak/AIContentFactory/pull/295) | main | Draft | 8a28835ed8 | [589 success](https://github.com/nugamak/AIContentFactory/actions/runs/50046042420) | 7795a7bf | d00a9885 | DEFER | test · check a two-second ad break and end card on a Daily Review master |
| [#296](https://github.com/nugamak/AIContentFactory/pull/296) | #289 | Draft | a0d2e78665 | [590 success](https://github.com/nugamak/AIContentFactory/actions/runs/50046984034) | 659e0a92 | 26594d4b | ADAPT | Creative Library · four Daily recipe types, five original treatments and saved layout briefs |
| [#297](https://github.com/nugamak/AIContentFactory/pull/297) | #292 | Draft | c1179c38b4 | [591 success](https://github.com/nugamak/AIContentFactory/actions/runs/50060130911) | dc1f7e98 | ancestor | KEEP | Daily · pin one local Studio story to an immutable two-slot workflow |
| [#298](https://github.com/nugamak/AIContentFactory/pull/298) | #296 | Draft | a4f2eadcd0 | [592 success](https://github.com/nugamak/AIContentFactory/actions/runs/50062352479) | b985d628 | 5a2306d6 | ADAPT | Creative Library · expose bilingual workflow cards and three original editorial treatments |
| [#299](https://github.com/nugamak/AIContentFactory/pull/299) | main | Draft | 4d475bd999 | [598 failure](https://github.com/nugamak/AIContentFactory/actions/runs/50066629449) | a6e2178f | 66e01e73 | BLOCKED | Separate KadrDeck factory navigation, account tools and management tabs |
| [#300](https://github.com/nugamak/AIContentFactory/pull/300) | codex/kadrdeck-studio-qualification-base | Draft | 65c840a6dc | [599 success](https://github.com/nugamak/AIContentFactory/actions/runs/50068302735) | d6d3c6f3 | ancestor | KEEP | Studio · compare a checked local story with the owned Daily workflow |
| [#301](https://github.com/nugamak/AIContentFactory/pull/301) | main | Draft | 4a1cb208e2 | [595 success](https://github.com/nugamak/AIContentFactory/actions/runs/50063997163) | 7419acc6 | ancestor | KEEP | Windows · distinguish cold Wan startup from a failed local process |
| [#302](https://github.com/nugamak/AIContentFactory/pull/302) | #274 | Draft | b376459afb | [596 success](https://github.com/nugamak/AIContentFactory/actions/runs/50064717587) | 5fc2a001 | 909ccffb | ADAPT | Review · find a phrase, cue the original and stage its word range |
| [#303](https://github.com/nugamak/AIContentFactory/pull/303) | main | Draft | e2354bd904 | [597 success](https://github.com/nugamak/AIContentFactory/actions/runs/50066449414) | 95073029 | conflict | ADAPT | Daily · preview the exact positive prompt before an owned-object Wan take |
| [#304](https://github.com/nugamak/AIContentFactory/pull/304) | main | Draft | 68a7b49882 | [600 success](https://github.com/nugamak/AIContentFactory/actions/runs/50068523944) | 59e13bec | ancestor | KEEP | Daily · preview caption edits and show actual segment reuse |
| [#305](https://github.com/nugamak/AIContentFactory/pull/305) | main | Draft | c92e9f9cbd | [601 success](https://github.com/nugamak/AIContentFactory/actions/runs/50069711705) | fd67d9b4 | ancestor | KEEP | Director · compare Qwen edits against the exact saved shot and reject stale suggestions |
| [#306](https://github.com/nugamak/AIContentFactory/pull/306) | codex/kadrdeck-workflow-qualification-base | Draft | 69485662cb | [602 success](https://github.com/nugamak/AIContentFactory/actions/runs/50072653384) | aa5817af | ancestor | KEEP | Daily · export the exact project context from Creative Library |
| [#307](https://github.com/nugamak/AIContentFactory/pull/307) | #305 | Draft | 565e3ec59e | [603 success](https://github.com/nugamak/AIContentFactory/actions/runs/50076936693) | a65625cd | a626b88c | DEFER | Director · reconcile ignored shot cues against a frozen revision |
| [#308](https://github.com/nugamak/AIContentFactory/pull/308) | #306 | Draft | b949361ddf | [604 success](https://github.com/nugamak/AIContentFactory/actions/runs/50084344988) | 52bab4c2 | ancestor | KEEP | Save one local scene editing skill with versioned Qwen proposals |
| [#309](https://github.com/nugamak/AIContentFactory/pull/309) | main | Draft | a51fa0e897 | [605 success](https://github.com/nugamak/AIContentFactory/actions/runs/50086559062) | b28e6034 | conflict | DEFER | Daily · compare the selected Wan take with its exact source PNG |
| [#310](https://github.com/nugamak/AIContentFactory/pull/310) | #298 | Draft | 973c7cc056 | [606 success](https://github.com/nugamak/AIContentFactory/actions/runs/50092332842) | 4ac4b262 | 1ccf81ba | ADAPT | KadrDeck · preview editorial formats and a rights-checked local video showcase |
| [#311](https://github.com/nugamak/AIContentFactory/pull/311) | #294 | Draft | d9c00a7fa9 | [607 success](https://github.com/nugamak/AIContentFactory/actions/runs/50094034891) | 76fd70ac | ac8648b9 | ADAPT | Workflow Studio preview · local media, reversible editing and large graph panning |
| [#312](https://github.com/nugamak/AIContentFactory/pull/312) | main | Draft | cd8493c221 | [608 success](https://github.com/nugamak/AIContentFactory/actions/runs/50096406381) | d3ec0a2e | conflict | DEFER | Daily · keep PNG product colour consistent across banner and zoom shots |
| [#313](https://github.com/nugamak/AIContentFactory/pull/313) | #314 | Draft | 059dd7f9ad | [609 success](https://github.com/nugamak/AIContentFactory/actions/runs/50096417242) | 256d852c | 65a8c411 | DEFER | Creative Library · preview camera and light directions for the selected shot |
| [#314](https://github.com/nugamak/AIContentFactory/pull/314) | #310 | Draft | b95d07a53c | [610 success](https://github.com/nugamak/AIContentFactory/actions/runs/50096628131) | a2dae26e | 6bba418e | DEFER | Creative Library · inspect materials and affected shots in the current storyboard |
| [#315](https://github.com/nugamak/AIContentFactory/pull/315) | #308 | Draft | c3eb443838 | [614 success](https://github.com/nugamak/AIContentFactory/actions/runs/50136510693) | 1fb8ad82 | ancestor | KEEP | Daily · replace a linked middle Wan take without changing the saved episode |
| [#316](https://github.com/nugamak/AIContentFactory/pull/316) | main | Draft | d932ceeba6 | [613 success](https://github.com/nugamak/AIContentFactory/actions/runs/50129629360) | 35e333d2 | conflict | DEFER | Daily · separate a one-off Wan appearance hint from each shot’s action |

### 2026-12-21 · First execution and the account read model

[#317](https://github.com/nugamak/AIContentFactory/pull/317) at
`f399e715578b75c7e034f27da8fc70b83faf24f0` pins the local edit workflow.
Windows source checks passed for export and slots (12), prior AI, assembly,
story, template, reference and Review regressions (94), and Edge fixtures (9).
See the PR for installed and hosted results separately. The first handoff
does not qualify remote MCP, new model generation or a publication policy.

[Contract I](WORKFLOW_CONTRACT.md#i-local-control-center-read-model)
projects the scheduler without mutations. [Code](../factory/backend/services/control_page.py)
and [checks](../tests/test_control_page.py) use bounded SQL queries per page,
real local queue leases, two independent plans, simulated worker loss and
explicitly labelled timing previews. The 10/40/100 sets are synthetic scale
checks. They do not measure throughput for simultaneous generations or posts.
Design can consume this DTO while keeping unavailable data unknown. Next,
reconcile qualified OSS evidence on the desktop guard and verify one complete
allowed source to Shorts, without broadening publication permissions.

## 2026-12-21 · Installed local export, account projection and OSS integration

| Stage · owner · priority | State · evidence | Dependency, result and next step |
| --- | --- | --- |
| 0.1 · main · P0 | DONE · LOCAL_REAL | Snapshot above, including the distinction between source, runtime and integration. Preserve all prior packages and the separate art branch. |
| 1.1 + 2.1 · main · P0 | IN_PROGRESS · Draft [#317](https://github.com/nugamak/AIContentFactory/pull/317) · INSTALLED_VERIFIED for the two local profiles | [CI 615](https://github.com/nugamak/AIContentFactory/actions/runs/50743381521) is a separate check. One existing FFmpeg engine, two configurations. Next qualify a different approved tool through the same port. |
| 1.2 · main · P0 | TODO | Keep new MCP servers disconnected. Require trusted transport and manifest, capability and permissions checks, bounded execution, explicit side effects, verified result and recovery. No arbitrary commands from a graph. |
| 3.1 · main + design · P0 | IN_PROGRESS · Draft [#319](https://github.com/nugamak/AIContentFactory/pull/319) · LOCAL_REAL for the read API, OFFLINE_MOCK for scale | `0a98825408b29056c701ccb6b06f915fef0e5025`, [CI 617](https://github.com/nugamak/AIContentFactory/actions/runs/50744788117). Bind design #299 / #311 to contract I. Keep bulk controls in preview. |
| 4.1 · OSS + main · P1 | IN_PROGRESS · REUSE | [#318](https://github.com/nugamak/AIContentFactory/pull/318) is independent API and FFmpeg qualification on #317, not desktop acceptance. OSS is investigating missing captions on the original-to-Shorts path. Do not fork the ingestion or Review flow. |
| 5.1 · main · P1 | BLOCKED for external execution | Keep exact delivery decisions, rights and account policies. No credentials, real posting, authorizations or fees in this trial. |
| 6.2 · OSS + main · P1 | IN_PROGRESS · combined branch · LOCAL_REAL | Reconcile [#286](https://github.com/nugamak/AIContentFactory/pull/286), [#289](https://github.com/nugamak/AIContentFactory/pull/289) and [#291](https://github.com/nugamak/AIContentFactory/pull/291) in this order on #319. Retain owners and their commits. Check a finalized version against the exact Review master. No program lookup, advertising permission or revenue is inferred. |

### Windows evidence for #317

On `f399e715578b75c7e034f27da8fc70b83faf24f0` a private, isolated installed
Windows copy used three saved authorized takes and audio. Edge drove the real
Daily form, CPU queue, Review, download and restart. The two versions each
reused 3/3 video segments. Edited streams retained all 360 video packets at
24 fps, the two 30 fps Review masters had matching sequences of 450 video
packets. Both played to the end muted. AAC bytes differed as expected.
96 and 128 kbit/s are encoding targets at assembly, not measured output
bitrates, nor a listening comparison. The source master hash was unchanged.
Jobs went from 32 to 36 and stayed at 36 after restart and replay. No
approvals, publishing attempts or AI calls. A foreign account returned 404.
The private owner kit contains OPEN.html, verified.json and SHA256SUMS.txt.
This was an existing PC. Fresh Windows installation, automatic startup,
network providers and a public distribution build remain unverified.

### Combined candidate verification

- `python -m pytest -q tests/test_control_page.py tests/test_daily_slots.py`
  is the focused account/slot check. Synthetic 10/40/100 accounts needed
  1/2/5 pages, about 31/42/77 ms locally for the SQL and projection. These
  are not generation or delivery throughput figures.
- `python -m pytest -q tests/test_monetization_examples.py tests/test_review_offer_check.py`
  exercises authorized local materials, both original and finalized receipts,
  exact binding and negative controls. Use the existing loopback client for
  the desktop guard. No relaxation of policy.
- Run the frontend build and the original-brief, daily-edit-workflow and
  review-approval-guidance Playwright specs against a disposable migrated
  database. Use the real backend for the original-brief scenario. The other
  fixture paths do not attest production delivery. See the combined PR for
  its exact SHA, CI, Windows scope and any outstanding checks.

## 2026-12-21 · Reopening the exact run

| Task · priority · owner | State and evidence | Handoff and limits |
| --- | --- | --- |
| 8.1 · P0 · main | INSTALLED_VERIFIED on [#321](https://github.com/nugamak/AIContentFactory/pull/321), head `25d6de68606ea009da2c73f50cfb7061e61afc3d`, tree `7af48985a456244fbc267aa31aa3ca0f062f6fa8` | [CI 619](https://github.com/nugamak/AIContentFactory/actions/runs/50746807786) is separate. This copy reopened the #317 project, queried #319 for two accounts, matched two local rights reports to their own job, master and SHA and downloaded all three original Review outputs unchanged. Both new videos played to the end muted. Job count stayed at 36. No decisions or attempts to publish. |
| 2.2 · P0 · main + design | IN_PROGRESS · [Contract J](WORKFLOW_CONTRACT.md#j-reopen-an-exact-daily-export) | Previously a saved Review link was held in browser mutation state. The earlier acceptance replayed known links from the harness. Restore navigation from the exact immutable revision in Daily. Reuse the read contract in Studio and history. No new run store. |
| 4.1 · P1 · OSS | Draft [#320](https://github.com/nugamak/AIContentFactory/pull/320) at c4d8641 | Separate frozen subtitle opt-in. The merge preview on #321 is conflict-free, tree 8679135c. Check the actual combined render before promotion. Preserve the v1 grant and the ordinary editor. |

### Connection and delivery boundaries

| Capability | Current evidence and owner action |
| --- | --- |
| Private CPU export | Two trusted FFmpeg instances share one engine and the existing queue. The installed combined package has SHA-256 `5d9a48e61a0b5eb8a9ca938e704e69681becda3c57a9b1457fe2f663a1a634c8` for Factory.exe and `cef750a52b7893b24861e3af5a1f8067a7e10820db29e7a7e7e701066b65b7ad` for Factory.zip. The installed app ran with CPU only. |
| Local Qwen, ComfyUI, Piper, ASR | REUSE existing managed profiles. No model loads or fresh production inference in this trial. Existing stage readiness does not qualify a new provider. |
| LLM services and video APIs | Existing routing and prediction adapters need endpoint, credentials, rights, price and reconciliation for each operation. UNKNOWN cost blocks dispatch. No silent fallback. |
| MCP and CLI | [OSS #318](https://github.com/nugamak/AIContentFactory/pull/318) reports a synthetic read via SDK stdio and loopback HTTP. Keep the fixture outside production. Test only pinned, trusted tools with closed inputs and bounded outputs. No remote endpoints or arbitrary CLI from the graph. Use a typed provider for unattended work under the specification. |
| YouTube | [Private session](../factory/backend/services/youtube_private_session.py) and reconciliation code exist. Require account, quota, private pilot consent and qualified media. No upload. |
| X, Instagram, TikTok, Threads | [Offline adapters](../factory/backend/services/social_providers.py) use synthetic identities and receipts. Check each declared live gate and consent separately. Real account count, external delivery and revenue are unknown. |
| Other destinations | Keep unsupported routes disabled. An offline destination, a successful GET or a downloaded export cannot stand in for delivery. |

For verification on Windows run `python -m pytest -q tests/test_edit_workflow.py tests/test_review_offer_check.py tests/test_whole_review.py`.
With a disposable backend and built frontend, run `npx --no-install playwright test daily-edit-workflow.spec.ts`
in frontend. The initial local browser run rejected a fixture missing node_id.
Align the fixture, keep the production checks and explicitly reject an unrelated
version. Reopen v2 then v1 in the packaged app through links only. Check
the job list and downloaded hashes before and after. Keep live release,
autostart, clean-machine acceptance and independent listening separate.

### 8.2 · Installed navigation · main · P0

[#323](https://github.com/nugamak/AIContentFactory/pull/323) on
`163221b0d6db2ae9469c7c438e503a992fbc5cda` · INSTALLED_VERIFIED for
read-only historical navigation. The production files correspond to tree
`8a884770be6656ad5a250070b1b721787cd29756`. This was a private Windows
candidate on the existing PC. Both the install and the second launch used
an isolated Cyrillic path with an authorized copy of the #317 data. The
first session selected v2 then v1. The restarted session selected v1 then
v2. For each version Edge followed the actual Queue link, reloaded details
and followed the actual Review link, then played the current master muted
to completion and downloaded it. No non-read browser request was needed.
Both downloads and the original matched the #317 hashes. An unrelated
account got 404. The two closed snapshots matched the initial 36 jobs,
their attempts and artifacts. No external API, approval or publication.
No clean-machine, owner listening, model or public release claim.

- Factory.exe SHA-256 `ccc6446a73e788f911c8bcb7964d1b3c10ccefd61468e7f3302601e9509e5a09`.
- Factory.zip SHA-256 `f1767ecc07ad20f745442d44e213718210e8be910f637cc2beaabdb967b4dfed`.
- The offline owner kit contains OPEN.html, verified.json, the inventory,
  screenshots and three master/assembly pairs. All 15 checksums passed.
- [CI 621](https://github.com/nugamak/AIContentFactory/actions/runs/50749278022)
  failed in Web UI. The keyboard test issued Space during the refresh after
  saving the storyboard. Delaying that GET by 1.4 seconds reproduced the
  disabled, still-checked checkbox and stale cue. Waiting for the field,
  asserting both checkbox transitions and checking a successful new preview
  fixed that reproduction. No sleeps, retries or changed product behavior in
  the committed test. Run `npx --no-install playwright test creative-library.spec.ts daily-edit-workflow.spec.ts`
  against an isolated backend. The PR records the replacement CI separately.
- [CI 615](https://github.com/nugamak/AIContentFactory/actions/runs/50743381521)
  on #317 confirmed Windows 3111 passed / 22 skipped, Ubuntu 3103 / 30,
  Web UI 274 / 1. Those results do not qualify a downstream candidate.

## 2026-12-21 · Discovery, account schedules and reusable checks

This entry supplements the inventory above. It does not change the shipping
baseline. Main still resolved to `8cd4adaa30a3e4d5923a530bd48417f342657154`.
The stacked integration order is [#315](https://github.com/nugamak/AIContentFactory/pull/315)
→ [#317](https://github.com/nugamak/AIContentFactory/pull/317)
→ [#319](https://github.com/nugamak/AIContentFactory/pull/319)
→ [#321](https://github.com/nugamak/AIContentFactory/pull/321)
→ [#323](https://github.com/nugamak/AIContentFactory/pull/323)
→ [#325](https://github.com/nugamak/AIContentFactory/pull/325).
The #325 head includes the original [#320](https://github.com/nugamak/AIContentFactory/pull/320)
at `c4d86416d6006e2ec2076deda01357f8dbd52b09`. Preserve its provenance.
Do not apply that change a second time. Recalculate the final tree, reviews
and checks before any integration into main.

| Stage · owner · priority | State · evidence | Dependency, result and next step |
| --- | --- | --- |
| 3.1 · main + design · P0 | IN_PROGRESS · CI_VERIFIED for #319 | [CI 617](https://github.com/nugamak/AIContentFactory/actions/runs/50744788117) checked `6aa4eec13b1fc8db88af1f69a3c5fe64f6e0f2c7` on all jobs. Windows 3116 passed / 22 skipped, Ubuntu 3108 / 30, browser 274 / 1. Design owns the consumer, including UI scale and exact navigation. |
| 4.1 + 8.2 · main + OSS · P1 | IN_PROGRESS · INSTALLED_VERIFIED for one captioned short | #325 adds the v2 opt-in of #320 to #323 and uses the existing loopback client for the acceptance script. v1 stays unchanged. Test a new permitted source with an unavailable mirror and another allowed profile before broadening. |
| 1.2 · OSS + main · P0 | REUSE · OFFLINE_MOCK | [#318](https://github.com/nugamak/AIContentFactory/pull/318) includes isolated transport probes. The 65 checks below exclude the optional SDK transport probe. Local executable selection stays server-owned. Do not mark an arbitrary MCP server trusted or expose a user shell. |
| 5.1 · OSS + main · P1 | IN_PROGRESS · OFFLINE_MOCK | [#322](https://github.com/nugamak/AIContentFactory/pull/322) covers seven destinations and partial outcomes. Separate a known failure from an unknown outcome across restart. Keep real delivery blocked and preserve WHOLE_PUBLICATION_UNAVAILABLE. |
| 6.1 · OSS + main · P1 | IN_PROGRESS · LOCAL_REAL render + OFFLINE_MOCK sources and delivery | [#324](https://github.com/nugamak/AIContentFactory/pull/324) exercises a two-source correction fixture in a disposable test DB. Add source review and a user flow only through existing contracts. No live RSS or news product claim. |

### 4.1 · From a permitted local original to a captioned short

- Installed private Windows candidate `7c5330abd6b20abe8a71b879e8bfb5d6886123dc`,
  tree `c7b03d00298d0c9ed7146ae815661f5e84d12e05`. Factory.exe SHA-256
  `2866f2e08761f94b80c4b2a917b53faad4b7246c60e7bd59a62469f0651aa046`.
  Factory.zip SHA-256 `88a8c5e63acc49c8d4ed0371510fdda167e640c8a340b9d31558df2cef7cbe50`.
- On the same Windows PC in a new Cyrillic folder, start Discovery for
  one session. Preseed a disposable scheduled profile, fixture metadata,
  a temporary clip-only grant and a digest-addressed mirror on loopback.
  The original was a test montage with synthetic eSpeak NG speech. Its
  SHA-256 was `7ab2f0aff23b01fa02c2a9076a8b943bc6582a80ee3a74f2bc2034ece0a04760`.
  The account and route were isolated. No channel connected. The scheduled
  worker made exactly one GET for the media. This does not test operator
  setup of a live mirror or an external video downloader.
- Opt in to preset captions with the v2 rule in [Discovery originals](DISCOVERY_ORIGINALS.md).
  The duration bounds were 18 to 24 seconds. Topic words were sailing,
  game and phone. CPU small INT8 on existing verified faster-whisper
  revision `536b0662742c02347bc0e980a01041f333bce120` returned 292 timed
  words in 59.90 s. Three candidates, one edit, 12 jobs with one attempt
  each, 214.757 s from first job start to last finish, excluding install.
  No worker was triggered manually. The installed run used a preconfigured
  grant. The permission form was checked separately from source.
- In Edge open Discovery → the selected clip → the current master in Review.
  After closing the app choose the session again, then repeat. Both muted
  playbacks reached the end. The same MP4 and SRT downloaded twice and
  the other account received 404 for each. No additional job, source GET,
  decision, publication attempt or chargeable AI call. The nine rows in
  the isolated quota ledger are not evidence of external quota usage.
- Source video 97.958 s at 24 fps and audio 97.373 s. The selected
  interval was 0–21.090 s. The last timed word ended at 20.640 s and
  the next began at 22.060 s. All 73 words matched the authored line
  after normalizing case and punctuation. SRT had 21 ordered cues.
  This single synthetic example does not qualify human speech.
- MP4 1080×1920 H.264, 634 frames at 30 fps, 21.133 s. Stereo AAC
  48 kHz, 21.090 s. Decoding the same range yielded 507 source frames
  and `fps=30` alone yielded 634. The 43 ms video tail was reproducible.
  Mono 16 kHz audio lag was zero samples against the source in six 600 ms
  windows with a ±100 ms search. No listening or quality rating is inferred.
- Private owner kit `KadrDeck-Shorts-325/OPEN.html` includes the source,
  short, sidecar, timing details and the exact binary inventory. Verified
  13 checksums and 11 local links. The offline gallery test initially
  sampled a stalled first frame after a fixed delay. Waiting for decoded
  progress worked. Widths of 1366, 390 and 320 px had no horizontal
  overflow and the local gallery made no external requests.
  MP4 SHA-256 `1abca1b812ad18697ffd48dbae94a4d8e1f9a6193e7f884074df622208cefb5e`.
  SRT SHA-256 `68074ffabd462d66af02360be29e79bac2e5109c08b1e4d00d1f79d16a5f9b82`.
- [CI 618](https://github.com/nugamak/AIContentFactory/actions/runs/50746357613)
  on the original #320 failed on Windows with DISK_CRITICAL. The stack
  already isolates the runner's free space and explicitly proves the
  real pre-fetch rejection. No production limit was changed. The first
  combined rehearsal also observed a transient FFMPEG_MISSING during
  quality checks with no established cause. A subsequent real render
  exposed the testserver Host rejection. Keep the guard and test via
  the shared loopback client. Twelve Windows checks passed on 9949bb3.
  The synchronized parent changes only the library test and journal.
  Track [CI 623](https://github.com/nugamak/AIContentFactory/actions/runs/50751654301)
  and [CI 624](https://github.com/nugamak/AIContentFactory/actions/runs/50752668728)
  independently from desktop evidence.

### 1.2, 5.1 and 6.1 · Joint qualification only

The #318 → #322 → #324 history is preserved in merge
`291688683cd2150e0d0c39e7a4a6732d102a37d9`. The only compatibility change
was the test client import in `a4f40e8df5eae059650a3a5cef009aedda6f27f5`.
No runtime or installed payload difference from #325. The OSS results
remain in [AUTONOMOUS_STATE](oss/AUTONOMOUS_STATE.md). The latest graph
and editor work remains with design. Do not merge unrelated UI branches.

```text
python -m pytest -q tests/acceptance_discovery_recipe.py tests/test_discovery_production.py tests/acceptance_discovery_form.py tests/test_review_offer_check.py
python -m pytest -q tests/test_oss_news_fixture.py tests/test_oss_reuse_inventory.py tests/test_shortimize_observation.py tests/acceptance_daily_connections.py tests/acceptance_mixed_destinations.py tests/acceptance_news_fixture.py
```

The second command passed 65 Windows checks with one Starlette client
deprecation warning. The synthetic news fixture rendered a real clip,
SHA-256 `0ea5a247f6eb90b85995c326837c9d3580f042338bc51c7a27a0221b7562e20f`,
matching the independent OSS result. The mock request required the test
database's synthetic decision. No owner decision was created. Neither this
nor the mixed mock deliveries are installed-app or live social evidence.

### 3.2 · Installed dual-account scheduler · main · P0 · IN_PROGRESS

On the exact #325 package copied from the owner kit, use a second empty
local profile with the CPU-only launcher in a Cyrillic directory. Through
the local API seed two fictional characters and one three-shot storyboard
per test account. In Edge use Daily for each profile. Select its own v1
storyboard, enable preparation, enter its own topic and save a common due
minute. Keep automatic generation off. Only two browser writes occurred,
both profile PUTs. Never press Prepare or Run.

- At 12:59 Asia/Tashkent, without a clock override, both
  `s3.daily.plan` jobs started within 2.1 s. The same CPU worker produced
  two independent 15 s 180×320 **MOCK_TIMING** previews. In this mode
  the test covers scheduling and the shared worker. It cannot prove AI
  generation, final masters, account links or automatic publication.
- Open each preview from Daily and compare its downloaded SHA-256 with
  the saved entry. Both cross-account reads returned 404. The two next
  plan jobs were due the following day at 12:59. Stop the app, launch
  Factory.exe again and reload both pages. No browser writes on reopen.
  The two job snapshots matched, including IDs, results and attempts.
  There were four completions on first attempts and two future jobs.
  No AI, decisions, publications or publication attempts.
- The gaming preview SHA-256 was
  `96b8fa1370f6834322f18424a8572af15b9739815a857fc3ecc7ff7717a9b146`.
  The food preview was
  `3aaf1127c426c29523b41d4b2bb686fd00e7141ce64fb5c51666b876a83a5b83`.
- Related clock-controlled loss, pause, replay and DST checks live in
  `tests/test_control_page.py` and `tests/test_daily_slots.py`. Do not
  conflate simulated loss with the real clean process restart above.
  The PC and app must stay on. Select stages for each new session.
  Windows autostart and independent clean-machine setup remain unverified.

[CI 619](https://github.com/nugamak/AIContentFactory/actions/runs/50746807786)
verified checkout `05a511025cd2fab0d76b80a0e216a5748e843dc6` for #321.
Windows 3122 passed / 22 skipped, Ubuntu 3114 / 30 and web 276 / 1.
Check results for later commits on their own candidate trees.

### 1.1 + 2.3 · Dispatch through a separate adapter · main · P0

IN_PROGRESS · LOCAL_REAL worker and FFmpeg · OFFLINE_MOCK substitute.
[Contract K](WORKFLOW_CONTRACT.md#k-dispatch-one-local-finalizer) extends
the [#327](https://github.com/nugamak/AIContentFactory/pull/327) candidate
without changing public types. Code `960a84381995125a2c5deaecba1102ed06b46b98`.
The original #317 selected two parameter sets of one engine. The new
worker also invokes the selected implementation through the common
provider registry. A different implementation in the test registry received
only the pinned source job and SHA. Version two used all three cached
segments, kept narration and returned a new verified MP4. A repeat returned
the same job. The previous receipt was unchanged. No second queue or
scheduler, public plugin loader, new SDK, external provider or paid call.

- Run `python -m pytest -q tests/test_finalizer_adapter.py` for the
  replacement and fault checks. Final file passed 19 cases on Windows.
  The initial fixture import omitted studio and failed setup. Corrected
  before running the media tests. A forged SHA after a real encode
  resulted in CUT_OUTPUT_CHANGED with no new stored reference or item.
- The worker, historical trace, cancellation, lease loss and independent
  OSS checks also passed. Run `python -m pytest -q tests/test_edit_workflow.py tests/acceptance_daily_connections.py`
  and `python -m pytest -q tests/test_daily_assembly.py -k "fence_loss or click_replay or exact_job_real or low_disk or timed_partner_graphic_reaches_review"`.
  These cover six and six additional cases, 31 distinct cases across the
  selected checks. The test client reports a Starlette deprecation warning.
- #325 binaries predate this change. Check the new package independently
  and record hosted results against the actual candidate in its PR.
  OSS can exercise §K without a new route. Design uses §§H–J unchanged.
  The Blender and creative-reference probes in [#326](https://github.com/nugamak/AIContentFactory/pull/326)
  are separate evidence and do not install a provider.

## 2026-12-21 · Control Center and Workflow Studio, saved export execution

- Branch `codex/kadrdeck-studio-export-runs` on [#328](https://github.com/nugamak/AIContentFactory/pull/328)
  at `3a063402cb182cbb023e1d1748a7c852bbfe4d38`. Application change
  `598a4b1f3093c8e87170fbd63d37b97318d6a133`. No main or design branch changes.
- Reused the three Control Center files of [#329](https://github.com/nugamak/AIContentFactory/pull/329)
  at `c790cc5228e0aafe3f1e4e7c4cd901b0a059d599` in `83d690d`.
  Preserve the account link and pause behavior when reconciling navigation.
  The rest of #299, #311 and #329 remains with design. See [§L](WORKFLOW_CONTRACT.md#l-control-center-to-saved-export-queue-and-review).
- Windows source checks passed for 34 cases across control page, edit
  workflow, finalizer, whole Review and Daily connections. The production
  frontend built. Four focused Playwright cases with fixture APIs covered
  version launch, response loss, blocked routes and exact navigation.
- Verify the packaged Factory.exe separately with two accounts, distinct
  selected versions, a restart, cross-account refusals and downloaded
  master hashes. Record evidence and exact hosted checkout in the branch PR.
  No general graph executor, AI generation, master approval or publishing.

## 2026-12-21 · Saved graph to exact Review

- Reconciled [#331](https://github.com/nugamak/AIContentFactory/pull/331)
  at `ac90763975e6486fbb4d1b31d623b68d8c447b0b` and the design owner's
  [#329](https://github.com/nugamak/AIContentFactory/pull/329) at
  `c790cc5228e0aafe3f1e4e7c4cd901b0a059d599` on an isolated branch.
  Merge `6106159ffcaf6bbef181e49ba7a9dc6b2f90d113` preserves QuickAccounts,
  the explicit control switch, both entry points and §L export routing.
  No design branch edits or demo traces. Two targeted Discovery regressions
  passed on the reconciled tree, including the previous disk check.
- [§M](WORKFLOW_CONTRACT.md#m-saved-daily-graph-to-exact-review) implements
  the first server-saved Studio lane. Choose an existing original edit,
  save the checked board, confirm rights and run to the exact Review master.
  Both CPU jobs reuse the Factory queue. The version and artifact determine
  navigation. Legacy exports retain separate manual handoff and rendering.
- On Windows, a real FFmpeg service test exercised concurrent submits,
  interrupted execution, lease fencing, restart and artifact identity.
  The UI production build, 18 unit tests and 18 focused Playwright cases
  passed. Browser fixtures include a lost run response and a replaced master.
  See the branch PR for the exact checkout, hosted checks and separate
  packaged two-account test. Do not infer publication, human approval,
  arbitrary graph execution or new generation from this lane.

## 2026-12-21 · Studio topic graph

- Based on [#332](https://github.com/nugamak/AIContentFactory/pull/332)
  at `8670412b64c8e27cbc40ecdebce616ea4ab34ee0`. Preserve its installed
  kit and saved export lane. No changes to the design or OSS branches.
- [§N](WORKFLOW_CONTRACT.md#n-saved-topic-graph-to-local-review) adds an
  executable local preset to the same board. The implementation uses
  CreativeVersion and the existing Daily coordinator, Queue and Review.
  Existing scheduled profiles retain ownership of their slots.
- Local tests cover concurrent same-pin dispatch, stale versions,
  cross-account rejection, invalid graphs, cost and consent. The browser
  fixture covers a lost reply and replaced artifact. These checks do not
  establish generation quality or installed application acceptance.
- Release gate on the exact candidate: record the two installed account
  traces, Qwen and Wan job IDs, Piper digests, Review artifact IDs, file
  hashes and restart comparison in the linked PR. Keep Windows CI, local
  Windows tests and installed GPU results distinct. No owner decision.

## 2026-12-21 · Scheduled Studio episode

- Continue from [#335](https://github.com/nugamak/AIContentFactory/pull/335)
  at `4647390f9ef26cf5a5e54871259a629f07bc7182`. Preserve the #332 export
  graph, #334 immediate launch, #335 kit and all control masters.
- [§O](WORKFLOW_CONTRACT.md#o-scheduled-topic-graph) binds a single start
  minute to a saved topic graph. One Daily entry and one deferred Queue job
  lead to one exact Review target. No new schema, worker pool or scheduler.
- Windows source checks passed for 37 focused tests including the time gate,
  concurrent replay, changed time and version refusal, account scope, DST,
  late admission and recovery. The UI builds locally. Simulated time in tests
  does not establish a real desktop start.
- Installed acceptance requires two exact pins, zero early attempts, restart
  before the first release, local Qwen, Wan and Piper, real FFmpeg masters,
  and a second restart with identical jobs and downloads. Record the evidence
  and hosted checks on this branch's PR. Keep exports and decisions separate.

## 2026-12-21 · Main candidate from #338

Baseline [8cd4adaa](https://github.com/nugamak/AIContentFactory/commit/8cd4adaa30a3e4d5923a530bd48417f342657154). The [#338 head](https://github.com/nugamak/AIContentFactory/commit/b24fd7b8c44f229e7b0d6dc411ac1222aae3c05b)
contains the 38 PR heads below by ancestry. The groups reflect scope. Preserve
the original parent order, including the two parents of #338. Do not apply
individual patches again. This entry adds documentation only to that tree.

| Area | Included PRs and revisions |
| --- | --- |
| Studio, local Daily and HTTP | [#279](https://github.com/nugamak/AIContentFactory/pull/279) (`dc0fad9a37`), [#292](https://github.com/nugamak/AIContentFactory/pull/292) (`f8f2f593c4`), [#293](https://github.com/nugamak/AIContentFactory/pull/293) (`7def4e4ebc`), [#294](https://github.com/nugamak/AIContentFactory/pull/294) (`0fd6e39c14`), [#297](https://github.com/nugamak/AIContentFactory/pull/297) (`c1179c38b4`), [#300](https://github.com/nugamak/AIContentFactory/pull/300) (`65c840a6dc`), [#301](https://github.com/nugamak/AIContentFactory/pull/301) (`4a1cb208e2`) |
| Edits, pinned proposals and exports | [#304](https://github.com/nugamak/AIContentFactory/pull/304) (`68a7b49882`), [#305](https://github.com/nugamak/AIContentFactory/pull/305) (`c92e9f9cbd`), [#306](https://github.com/nugamak/AIContentFactory/pull/306) (`69485662cb`), [#308](https://github.com/nugamak/AIContentFactory/pull/308) (`b949361ddf`), [#315](https://github.com/nugamak/AIContentFactory/pull/315) (`c3eb443838`), [#317](https://github.com/nugamak/AIContentFactory/pull/317) (`f399e71557`), [#319](https://github.com/nugamak/AIContentFactory/pull/319) (`0a98825408`) |
| Original content, offer checks and Discovery | [#286](https://github.com/nugamak/AIContentFactory/pull/286) (`9d79f5efd9`), [#289](https://github.com/nugamak/AIContentFactory/pull/289) (`1701856487`), [#291](https://github.com/nugamak/AIContentFactory/pull/291) (`d784b3ea43`), [#320](https://github.com/nugamak/AIContentFactory/pull/320) (`c4d86416d6`), [#321](https://github.com/nugamak/AIContentFactory/pull/321) (`25d6de6860`), [#323](https://github.com/nugamak/AIContentFactory/pull/323) (`e638344d36`), [#325](https://github.com/nugamak/AIContentFactory/pull/325) (`7c5330abd6`) |
| OSS evidence and combined checks | [#318](https://github.com/nugamak/AIContentFactory/pull/318) (`d9cd6d3aff`), [#322](https://github.com/nugamak/AIContentFactory/pull/322) (`73b0bf6412`), [#324](https://github.com/nugamak/AIContentFactory/pull/324) (`930a88bc98`), [#326](https://github.com/nugamak/AIContentFactory/pull/326) (`1df20536b5`), [#327](https://github.com/nugamak/AIContentFactory/pull/327) (`776688897c`), [#330](https://github.com/nugamak/AIContentFactory/pull/330) (`20402b3816`), [#333](https://github.com/nugamak/AIContentFactory/pull/333) (`43b996b8d7`) |
| Navigation and saved graphs | [#299](https://github.com/nugamak/AIContentFactory/pull/299) (`4d475bd999`), [#329](https://github.com/nugamak/AIContentFactory/pull/329) (`c790cc5228`), [#328](https://github.com/nugamak/AIContentFactory/pull/328) (`3a063402cb`), [#331](https://github.com/nugamak/AIContentFactory/pull/331) (`ac90763975`), [#332](https://github.com/nugamak/AIContentFactory/pull/332) (`8670412b64`), [#334](https://github.com/nugamak/AIContentFactory/pull/334) (`6e0bcc4341`), [#335](https://github.com/nugamak/AIContentFactory/pull/335) (`4647390f9e`), [#337](https://github.com/nugamak/AIContentFactory/pull/337) (`099e3ab8b8`) |
| Review playback and combined acceptance | [#336](https://github.com/nugamak/AIContentFactory/pull/336) (`aff66ab1e2`), [#338](https://github.com/nugamak/AIContentFactory/pull/338) (`b24fd7b8c4`) |

Keep the two-slot migration 0026 above 0025. Existing entries use slot 1.
A populated second slot must prevent a lossy downgrade. Preserve exact
account, version, job and master bindings. An offer comparison, export or
replay never records approval. Whole-master publication remains disabled.

[CI 641](https://github.com/nugamak/AIContentFactory/actions/runs/50842222489) checked tree
`71d9481c9c2b7924434080c2af3e7707c8460085`. See the [installed Windows
receipt](https://github.com/nugamak/AIContentFactory/pull/338#issuecomment-7920324630) for the corresponding
package and media hashes. Two real scheduled graphs survived a restart before
their start times. Local Qwen, Wan, Piper and FFmpeg produced two 15-second
masters. A second restart preserved all 14 jobs with one attempt each and
both downloaded files. The four native Edge replays kept the selected
artifact and restored the previous speed. The two test templates and
fictional characters were staged through the local Creative Library API.

The combined candidate needs its own hosted checks and a post-merge check.
Keep these distinct from installed acceptance. The earlier preliminary
profile with an unknown submission outcome remains isolated. The separate
tests and OSS probes do not enable new production providers. #267, #269,
#310, #311 and #339 remain outside this integration. No clean-machine
installation, public release, editorial approval, paid requests or external
delivery are claimed.

## 2026-12-22 · Creative Library and the scheduled Studio graph

[Main after #340](https://github.com/nugamak/AIContentFactory/commit/1ec77d158bfa4340ac615e6cd1b9ebf63fc77cd0)
passed [CI 644](https://github.com/nugamak/AIContentFactory/actions/runs/50874590409).
The next integration candidate preserves the original chain #296 → #298 → #310 →
[#339](https://github.com/nugamak/AIContentFactory/pull/339) at
`e4068477e8366303b832e09e5f810243cd976b45`. Main already contains its #289 base.
Design confirmed the main navigation test covers both the drawer transition
and account navigation. The import test now uses the same loopback client as
the rest of Creative Library. No change to Host enforcement or graph execution.

A local folder requires explicit registration per account. Its private sets
remain references. A matched note can seed an empty draft, never authorize
a render or a publication. Keep the offline gallery and #269 out of deployment.
The acceptance gate is an installed two-account schedule across restarts with
exact Queue and Review links, separate from the design import probe. Record
the checked tree, CI and Windows receipt in the integration PR.

## 2026-12-22 · Closed Windows beta, offline Studio handoff

The candidate starts at `66eb43e59241f167eb91b5bf3ef0ab100832e47f`.
No optional design, local GPU, advisor or research branch is needed.
[Meta Muse Video 2](https://dev.meta.ai/docs/muse-video) has a single-ID JSON create,
poll and content contract. [Model API access](https://dev.meta.ai/help/accounts-and-login/supported-countries)
and [geographic use](https://dev.meta.ai/legal/geographic-use-policy) must be checked
for the actual account before any live work. No access or credentials were tested.
[HappyWan](https://www.alibabacloud.com/help/en/model-studio/happywan-video-generation-api-reference)
requires separate regional configuration and is deferred with remote GPU execution.

- Choose an active account in Providers, connect the simulator and save one immutable
  Studio recipe. Same normalized input on the same account has one operation key across
  all fault settings. Use a distinct test description for each scenario.
- The CPU worker runs a local HTTP mock of `muse-video-2.0` with FFmpeg test media.
  No API key, live transport, cost, publishing route or new model is included.
  The mock receipt binds account, request and operation independently of the client ledger.
  Count `audit_log` rows with `entity_type=muse_mock`, `entity_id=<parent job ID>`
  and actions `create`, `status`, `content`. The accepted POST is durable before response loss.
- The restart case holds until the desktop supervisor changes. Relaunch the same installation.
  The saved AI call ID permits reads only. An ambiguous create without an ID must stop
  pending reconciliation. Neither a Studio replay nor Queue Retry may submit again.
  No live reconciliation or arbitrary graph execution is implied.
- The received file stays a separate owned test source. A normal CPU approval render
  produces the account-pinned Review master with no decision. Verify the SHA of the
  downloaded master against its own receipt. Whole publication remains blocked.
  Source tests cover concurrency, a lost reply, worker reclaim, swapped IDs and exact
  downloads. Keep installed Windows evidence and hosted CI separate in the Draft PR.

## 2026-12-28 · Independent Muse receipts and an offline Windows candidate

Baseline [#363](https://github.com/nugamak/AIContentFactory/pull/363) at
`cd6adb30ff8cac4a695d8fdd669dcc436fc98682`, [CI 686](https://github.com/nugamak/AIContentFactory/actions/runs/52150145249).
The installed tests of #360 and #362 covered separate prepared Windows profiles,
real local media processing and simulated HTTP 429/503. Keep the #356 kit for rollback.

Main branch work on `codex/muse-same-source-recovery`, code
`9ec249b02478f922c6c3a14a9969b08f46c824e0`, addresses the [identical bytes case](https://github.com/nugamak/AIContentFactory/pull/362#issuecomment-8124971410).
On the baseline a second acknowledged operation failed the unique account/source digest
index after downloading the same bytes. In the first local Windows regression check
two different operations produced separate downloadable masters. The other account
used its own source. The combined CI and installed-build results belong in the PR.

- Keep one registered source for the digest in this account. Require the exact MP4,
  the original simulator producer, the original OWN grant at version 1 and both
  independent operation receipts. Never infer permission from a hash match.
- Give each operation a distinct whole run, item, edit, render and Review decision
  boundary. Original records without a stored source ID retain the job-ID binding.
  Reject a mixed or incomplete target. Check the lease before recording a late reply.
- A verified download with incompatible local provenance stops with
  `CHECK_REQUIRED`, `blocking_reason=SOURCE_CONFLICT` and no retry permission.
  A concurrent writer may leave an unregistered copy for existing TTL cleanup.
- Next gate is a combined Windows build with the validated OSS receiver and
  design handoff, subject to their own checks. Verify saved IDs over restart,
  exact Review exports and the manual return path on a separate local profile.
  No live provider, remote worker, account authorization, new weights or release.

### Offline Studio, Queue and Review integration

The integration branch `codex/closed-beta-studio-recovery` preserves the three
original heads on the same baseline. The application candidate is
`73be57f4b43682c4d32f9b83931838f9bd9e7308` before this journal update.

- [Main #365](https://github.com/nugamak/AIContentFactory/pull/365) at
  `8eab849cf294fb65aa9d6dc3aa1b518b015d15bb` handles separate receipts for identical bytes.
- [OSS #366](https://github.com/nugamak/AIContentFactory/pull/366) at
  `bd734640672072b659b1070c17bbf205670dffcf` validates the response, decoded audio and
  video timeline before registration. Respect all Retry-After values.
- Integration change `3e5e9b6a2b85853600c548e61c12ca4123d5f0d6` exposes the first
  interrupted GET as READ_FAILED with the existing queue retry time. The deadline
  is null until a polling window actually starts. No permission to create or
  manually recheck follows from this read projection.
- [Design #367](https://github.com/nugamak/AIContentFactory/pull/367) at
  `ee2ab7f945e1c7645adbcf4abe923d54992a8409` verifies the document and job against
  the account before linking the exact master from Queue. No raw job receipts.
  Missing context leads to the account list of saved tests.
- Windows source checks passed for 66 backend cases with offline FFmpeg and
  simulated HTTP, TypeScript, the production UI build and 30 unit tests.
  A warning about Starlette TestClient remains. Hosted checkout SHAs, installed
  results and remaining acceptance gates are recorded on the integration PR.
- Next verify the packaged CPU workflow on two accounts, full restart, unknown
  response, exact downloads and local handoff of authorized MP4 and WAV files.
  Keep any fault-injected build separate. No live Muse connection, external server,
  automatic approval, publishing, clean-client certification or rollout.

### Final Queue confirmation and saved account state

Integrated [#368](https://github.com/nugamak/AIContentFactory/pull/368) at
`831251603f3f7f29b5669b3258ae60da15329381`, tree
`0fcece1d6c97437aa89e72f53109cd8fa6bb7aca` after
[CI 692](https://github.com/nugamak/AIContentFactory/actions/runs/52162668747).
GitHub recorded #365, #366 and #367 as merged by ancestry. The design owner
reported a refused Draft transition while CI 691 was considered pending.
The integrator verified the successful original and combined checks and the
[installed result](https://github.com/nugamak/AIContentFactory/pull/368#issuecomment-8129309943) and merged the existing combined PR.
No separate transition was attempted on #367. Track the main run
[CI 697](https://github.com/nugamak/AIContentFactory/actions/runs/52170401459)
independently.

- [Controlled failures](https://github.com/nugamak/AIContentFactory/pull/365#issuecomment-8129464401) used a private variant with
  identical bytes and interrupted GETs. The unmodified build reopened all
  three results. [Two manual media paths](https://github.com/nugamak/AIContentFactory/pull/368#issuecomment-8129637400) used
  the installed app with synthetic source files and separate audio markers.
  Confirmed cancellation stopped the local job after ID persistence. A second
  cancellation was a no-op, Retry was blocked and the original remained
  cancelled on restart. Escape lost keyboard focus in this version.
- Branch `codex/closed-beta-queue-confirmation` at
  `97f846b4aaca7d401282ecf071de46621edb207b` before this note integrates
  [#369](https://github.com/nugamak/AIContentFactory/pull/369) at
  `382204db228b29172a2cf1ff83f563be23a00688` and
  [#370](https://github.com/nugamak/AIContentFactory/pull/370) at
  `d3339140c4d431720542ca54e0a9d2a3c8e0ca9b`. The latter supersedes
  the initial version that could briefly show an actionable row from a late
  read. Preserve the job-specific lock and cancel stale list queries before
  fetching the current status. No change to worker admission, API or storage.
- The combined UI passed type checking, production build, 30 unit and
  31 targeted Edge tests, including delayed replies and account changes.
  The delayed transport tests used controlled responses. Require exact hosted
  checks and a packaged CPU profile for the final candidate. Verify held Enter,
  Escape focus, cancellation after saving an ID, account-bound history,
  the saved graph and exact Review bytes after exit. Record checks on the PR.
- Keep #356 and the previous test profile intact. A live provider, an owner's
  server, clean Windows client, credentials, publishing and pricing are outside
  the offline rehearsal.

### 2026-12-28 · Owner video server rehearsal

Base [#371](https://github.com/nugamak/AIContentFactory/pull/371) merged as
`975dd0a0cc0e50b20c80a7f3a101d76c5bd39f24` with
[post-merge CI 699](https://github.com/nugamak/AIContentFactory/actions/runs/52178235009).
Keep that private Windows kit and its data for rollback.

- Branch `codex/server-video-profile` adds [contract P](WORKFLOW_CONTRACT.md#p-account-scoped-video-server-rehearsal).
  Backend `be2e2d549436f3ced6eaa5a4cd0b77194e26a3e6`, UI
  `54dec1fff8ec213aa9db76366a9e16d2a6db20df`. The rehearsal uses the
  existing Studio job, MediaGenerationProvider, CPU worker and Review.
  Profiles stay scoped to an account. No change to deployment, worker gates,
  database schema or publishing. The separate Meta work is outside this PR.
- Four initial API and queue checks passed with the real transport and
  credential store forbidden. Initial RU/EN checks covered a late response
  after switching accounts, saved versions, Queue and Review links. Further
  controls reject ambiguous numeric hosts, profile corruption and mismatched
  file receipts. Review labels local signals and excludes offer checks.
- Record final targeted tests, installed acceptance and CI separately on the PR.
  Require a fresh profile, a held operation across a full Factory.exe restart,
  an unknown submission, two accounts, a second reopen, exact downloads and
  no duplicate requests, jobs or Review decisions. The live server protocol,
  identity, costs and rights remain unverified. No inference or external request
  is part of this test.

## 2026-12-29 · Server simulator recovery on the account switcher baseline

- Integration branch `codex/integrate-kd-381-384` starts from #386
  (`7beb1f56`). It includes #381 (`e3955f67`, CI #712) and its dependent
  #384 (`d2375eb7`, CI #715 after a Web retry). Keep the original branches
  and the #380 Windows kit intact.
- A lost worker between collision recording and queue failure previously
  erased the specific cause. The new job receipt and call settle together.
  A targeted regression reproduced the missing message before the change.
  Reclaim must preserve one create, zero reads and the other account's job.
  Unverified evidence must keep the generic message in both languages.
- Track the combined checkout, installed restart checks, hosted CI and
  merge outcome on the integration PR. Only synthetic provider responses
  are in scope. Real server access and clean Windows acceptance remain open.

## 2026-12-29 · Closed Windows beta, single external rehearsal

- Keep the original #371 archive from main `975dd0a0`, built at
  `3a20b719` with the same tree. Outer SHA-256
  `959ba5f7dd30d078f291a9f83bd8bc3c7afe94a9faf911c5b65973cf3a4f3209`.
  Independent OSS handoff and static checks complete. No clean x64 client
  OS or guest is available, so first install is still open.
- Separate development branch `codex/kd-beta-external-preflight` from
  main `b26f160b` (#404, CI #753). See workflow contract Q. The external
  client is absent from #371. Keep #405–408 independent.
- Disposable SQLite and HTTP simulation, fresh NET worker processes, real
  CPU FFmpeg. Five scenarios passed, including profile restoration after a
  lost acknowledgement, a provider completion with invalid media, a late
  ID after cancellation, lowered cap and a deferred success. Each had
  at most one simulated create. Actual cost stayed unknown. The final
  licensed fixture reached a distinct 15-second master in Gaming. Food
  returned 404. Edge followed Studio to Queue to Review and downloaded the
  exact SHA-256 on a reopened profile. No Review link on either failure.
- No paid execution, publication, real user profile or installed live
  transport. Next accept #371 on clean Windows. Independently validate
  entitlement and approve one specific request before any live run.
  Do not test schedules until a real MP4 reaches Review and the clean
  installation has passed.

### 2026-12-30 · Interruption boundary and handoff

The independent #371 exercise used the unchanged unpacked payload and
embedded interpreter on prepared Windows. Studio to Queue to Review gave
one mock operation and the precise 15 s master (1080x1920, stereo AAC).
The independent download matched SHA-256
`92a2616c93e2dc9b9e9d425d7598cd5d562354e45ba04a6f3448942ebe5ff1ed`.
No installer launch on a clean Windows client is claimed.

In the development checkout the standard CPU installer can explicitly
select the isolated session without adding ASR. A separate local exercise
used the locked runtime dependencies, a synthetic grant and a private
profile. Browser reply loss after enqueue, then 429 on status and 503 on
content preserved one job and one simulated create through four processes.
Read intervals exceeded the 17 s and 16 s floors. For an abrupt exit after
the POST and before receiving an ID, the previous code retained SUBMITTING
after recovery. Cover this and the late acknowledgement race in
`tests/test_studio_meta.py`. No permission to spend is implied.
