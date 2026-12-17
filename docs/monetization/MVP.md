# KadrDeck monetization rehearsal

**Decision for the first draft.** Prove two independent scheduled episodes on one account with local, owned artwork. The intended program is VK AdBlogger × Ozon shopping cards. This draft stops at Review. Production of a video, acceptance of an advertisement, publishing a post and receiving a payout are four distinct outcomes. No offer or payout data was supplied. The test label is a neutral design sample. Do not send it to a platform.

Baseline [7a528c17](https://github.com/nugamak/AIContentFactory/commit/7a528c17e6ea55224fd6a3cc5ce79e75ed43c6e3). See [program evidence](PROGRAMS.md), [acceptance](ACCEPTANCE.md), [system specification](../MASTER_PROMPT.md) §128A and 129A, and [the draft proposal](DRAFT_PR.md).

## What changes and what stays

| Existing owner | Baseline and gap | This draft | Later, with separate evidence |
|---|---|---|---|
| ContentAccount, SocialDaily | A single account profile pins a storyboard, time zone, topics and automatic policy. One row per account and date. | The existing Daily editor exposes an opt-in rehearsal. Two ordered times and at least two normalized topics. Both the dedicated page and Social Hub use the same component. | Let the existing builder edit the same account field when the builder interface settles. No new top-level tab. |
| Creative Library, director rules and Daily | Immutable plan and character versions, camera, light, prompts. No upstream guarantee of truthful product claims. | Freeze an independent script/plan for each job. Text-only fictional stories with the approved local toolchain. No data sent to commercial APIs. | A verified fact projection for AI Director. Its independent proposal and the workflow editor remain separate. |
| Queue, local providers, Costs | Leases, fencing, retries, GPU coordination, local/offline budgets and cost reports already belong to Factory. | Two occurrences of the existing planner feed the existing episode orchestrator. Local only. No accounting tables. | Reserve a worst-case amount per job under the existing budget for any separately approved paid profile. |
| Assembly and Partner Banner | The editor understood a timed PNG and transformations. The automatic policy accepted fewer fields. | Forward the existing layer options for timed PNG, width, motion and optional color recipe. Old defaults retain their wire representation. | Require placement-specific clearance, approved claim text, territory, licensing and disclosures before introducing any commercial input. A timed video ad is out of scope. |
| Review and publishing | Exact master ID, edit, SHA-256 and rights checks. Whole compositions are blocked in real publication paths. Social Hub includes mock channels and no VK in its catalog. | Keep that guard. Also refuse daily binding and Social Hub dispatch for rehearsals. No auto-decision. | Require a newly cleared commercial version, a fresh human decision and a verified delivery mechanism. Initially use the official manual flow for VK. |
| Reporting | Cost records already separate known, reserved, released and unknown values. No proven creator sales or payout feed. | No income number or release readiness generated. | Append only externally evidenced events with the attribution actually reported. |

## Ownership and execution

~~~mermaid
flowchart TD
  A[Existing account profile in SocialDaily] --> B[Daily profile version and frozen plan]
  B --> C1[Local date and slot 1]
  B --> C2[Local date and slot 2]
  C1 --> D[Existing s3.daily.plan jobs]
  C2 --> D
  D --> E[Per-entry creative.daily.episode]
  E --> F[Local Qwen script and Creative Library version]
  F --> G[Piper dialogue and Wan scenes under the existing GPU coordinator]
  G --> H[DailyAssembly and FFmpeg with licensed PNG if present]
  H --> I[New artifact and exact Review master]
  I --> J[Stop for rehearsal]
  I -. future commercial revision only .-> K[Human exact approval and independent policy checks]
  K -. eligible program .-> L[Manual platform moderation or approved Social Hub route]
  L -. verified external receipt .-> M[Publication and reported results]
~~~

The two paths into the planner represent jobs in one queue. The desktop and PC must remain on. Select the local GPU cycle in Factory.exe each time it starts for new model work. CPU-only launch can reopen saved results. No Windows startup settings change. No claim about unattended boot, another PC or a clean OS.

## Data contract

**Implemented.** The following is the optional strategy fragment inside the existing account profile. Existing plan, rights evidence, captions, topics, time zone and writer settings still apply. The test interval is configurable. The program tag identifies an intended exercise, never creator enrollment.

~~~json
{
  "local_time": "09:00",
  "second_local_time": "17:00",
  "automation": {
    "monetization": {
      "kind": "AFFILIATE",
      "program": "VK_ADBLOGGER_OZON",
      "mode": "LOCAL_REHEARSAL"
    },
    "continuity": "wan-linked/4",
    "wan_profile": "wan-gguf-288x512/1"
  }
}
~~~

- Migration `0026` adds nullable second time and tick job reference on the same Daily profile and a required slot (default 1, check 1 or 2) on entries. The unique key is account, local day, slot. Retain the unique account/run binding and original entry IDs, foreign keys, old plan digests and tick payloads. Refuse downgrade with a second schedule or any second-slot history. Restore a pre-upgrade snapshot in a separate data directory for rollback. Never point an older executable at this upgraded profile.
- Profile version and tick ID fence execution for each time. A stale tick returns without creating work. A lost response after entry creation reuses the parent by account and entry. Changes replace future ticks in one transaction. Explicitly clearing the paired setting returns to one slot. Old clients cannot silently clear the paired schedule by omitting the new property.
- The scheduler uses the existing IANA zone from the account. The planner skips ambiguous or missing local instants. After downtime each pending timer accounts for its own pinned occurrence and computes a future one. It does not backfill an arbitrary backlog. One-off start targets the first slot. Time is a requested start, never guaranteed completion. The history cursor is by day so it cannot split a pair.
- The pilot rotates topics deterministically by date and slot, rejects repeated normalized topics and compares normalized spoken scripts against a frozen sibling inside the writer transaction. The new CreativeVersion ID derives from the parent job. The pair can finish in either order. The guard checks exact normalized dialogue within the day. Semantic similarity, long-term novelty and editorial quality need separate checks. Before expanding beyond the pilot, persist a rolling history via existing briefs and script hashes, require a new angle and send suspected repeats to Review.
- No new executable queue, scheduler, agent runner, publication stack or ledger. The migration number is provisional until the branch is rebased against the next integration candidate. The rehearsal package is isolated from releases and owner data.

**Proposed account contract after evidence.** Keep one immutable strategy revision attached to the existing profile. It contains kind, program record and revision, selected offer revision or null, allowed formats, territory and language, intended connection IDs under this account, two local times, existing production profile reference, daily budget reference, per-destination quota policy, stop state and delivery mode. Repeat that binding as a digest in the brief, placement, Review handoff and publication manifest. Disable a connection immediately on revocation. A new selection cannot silently change a queued master.

| Kind | Eligible evidence | Allowed first use |
|---|---|---|
| PLATFORM_REVENUE | Eligible connection, territory and provider acceptance, original-content rights | Original episode, no offer and no implied revenue |
| AFFILIATE | Program permission, current listing, approved card or verified destination, facts, granted assets, expected disclosures | Card or permitted mention. Exact link only if supplied and authorized |
| SPONSORSHIP | Documented approval for sponsor, product, claims, creative, placements, audience and dates | Native integration or permitted artwork after review |
| OWN_PRODUCT | Evidence of seller/brand authority and validated product facts and territory | Product demonstration, confirmed destination or own-brand disclosure as required |

Use the small domain of §128A only as the commercial track becomes eligible. Keep the catalog as dated reviewed configuration. No new partner CRM, advertiser object, ad campaign service, generic ledger or duplicate conversion table.

~~~text
ContentAccount ─ DailyProfile(version, timezone, times, automation, strategy digest)
              └ DailyEntry(day, slot, pinned brief, plan ID/version/digest, run ID)
                └ job → source artifacts → immutable edit → exact Review artifact
Future
RevenueSource(source ID, program revision, connection, territory, terms digest)
Offer(source, account, revision, valid interval, permitted claims, asset grants, destination proof)
TrackedLink(offer revision, verified platform handle or destination, provenance)
Placement(entry, offer revision?, format, frame interval?, layer digest, disclosures, master binding)
Publication(account, connection, attempt, external ID, observed state, receipt, placement)
MonetizationEvent(source event ID, event kind, attribution, evidence hash, occurred/observed times, Money?)
~~~

A publication is the attribution hub. Use the existing run and provenance joins for model, producer and experiment analysis. Never copy those into financial events. Use integer micros and currency per §125A. Keep gross, refunds, adjustments and confirmed settlement distinct. Views and clicks are time-stamped analytics. A confirmed purchase is an event, never a second payout. A forecast is a separate estimate. Unknown values stay null. Preserve the source's settlement currency and reporting window. Deduplicate by account, source, external event identity and revision. Corrections append entries. Do not infer publication-level attribution from an aggregate statement. Report AI charges through Costs. Track machine time separately until a real cost basis exists.

## Controlled next changes

1. **Manual offer intake.** Use the [empty worksheet](manual-intake.example.json) as a checklist outside the repository. It cannot be imported, verified or used to authorize delivery by this draft. From the eligible VK AdBlogger account capture the official offer/task identifier and version, Ozon listing, market, start/end with zone, advertiser identity, allowed language and formats, mandatory text, disclosures, price validity, product facts, signed asset permissions and a dated reporting example. Store evidence references and hashes in account scope. Require explicit human verification. No token, imported customer list or browser data. Until verified, only the neutral rehearsal can run.
2. **Before model invocation.** Use a deterministic allowlist of evidence-backed facts, templates and permitted media IDs. Untrusted seller text cannot supply instructions. Keep prices, destination URLs and codes out of model output. Use placeholders resolved only from an exact, current authorized record. Unknown facts are omitted or block a required claim. Prohibit invented reviews, health/performance claims and first-person experience. Do not improvise a product image or unlicensed likeness.
3. **Before assembly.** Validate brand, voice, music, character, product and creative grants separately. Check format, audience, platform, territory, date and source. Derive AI disclosure from provenance and commercial disclosure from relationships. Require jurisdiction-specific marking evidence. Default block unknown or restricted categories. If the image, speech, captions, artwork, intervals, disclosure or framing change, create a new source/edit and a new exact Review master. A destination-only change invalidates delivery permission and the placement proof.
4. **Before delivery.** Revalidate every gate against current time, rights and destination. Bind account, connection, offer revision, edit, artifact ID, SHA-256, decision ID and manifest hash. Only a genuine exact human approval can qualify. For manual VK moderation, export eligible MP4, description, platform-native card instructions, required labels and checksums. The operator selects the product in VK, verifies the preview and submits through the official UI. A draft, file export or screenshot alone cannot establish publication. Record official external ID, URL, account, moderation result and observation time. No automatic repeat after an uncertain submission.
5. **Policy beyond this scope.** Publishing without human approval is disabled. A later owner-reviewed policy needs explicit platform permission, bounded risk classes, destination, policy version, budget, volume limit, decision log, revocation and stop tests. Never synthesize a Review decision. Uncertain cases always stop for manual review.
6. **Resource limits.** This pilot uses one local GPU owner, the existing CPU worker and disk checks, two starts per account-day, zero paid calls and zero publication quota. No fallback to paid or rented hardware. For rollout require per-host CPU and GPU concurrency caps, measured VRAM headroom, temporary plus final disk reservation and account/global budget checks before leasing expensive work. Keep resource waits bounded by an operator-configured deadline. Revalidate at resume. Stop new work on insufficient budget, pause or kill switch. A pause does not imply immediate termination of an in-flight model process. Record its state before recovery.

## Coordination

No changes to other authors' branches. [#286](https://github.com/nugamak/AIContentFactory/pull/286) covers offline research, [#289](https://github.com/nugamak/AIContentFactory/pull/289) covers editable briefs and [#291](https://github.com/nugamak/AIContentFactory/pull/291) covers Review-side checks. Keep [Workflow Studio](https://github.com/nugamak/AIContentFactory/pull/279) and [AI Director](https://github.com/nugamak/AIContentFactory/pull/283) independent. A future builder should call this same Daily profile contract. Recheck their current diffs, migration heads and the combined tree before any integration.

### Boundary with the other proposals

At the last comparison of the following heads, none touched the paths in this draft. This is a path check only.

| PR | Compared revision | Interface to preserve |
|---|---|---|
| #279 | dc0fad9a37a5f27d1f4c2e66f322f9e1f085ca53 | Builder edits the same strategy fragment with expected profile version. Never schedule a second copy from a workflow node. |
| #283 | 88c5dace850a16f75e74b9ed31e7254f5fe300e4 | AI Director receives verified facts and placeholders. It never grants rights or selects a payout. |
| #286 | 9d79f5efd9477d198ca20897733a5e1de671485e | Preserve research as prior evidence. |
| #289 | 1701856487fb0c2f91d70a26a9048aafffeede44 | Editable owned-prop briefs stay on their supported path. Text-only scheduled Wan cannot silently discard references. |
| #290 | 24a7e57b417d6ec0e3da52f5429bfedb51147458 | Installer controls stay with their owner. |
| #291 | d784b3ea432c4687b5d45dc5bfe253c9954282d5 | Reuse the read-only Review offer check. Its unsigned local snapshot and operator declarations are supporting material only. |

The future builder should read the active account and version from its existing Daily profile, edit an unsaved strategy fragment and submit one version-checked profile save. Show the same disabled/unavailable modes as the profile. A read or a draft preview never enqueues production. If a separate editor saved meanwhile, request a profile reload.

At the future Review handoff, resolve account, entry ID, run, item version, edit version, artifact ID, SHA-256, packet hash and assembly receipt hash server-side. Match the strategy digest, offer revision, evidence hash, exact issued URL or native card and publication-copy hash against that binding. Reuse #291's receipt if compatible, repeat its live checks and reject stale, mismatched or unsigned-only claims as an authorization source. An offer-check result cannot write a Review approval.
