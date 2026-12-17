# KadrDeck workflow decisions and evidence

This is the shared boundary between production, OSS qualification and design. The
[specification](MASTER_PROMPT.md), especially §§84B and 128A, still applies.
Record exact candidate results on the corresponding PR. A route or a model
file alone is not evidence that a worker produced an artifact.

## A. Reconcile independently

- [#292](https://github.com/nugamak/AIContentFactory/pull/292) owns schema 0026,
  fixed slot keys and the owned-artwork rehearsal. [#293](https://github.com/nugamak/AIContentFactory/pull/293)
  owns the loopback guard. Both have separate Windows, Ubuntu and browser checks
  on 8cd4adaa. Retain the host-aware test client in subsequent integrations.
- Rehearsed [#279](https://github.com/nugamak/AIContentFactory/pull/279) dc0fad9,
  [#294](https://github.com/nugamak/AIContentFactory/pull/294) 0fd6e39 and
  [#283](https://github.com/nugamak/AIContentFactory/pull/283) 88c5dac in that order.
  On the same main, local tree 436b6a9416f620281c94a4c4dd33850f7ffe8a9d passed
  build, 16 graph/Director checks and seven Edge route cases with fixture APIs.
  Director is a standalone study. Keep the opt-in route and the separate navigation work.
  Recheck the combined hosted tree and owner design scope before promotion.
- [#286](https://github.com/nugamak/AIContentFactory/pull/286) and
  [#295](https://github.com/nugamak/AIContentFactory/pull/295) are evidence.
  [#289](https://github.com/nugamak/AIContentFactory/pull/289) → [#296](https://github.com/nugamak/AIContentFactory/pull/296)
  can supply editable briefs. A reference-bound composition cannot silently become
  a direct text-only Wan scene. [#291](https://github.com/nugamak/AIContentFactory/pull/291)
  checks placement evidence and grants no publishing authority.

## B. First executable projection

Use the ordered Studio story ports. There is exactly one successor per step.
The only accepted path is idea → script → frames → video → voice → edit → review.
The port types are brief, script, shots, takes, voiced and master. Reordering,
extra fields, commands, adapters and runtime URLs from clients are invalid.
Visual positions and grouping have no production meaning.

An active owned-artwork Daily profile supplies the two times, IANA zone, topics,
original PNG and use evidence, frozen Russian 9:16 ShotPlan, one fictional
character and a pinned Piper voice. Only three direct five-second shots qualify.
The profile digest covers the rights evidence, model options and rendering policy.
Qwen writes new lines and actions. Wan uses linked shots. The PNG is a timed
overlay, not a conditioning input. External provider budget is zero.

GET /api/accounts/{slug}/social/daily/story-workflow checks the active profile
and returns a proposal with an account- and revision-specific digest. POST to
the same endpoint confirms the allowed steps, quote and cost ceiling. Append a
daily_story CreativeVersion keyed by the source plan. The same confirmation
returns the same pin. It creates no job and never changes an existing entry.
The stored plan pins card and character versions. The existing model runtimes
check their own manifests. A quote is not a GPU reservation.

## C. Director

Keep the existing Qwen plan proposal, per-scene edits, director controls,
compiler and Creative Library version checks. The proposal is data. Show the
diff against the source revision, validate consent and cost, require an explicit
operator action and reject stale edits. No Studio demo output is executable.
A multi-action assistant with model selection and correction is still open.

## D. Template to Autopilot

On Daily, use the owned-product profile and expand Episode template. Review the
plan, times, product and cost. Save and bind to the existing schedule. Run for
one selected day using the first slot or let both original timers fire. Opening
or saving the template never creates an additional timer. The original profile
already runs when enabled. Editing it detaches the template from future entries.
A browser layout copy never carries a production binding.

Both paths pin the same version in the entry, parent job and generated brief.
Queue owns leases, cancellation, recovery and stage receipts. Daily owns the
per-day slot, linked scene order, script freeze, assembly and handoff. The
worker rechecks ownership, policy and the stored template. Review owns the
exact output. WHOLE_PUBLICATION_UNAVAILABLE remains in force. This route
ends at local download. Keep Factory.exe and the machine running, reselect
the local stages on restart. No Windows startup service is implied.

Acceptance requires repeated manual confirmation with one job, two scheduled
masters, restart and byte-checked download, distinct accounts, and negative
rights, cap, revision and graph tests. The SQL tests cover real queue records
and simulated time. See the PR for installed-app evidence and any gaps.

## E. Selective changes

Keep the existing Daily assembly selection and immutable edits. Check actual
source and voice receipts. A changed input, model, seed, renderer or dependency
invalidates a cache hit. Linked Wan frames can invalidate later scenes.
Reassemble only after confirming the change, then require a fresh exact Review.
Independent take reuse needs artifact-level proof. No automatic paid retry.

## F. Project context

Keep Creative Library as the only editor. The pinned plan digest includes
identity, voice, cards, references and direction. The workflow retains the
original character revision, product digest, policy and topic sequence.
A later draft cannot rewrite these. Locations, product claims, pronunciation
and brand evidence outside the pinned plan still need explicit bindings.

The read-only story context is projected from the workflow pin, entry, original
parent job and Creative Library version. It shares the production packet hash.
The source plan is distinct from the generated episode. Before the writer freezes
a plan, the document says TEMPLATE. After the transaction it says FROZEN_EPISODE.
Each document has a separate context digest. It contains scene IDs, spoken lines,
camera and light settings, card versions, the fictional cast, voice ID and timed
PNG identity. A linked video is not a visual reference to this PNG.

Download the JSON next to the existing production directions in Daily. Recheck
the account, product bytes, cast, plan and policy even for a historical read.
Do not export a raw grant, provider settings, the other slots’ topics, or a token.
The context cannot confer rights, authorize a transfer or be run as an instruction.
Per-take voice recipes and WAVs remain in the job evidence. Brand claims,
pronunciation dictionaries and location assets need their own versioned sources.

## G. Agent and Skill boundary

After execution acceptance, qualify one versioned planning instruction with
a bounded context, one Qwen model, a typed response and no spending authority.
Untrusted Skill data cannot expand tools, read credentials, run commands,
approve, or publish. No general agent runtime is included in this change.

The candidate is a single account-owned CreativeVersion for a scene instruction.
Use the existing Qwen scene request, current model digest, explicit scene and
source revision, no tools, zero external budget and a three-field text response.
Record the Skill revision and digest on the existing job. Never place secrets or
evidence in the context. Test stale versions, changed permissions, cross-account
IDs, malformed text, attempted tool escalation and replay before enabling it.
This is pending stable Studio execution. No Skill is enabled by this document.

## Qualification ledger

| Stage | Verified slice | Boundary and next check |
| --- | --- | --- |
| A | Separate #292 and #293 checks. #300 uses the reconciled #279 and #294 routing, without #283. | Keep #299 navigation in its own track. Check the joint hosted checkout before promotion. |
| B | [#297](https://github.com/nugamak/AIContentFactory/pull/297) passed [CI #591](https://github.com/nugamak/AIContentFactory/actions/runs/50060130911). | Closed lane only. No user-defined execution or paid fallback. |
| C | [#305](https://github.com/nugamak/AIContentFactory/pull/305) compared a scene and rejected stale confirmation in Edge with a simulated reply. | Confirm against the real model. #303 covers a different single-image request. |
| D | Windows installation of #300 with #301 produced one exact master on tree d6d3c6f39001ea2f9fefb12fd7edcc4485943432. Reopening the template returned the same manual job. | Use the [#300 record](https://github.com/nugamak/AIContentFactory/pull/300) for the two timed outputs and restart. Treat #298 recipes as authoring inputs until validated for this lane. |
| E | [#304](https://github.com/nugamak/AIContentFactory/pull/304) on a copy of the manual episode reproduced segments 1 and 3 and re-encoded 2. PCM matched. | Edge and real CPU workers. A caption edit proves no Wan regeneration. It does not prove that replacing a linked shot preserves the next seed. |
| F | Seven server tests. A local API read on a copy of the generated plan 12719372 returned the same context twice and denied the second account. | Check the packaged download and keep historical access tests. No second editor. |
| G | Planning boundary only. | Gate on the installed and hosted results. Keep instructions inert until explicitly confirmed. |

Keep publication and exact owner decisions outside these tests. The OSS #295
spot and #302 transcript work are separate acceptance tracks. Neither enables
new advertising or upload capabilities here.
