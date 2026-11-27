# Social publishing workspace

Open **Connections**, choose a Factory account, then open **Social networks**. Add a local test destination by platform and external ID. The form shows its required scopes, simulated quota and live prerequisites. The same platform can have several destinations. Each grant belongs to exactly one Factory account.

Select the current approved master. Enter a separate caption for each destination and a local date and time in the account's IANA time zone. A nonexistent or ambiguous time at a daylight-saving transition must be changed. Scheduling fixes the clip, edit, master artifact, SHA-256, rights revision, approval decision, grant revision, audience account, text and UTC time in the job manifest. The offline adapters accept MP4 up to 16 MiB and short captions up to 120 characters. These are local exercise limits.

The dated agenda and business Queue show each attempt. A regular PUB worker can execute a due mock job. The **Simulate** control uses the same lease and checks. A future job waits for its due time. The worker checks the active account, current rights, exact approval, digest of the master bytes, grant and local quota before dispatch. One mock submission consumes one of ten daily slots per account and platform, counted at the start of dispatch in UTC. Mock cost is zero. Live prices and remaining quota are separate.

A repeat with the original request ID and body returns the original job IDs. Ambiguous delivery reserves the destination until evidence resolves the original attempt. The UI offers no resend for that outcome. A confirmed local receipt starts with `mock:`. Historic YouTube entries identify their quota credential provenance and X operator receipts retain their local origin.

### Storage and operation

Migration `0018` follows Creative Library `0017` and S3 `0016`. It adds local account grants, request replay records, per-item destination reservations and an attempt journal to the Factory database. Queue timing, worker leases and cancellation belong to the existing jobs table. Use the normal backup before upgrading. A populated Hub ledger blocks downgrade to protect evidence.

The account-scoped API lives under `/api/accounts/{slug}/social`. Read the workspace with GET, manage mock grants with PUT `/connections` and POST `/connections/{id}/revoke`, and create a plan with POST `/plans`. Due simulation and cancellation accept POST `/jobs/{id}/simulate` and `/jobs/{id}/cancel`. The active Hub offers in-process simulations for X, YouTube, Instagram, TikTok, Threads and Bluesky. Actual OAuth, platform approval, pricing and one owner-approved real post have separate acceptance gates.

The two Edge suites exercise fixture responses and an independently seeded local Factory backend. The latter uses a loopback base URL, a disposable database, the approved synthetic artifact ID in `SOCIAL_UAT_ARTIFACT` and its SHA-256 in `SOCIAL_UAT_SHA`. See `frontend/review-e2e/social-hub.spec.ts` for the scenario.
