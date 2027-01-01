# Meta Muse Video 2 · offline Studio contract

Checked 2026-12-28 on [975dd0a0](https://github.com/nugamak/AIContentFactory/commit/975dd0a0cc0e50b20c80a7f3a101d76c5bd39f24). This is an isolated [request projection](../../tools/oss-probes/muse_meta_contract.py) and [fixture suite](../../tests/test_oss_muse_meta_contract.py). There is no live switch, production import, network client, new credential store or external file ingestion.

## Scope of the evidence

- The [Meta guide](https://dev.meta.ai/docs/muse-video) describes a [JSON create](https://dev.meta.ai/docs/api-reference/videos/create-video), [status](https://dev.meta.ai/docs/api-reference/videos/retrieve-video) and [MP4 download](https://dev.meta.ai/docs/api-reference/videos/download-video-content). The probe prepares HTTPX requests in memory using a fixed host and an unusable example bearer. It accepts only the existing 15 s text recipe for `muse-video-2.0`, 9:16 at 720p. No URL, token or path comes from a workflow.
- Synthetic JSON fixtures follow the documented fields with the local duration and orientation. They are independent of the simulator's JSON. The queued acknowledgement omits the prompt. The application still uses [MuseVideo](../../factory/backend/creative/muse.py) on MockTransport, its [Studio worker and journal](../../factory/backend/services/studio_muse.py), an owned FFmpeg signal and an exact Review download. Only the simulator can supply that signal. A future remote file cannot inherit its provenance.
- The test simulates a supervisor change, disposes database connections and advances job eligibility with the existing test helpers. It does not test the installed desktop, elapsed wait times, an actual key, provider-generated media or a real service restart. The binding is a fixture with independently changeable connection, account, project, credential revision, job, recipe and request pins. It does not prove that a Meta grant belongs to an account.

| Input after saving the ID | Simulated create / status / content | Result |
| --- | --- | --- |
| Completed | 1 / 1 / 1 | CPU render and SHA-256 verified on the exact Review master. A different account receives 404. |
| Failed, service overloaded and retryable | 1 / 1 / 0 | No new create. Offline hint META_VIDEO_OVERLOADED. |
| Failed, content policy | 1 / 1 / 0 | No media. Offline hint META_VIDEO_POLICY. |
| Credential revision changed | 1 / 0 / 0 | Stop before any read. |

The current journal still shows SUBMITTING after either reported provider failure, while the parent job is FAILED. Do not copy this behavior into a live ledger. A confirmed terminal operation does not prove zero cost. Missing or conflicting evidence must not authorize another submission. The offline hints are deliberately conservative and suppress provider text. Retryable means a **new** operation could be attempted, subject to a separate decision and budget.

## Handoff before any live use

1. Confirm eligibility for the actual operator and end users under [availability](https://dev.meta.ai/help/accounts-and-login/supported-countries) and the [geographic policy, sections 2–3](https://dev.meta.ai/legal/geographic-use-policy). Russia is restricted. Muse Video 2 has additional restrictions in Illinois and Texas. Location and entitlement were not established here. An owner server cannot be a workaround.
2. Use an account-scoped connection, fixed project and revision, the existing credential vault and a consistent pseudonymous safety identifier when required. Revalidate each read against the saved operation. The probe takes a trusted accepted ID, never a guess from a prompt or a list. A live receipt must be independent of the mock audit.
3. Recheck [standard pricing](https://dev.meta.ai/docs/pricing-rate-limits) before reserving any money. A text-only 15 s request at USD 0.08/s estimates USD 1.20, excluding any applicable taxes. This is a dated estimate only. No input video, additional attempts, spending authority or charge is included. Keep the actual amount unknown until evidenced.
4. Keep local cancellation separate from provider cancellation. Before admitting real bytes, qualify an authorized sample against the existing 16 MiB and exact timing rules, capture external provenance and resolve rights explicitly. Preserve separate operation, run, item, edit and master IDs. No approval or publication is implied.

## Reproduce

Use the locked project Python environment with FFmpeg and ffprobe configured and FACTORY_REQUIRE_FFMPEG=1. The tests use the in-memory credential fixture. No API key, account or model is required.

```text
python -m pytest -q tests/test_oss_muse_meta_contract.py
```
