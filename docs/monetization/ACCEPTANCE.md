# Acceptance plan and boundaries

**Environment.** Dedicated Windows account fixture and local GPU session. Local operations only. Use separate copies of the database, a new installation directory and synthetic or owned sources. No input from a real ad campaign. Do not copy model files or credentials to a release bundle. Keep existing product profiles and main untouched.

## Repeatable checks

From an existing isolated project environment with the normal FFmpeg test prerequisites, run the focused groups in the repository's test harness.

~~~text
python -m pytest -q tests/test_daily_slots.py tests/test_daily_episode.py tests/test_social_daily.py tests/test_daily_assembly.py
~~~

Also run the eight updated head-revision cases for Instagram, migration 0006, 0007, 0010, bound sessions, rights, channel selection and Social Hub. Use the existing frontend workspace with a loopback server and BASE_URL set to it.

~~~text
npm run build
npm run test:e2e -- daily-rehearsal.spec.ts daily-episode.spec.ts
~~~

Use a clean index and a separate output directory for the Windows test package. The installer is an engineering check only. Never install a rehearsal package over an owner profile.

| Check | Expected outcome | Evidence type |
|---|---|---|
| Upgrade and downgrade | Keep prior slot-one IDs, version pins, links and tick jobs. Integrity and foreign keys pass. Refuse any downgrade that would remove second-slot history. | SQLite/Alembic |
| Stale profiles and repeat save | Same request returns same profile. A legacy client cannot silently erase the second time. Reject unknown monetization keys, live mode, missing policy, repeated topics, reversed times and obvious URL inputs. | FastAPI and SQL |
| Two scheduled jobs | Two entry IDs and two orchestrator IDs for one account-day. Future timer for each. Manual launch for the same day returns slot one. | Queue and Windows run |
| Lost acknowledgement | After durable handoff and worker loss, reclaim the lease and replay. No third parent. A stale delivery returns PROFILE_CHANGED. | Queue with process-loss simulation |
| DST and history | Skip ambiguous and nonexistent local instants for the affected time only. Pagination keeps complete days even with two entries. | Deterministic dates and 102 rows |
| Stop conditions | Respect configured pause and existing kill gate. Cancel both future ticks. Never publish from rehearsal. | Real SQL and injected stop signal |
| Duplicate dialogue | Case/punctuation-normalized identical lines with different proposals cannot trigger a second render. Distinct content remains independent. | Freeze transaction with fixture proposals |
| Banner | Rights, digest, width and motion survive profile save. Grant and artifact access are account scoped. Verify actual motion and transitions independently from the configuration. Exercise immutable earlier cuts. | FFmpeg, API, profile test |
| Two-second MP4 | Generate a valid two-second test chart. Reject as an image. Register as a video. Refuse as a banner and reject unknown video insert fields before scheduling assembly. | Real MP4 and API |
| UI | Opt in at 390 px, prevent invalid saves, persist and reload, turn off explicitly. Existing one-slot and both entry points still work. | Browser with intercepted API responses |
| Review | Different run, item, edit, master and SHA for each slot. Wrong account gets 404. Watch each MP4 and compare downloads with stored artifact hashes before and after restart. | Packaged app and real local API |
| No side effects | No publication, attempt, review decision or paid AI record. No new generation on restart. No live integrations. | Database and launcher logs |

## Windows exercise

1. Start a copy of the isolated package via Factory.exe. Use the existing local GPU mode with a known fictional character, Russian Piper voice, an existing three-shot 9:16 template, owned artwork and a disposable account database. Leave network publishing and simulation disabled.
2. In Daily, enable automatic assembly, select the local VK + Ozon rehearsal, and save two distinct topics and two future times on the same account-local date. Use two-minute spacing to force competition for the same GPU. Enter a truthful local-use rights basis. Set the test PNG interval to [4,6) seconds, maximum width 65%, slide/fade, and verify persisted settings after reload. Save once, never manually start a slot.
3. Observe scheduled jobs and real children. Record the Qwen model and seed, per-entry script digest, plan ID, version, SHA, three workflow hashes, returned media digests, voice recipes, captions, assembly manifest and Review proof. Sample dedicated GPU memory usage for the device. Distinguish it from per-process metrics and electricity cost.
4. Independently re-render each assembly on a copy without the test layer, holding the three takes, speech tracks, captions and cadence constant. Compare decoded audio, ROI differences before, during and after the graphic and the movement across the scene boundary. Derive time coordinates from each file. A successful overlay does not prove a separate video insert.
5. Open both exact masters through Daily. Play and download both. Verify the Review URLs and database bindings plus a different account's refusal. Close the desktop, reopen in normal CPU mode and repeat retrieval only. Confirm stored job IDs, attempts and artifact hashes. Test evidence is local and excludes private accounts and media from source control.

## Before the first commercial use

All rows below remain gates, even when the offline exercise passes.

| Negative or live case | Required result |
|---|---|
| No current verified offer, wrong territory, expired product or amended terms | No commercial input, delivery or assumed revenue. Create an exception with the evidence needed. |
| Unknown claim, testimonial, price, URL, code or product image generated by a model | Reject. Resolve only pre-verified IDs, time-bounded facts and rights. |
| Revoked owner, brand, voice, music or partner permission | Recheck at assembly and release. Refuse the affected work. Keep independent eligible jobs running. |
| Gambling, restricted jurisdiction, YouTube ad break, promotional TikTok overlay or missing labels | Refuse that format. Manual mode cannot be used to circumvent a restriction. |
| PNG, dialogue, mark or edit changes | Create a new artifact, invalidate the old delivery proof and require an independent review decision for the new exact version. |
| Same content assigned to another destination | Revalidate platform, account, commercial rights and destination-specific authorization. |
| Unknown submission outcome | No repeat. Collect a verified platform receipt or request human reconciliation. |
| Duplicate report, refund, currency mismatch or missing attribution | Append corrected evidence, deduplicate replays, split currencies and preserve nulls. Never count purchase and payout twice. |
| Exhausted disk, unavailable GPU, deadline, paused channel, missing quota or unknown price | Defer or block before commit. No silent downgrade to a paid provider. |
| Approval-free policy | Absent and disabled. Requires new architecture review, adverse-case tests, platform permission and owner acceptance. |
