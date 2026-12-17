# Review an offer against a saved master

## Scope

Start with the exact current master selected in Review. Open **Rights, offer and link**. **Check master and rights** reads the current edit, technical check, source attestation and master bytes. For Daily it also resolves the saved production packet and assembly grants, including a partner banner when present. Source and receipt records describe local provenance. They cannot establish commercial eligibility.

Enter the program, placement, offer IDs from the program and the brief, evidence reference, earliest expiry in local time, issued URL and proposed URL. Confirm commercial coverage of the specific assets and terms including AI use and disclosures. **Compare offer and link** rechecks the same master. Any changed text clears both declarations. Switching masters, editing the clip, or changing the rights in Review discards the check. Expiry prevents another download.

Use non-secret values. The client compares literal strings and checks basic HTTPS syntax, including the domain and a 4096-character limit. Credentials, explicit ports, IP literals and malformed escapes are unsupported. No request goes to the destination or partner. No automatic extraction from video, legal assessment, redirect check, tracking validation or account verification is implied. The master file is hashed in full. Source identity is checked from account records and edit references.

## Local report

Only the item version and the edit and artifact IDs are posted to the account-scoped check. Downloading JSON is optional. The unsigned snapshot contains IDs, timestamps, rights version, master and source hashes, Daily receipt identity when applicable, declared expiry and SHA-256 fingerprints of UTF-8 strings. The offer fingerprint uses JSON.stringify([program, offerId, placement]). Evidence and destination use the exact entered strings. Hashes of low-entropy values can be guessed. Keep the report local and repeat the check after changes. There is no approval, publication request or stored eligibility flag. Whole compositions retain their existing local Review restriction.

## Reproduce

1. Run `pytest -q tests/test_review_offer_check.py` with FFmpeg and ffprobe available. The licensed 4–6 s test banner reaches a real Daily master. Try another account, source artifact as master, stale edit or item, a same-size byte change, rights changed during hashing and clipping-only permission. A separate clip covers current attestation and a newer edit.
2. Run `npm run test:unit` in frontend. With the built UI served on BASE_URL, run `npx --no-install playwright test e2e/review-approval-guidance.spec.ts`. Synthetic browser data isolates consent, expiration, changed rights and the request body.
3. For a manual trial use a fictional program, identical offer IDs and `https://shop.example.org/pair/19?ref=cup%2001&source=demo`. Change only `%20` to `+`. The report must be unavailable. Restore the exact string, reconfirm, compare and verify the MP4 hash independently against the current master.

## Windows evidence

The built UI ran in Edge against a separate SQLite backup of six existing 15 s Daily masters from the [original brief trials](https://github.com/nugamak/AIContentFactory/pull/289). Each MP4 played and sought to 7.1 s. All six downloaded reports matched the prior edit ID, artifact ID and independently hashed MP4. Four had a 6–9 s banner and two had none. The affiliate master digest was `d0c479cb0655479c133b29347fd2a1f5105823f84cf091c6a722f037ab066d65`. The two reads per master carried no operator fields. Jobs (16), artifacts (12), items (6), Review decisions (0), publications (0) and attempts (0) had identical table digests before and after. The test used fictional terms and no external account.

This is an independent change on the existing Review, Daily, ingest and master contracts. It adapts the local checklist trial. No third-party SDK, monetization service or new dependency is required.
