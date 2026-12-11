# Socpublic observation in Social Hub

Set `FACTORY_SOCPUBLIC_ENABLED=true` before starting Factory to show the Socpublic card. The default is off. Daily production, Review, and publication continue independently. The approved referral destination lives in the card, opens in a new tab, and carries the affiliate disclosure. Referral credit is unverified.

## Connection and local draft

1. Select the Factory ContentAccount. In the Socpublic advertiser cabinet, authorize the outbound IP used by the Factory process. If Happ is active, use the IP the process actually presents to Socpublic. The integration uses a direct HTTP client and inherits OS routing. It does not configure Happ, resolve an external IP via a third party, or use environment proxy settings.
2. Save an existing Socpublic API key in the card. Factory stores it per ContentAccount under its own Windows Credential Manager service. Saving the key makes no remote request. Run the separate read check to verify the catalog and advertising balance. An optional existing order ID also requests its status. The key field is cleared after submission, and upstream errors are translated to fixed local error codes.
3. Choose an X publication with a confirmed local receipt from the same account. Factory derives the canonical post URL and stores the publication job, edit, artifact, and SHA-256 with one local draft. The receipt confirms which post was created. Public visibility and present availability would require separate evidence. Mock receipts and private YouTube upload evidence are ineligible. A planning cap is optional and is never a quote, debit, or reservation.

Once a read is requested, the backend makes only HTTPS calls to the fixed `/api/v2` endpoint. The adapter has a bounded timeout and response size, no redirect, fallback, or retry. A stored credential remains distinct from a successful read result. The catalog is informational. Order status is a separate observation and is never treated as proof that an external order belongs to the selected post.

## API and cost evidence

| Interface | Public description | Factory use |
|---|---|---|
| `/api` | Standard form API using `api_id`, `api_key`, and `act`. Own campaigns, budget, and report handling. | None |
| `/api2` | Older simplified VK reseller interface. | None |
| `/api/v2` | SMM-panel form API using `key` and `action`. Documents `services`, `balance`, `status`, `add`, and `cancel`. | `services`, `balance`, and optional single-order `status` only |

Sources: [advertiser API overview](https://socpublic.com/advertiser-api), [v2 catalog and terms](https://socpublic.com/resellers), [v2 cabinet documentation](https://socpublic.com/account/advert/api/docs/v2). The complete v2 reference requires an authenticated advertiser account. Live response compatibility, allowed outbound IP, and account-specific limits remain unverified. Local tests use explicitly synthetic responses.

Catalog `rate` is the payout per 1,000 executions before commission. The public tariff table separately publishes prices per execution for its listed services. There is no verified, policy-eligible tariff attached to a Factory draft. Its full cost is therefore unknown. The RUB advertising balance is distinct from campaign spend. In order status `charge` is the price per execution and `remains` is a count. Neither proves actual spend or the remaining campaign budget.

Socpublic documents an immediate debit when an order is created. Stopping an order prevents new executions and leaves the remaining allocation on the order. The public v2 documentation does not establish a refund to the advertising balance. It describes automatic payment after five days for unreviewed submitted reports. It also documents service-specific quantity bounds, up to 100 IDs for multi-order status or cancellation, and an account-dependent hourly creation limit. The current feature reads one order at a time.

## Paid launch gate

The public social catalog includes compensated likes, followers and other engagement. Factory's platform rules prohibit artificial engagement. A separate legitimate campaign category would require evidence of platform eligibility, a verifiable full price including fees, and a provider-backed method to resolve an ambiguous order creation. It would also require an owner-set budget.

This feature cannot place, cancel, or fund orders. It creates no business-queue job. Any eligible future paid path must use the existing business queue with atomic campaign, account and daily reservations. It must persist intent before sending, preserve external IDs, and hold ambiguous outcomes for reconciliation with no automatic resubmission. These live guarantees require separate evidence before enabling such a path.

Policy sources: [YouTube fake engagement](https://support.google.com/youtube/answer/3399767), [X authenticity](https://help.x.com/en/rules-and-policies/authenticity), [TikTok deceptive behaviour](https://newsroom.tiktok.com/how-tiktok-counters-deceptive-behaviour?lang=en-150).
