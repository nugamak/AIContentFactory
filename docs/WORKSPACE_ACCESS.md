# Desktop access sandbox

The Windows launcher opens the fixed local /access page in the system browser.
The browser is the desktop client. Only the local process issues trial sessions.
The test identity represents a single consenting user on that PC. This is a
MOCK identity and plan. Login does not establish account ownership.

- The client holds a random 256-bit verifier in memory for one attempt.
  The server gets its SHA-256 digest and returns a random one-time code by POST.
  Exchange consumes the code atomically even if proof fails. The window is 60 s.
- A successful exchange rotates the opaque browser session. Its cookie is
  HttpOnly, SameSite Strict and limited to the sandbox API path. Codes and
  session IDs never enter URLs or browser storage APIs. The server stores hashes.
- Session status comes from the backend, including expiry and zero paid capacity.
  The lifetime is 15 minutes without sliding refresh. Logout and restart revoke it.
  State is bounded to 64 sessions and 64 outstanding codes in a single process.
- All actions require the Factory CSRF header and pass the loopback origin guard.
  No identity endpoint makes an external call. No rights, ledger, scheduler,
  Review, payment or download code depends on this information.

## Boundaries

HTTP loopback cookies are shared across ports. A local malicious process,
compromised browser or XSS is outside this simulation's trust boundary.
The simulation has no valuable credentials or paid privileges. Using the
cookie in a production identity or payment flow is prohibited.

REQUIRES_PROVIDER for verified accounts, prices, balances and checkout.
Before production use an approved HTTPS identity service, a registered
native-client redirect with state and PKCE, platform credential storage,
and a separate authoritative entitlement ledger with replay-safe billing
events. Enforce each metered operation on the server. Browser inputs,
a successful redirect and the refresh button cannot authorize a charge.
Keep existing local projects, Review and downloads available offline.
