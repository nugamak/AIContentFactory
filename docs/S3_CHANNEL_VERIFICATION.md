# Verify a saved YouTube channel

On an account's Platforms page, select a saved channel and choose **Verify channel**. The desktop browser asks for read-only YouTube access. Return to Factory for the result. Factory checks the exact saved channel ID in the authenticated user's channel list. **Check access again** repeats the lookup using that connection's refresh credential. The badge records the last successful identity check. It grants no upload permission.

## Desktop setup for a future live check

Use a Google **Desktop app** client with the YouTube Data API enabled. Set the public client ID in `FACTORY_YOUTUBE_OAUTH_CLIENT_ID`. If the desktop client has a client secret, provision a generic credential directly in Windows Credential Manager. Its target is `AIContentFactory/YouTube/<client_id>` and its username is `desktop-client`. Do not put the secret in Factory settings. Real consent requires a separate user-authorized run.

A successful check saves only the refresh token in the Windows vault under `AIContentFactory/YouTube/<client_id>/<connection_id>`, username `refresh`. The existing platform connection ID is the durable locator. Access tokens and PKCE values live only for the request. An unavailable credential store fails closed. After revocation a failed recheck prompts for fresh consent. A temporary Google failure leaves the previous credential available for a manual recheck.

Each page of the channel lookup reserves one `channels.list` request in the shared local DEFAULT quota before sending it. Entries identify the Factory account and use the credential label `OAUTH`. A connection failure known to precede transmission releases the unit. An uncertain read timeout still counts. A provider daily quota refusal stops further channel reads for the quota day and preserves an existing credential. Consent and the token exchange are separate from YouTube Data API quota accounting.

The API action is `POST /api/accounts/{slug}/youtube-channels/{connection_id}/verification` with the usual UI request header. It may wait up to 120 seconds for local consent, followed by bounded Google requests. It never creates publication attempts. Offline regressions inject Google and the vault at the service boundary. Production endpoints do not accept caller-supplied tokens, URLs, or an option to enable fixtures.
