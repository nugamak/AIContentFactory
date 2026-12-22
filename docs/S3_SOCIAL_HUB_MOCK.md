# Social publishing workspace

Open **Connections**, choose a Factory account, then open **Social networks**. Add a local test destination by platform and external ID. The form shows its required scopes, simulated quota and live prerequisites. The same platform can have several destinations. Each grant belongs to exactly one Factory account.

Select the current approved master. Enter a separate caption for each destination and a local date and time in the account's IANA time zone. A nonexistent or ambiguous time at a daylight-saving transition must be changed. Scheduling fixes the clip, edit, master artifact, SHA-256, rights revision, approval decision, grant revision, audience account, text and UTC time in the job manifest. The offline adapters accept MP4 up to 16 MiB and short captions up to 120 characters. These are local exercise limits.

The dated agenda and business Queue show each attempt. A regular PUB worker can execute a due mock job. The **Simulate** control uses the same lease and checks. A future job waits for its due time. The worker checks the active account, current rights, exact approval, digest of the master bytes, grant and local quota before dispatch. One mock submission consumes one of ten daily slots per account and platform, counted at the start of dispatch in UTC. Mock cost is zero. Live prices and remaining quota are separate.

A repeat with the original request ID and body returns the original job IDs. Ambiguous delivery reserves the destination until evidence resolves the original attempt. The UI offers no resend for that outcome. A confirmed local receipt starts with `mock:`. Historic YouTube entries identify their quota credential provenance and X operator receipts retain their local origin.

### Storage and operation

Migration `0018` follows Creative Library `0017` and S3 `0016`. It adds local account grants, request replay records, per-item destination reservations and an attempt journal to the Factory database. Queue timing, worker leases and cancellation belong to the existing jobs table. Use the normal backup before upgrading. A populated Hub ledger blocks downgrade to protect evidence.

The account-scoped API lives under `/api/accounts/{slug}/social`. Read the workspace with GET, manage mock grants with PUT `/connections` and POST `/connections/{id}/revoke`, and create a plan with POST `/plans`. Due simulation and cancellation accept POST `/jobs/{id}/simulate` and `/jobs/{id}/cancel`. The active Hub offers in-process simulations for X, YouTube, Instagram, TikTok, Threads and Bluesky. Actual OAuth, platform approval, pricing and one owner-approved real post have separate acceptance gates.

The two Edge suites exercise fixture responses and an independently seeded local Factory backend. The latter uses a loopback base URL, a disposable database, the approved synthetic artifact ID in `SOCIAL_UAT_ARTIFACT` and its SHA-256 in `SOCIAL_UAT_SHA`. See `frontend/review-e2e/social-hub.spec.ts` for the scenario.

### Templates, bulk schedules and changing a time

Check the destination's identity, grant revision and diagnostic result in Social networks. A local grant can be revoked or reconnected. Each platform has its own supported settings. Save an account-specific template to reuse its text and settings. Existing jobs keep their original copy when a template changes or is archived.

Open the portfolio planner from Connections. Choose each account's master, destinations, text and local time. Preview the selection, then confirm the same selection within 15 minutes. The server verifies the digest of the entire selection and checks current approval, rights, grants, media and time zones again. A failure for any account rolls back the batch. Replaying a confirmed selection returns its original job IDs.

A future job can be rescheduled while it is queued and unclaimed. Its history identifies the cancelled job and its replacement. If permissions or approval have changed, the original schedule stays intact. Check the attempt history before responding to an unknown outcome. Mock receipts carry a local ID. Provider links require separately recorded evidence.

To exercise the full portfolio locally, point `FACTORY_FFMPEG_DIR` at a directory with FFmpeg and ffprobe and set `FACTORY_REQUIRE_FFMPEG=1`. Run `python -m pytest -q tests/acceptance_social_portfolio.py --junitxml=portfolio.xml`. This explicit scenario renders ten 15-second approved synthetic masters in disposable storage. It schedules them together, runs the regular PUB worker, reopens the API, and checks receipt uniqueness, account isolation, quota and replay. The JUnit suite properties hold each account's mock receipt and manifest digest.

### Daily production

Select a pinned Creative Library shot plan for each account, set its local daily time and enter its topics. The existing CPU queue prepares dated briefs and rotates topics. A local FFmpeg preview shows the 15-second shot timing. Generating character performances and voice would require a separate provider. A recurring time skipped by a clock change is handled by the daily scheduler's local-time rules.

To continue, use an account-owned source in Ingest and Review, or explicitly bind an existing run after confirming its source digest. Render the desired version, view its master and approve it in Review. Bind that exact master to the brief before planning publication. Reference consent and source rights still apply when scheduling and dispatching. An operator must select the actual publication destinations.

Revisions `0019`, `0020` and `0021` follow `0018`. They preserve versioned account templates, daily profiles and briefs, and bulk confirmation evidence across restarts. Take a normal database backup before upgrading. The API, render workers and mock publishers use the existing Factory queue and database.

### Recent videos by destination

`GET /api/accounts/{slug}/social/ready-videos` returns the account slug, IANA timezone and
the local destinations with up to three distinct master versions each. A card requires an
explicit S3 schedule event and a matching account, connection, platform, external ID,
run, item, edit payload and master digest. Operator receipts lacking this binding are
excluded. A newer delivery for the same tuple replaces its delivery status only.
The master commit timestamp orders cards, with artifact and edit IDs breaking ties.
Unavailable files keep their position. No background job or approval is created.

Each video includes `item_kind` from the saved edit, `edit_version_no`, `format` (mp4),
measured dimensions and duration when available, and a project (the linked Daily entry
or the owning run). `review_state` is null for a superseded edit or a decision without
the exact master. Only a current whole composition supports the pinned Review link
with `exportEdit` and `exportMaster`. For clips, the ordinary run and clip link opens
the current edit. Read the selected MP4 through the existing approval-render route.

Delivery is explicitly `MOCK`; `SCHEDULED` projects a queued attempt. A completed
simulation has no live confirmation time. The optional relative poster URL resolves a
single local frame on demand after checking the same assignment and Review file.
Missing FFmpeg or a failed poster does not change delivery, approval or media.
