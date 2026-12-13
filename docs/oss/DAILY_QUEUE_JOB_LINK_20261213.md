# Daily generation: open an exact Queue job

## Reuse decision

The [ArcReel proof of concept](https://github.com/ArcReel/ArcReel/tree/548133f2e9a31d04f21e624d4118dc455495e9de) was inspected for persisted ComfyUI submissions and scene association. Its earlier evidence is tracked in the [OSS backlog](AUTONOMOUS_OSS_BACKLOG.md). Factory already stores the provider identifier and phase against its owned shot version and reconciles ambiguous responses. The remaining operator task was locating the corresponding Factory job, especially after other jobs entered the queue. This change uses Factory's existing API, route, persisted records and Queue job detail components. It adds no upstream code, packages, provider calls, or queue stages.

## User path

1. Open a saved Daily entry, expand **Edit a video from references**, and expand **Generate a take** on a shot with an existing ComfyUI job.
2. Select **Open this job in Queue**. Queue opens that account and the exact saved job ID, with details expanded by default. The link still works when the job falls outside the recent-list limit.
3. Refresh the URL to reopen the same job. **Show queue** returns to the account list and its pipeline summary. A different account receives the unavailable-job state.

The status in Daily still shows the provider's submission phase. The existing Queue actions keep their normal behavior. Opening or refreshing the link is a read operation.

## Verification

The final Windows run passed 57 API and Daily Comfy tests, the production UI build, four UI unit tests and the addressed control-center browser scenario.

- Windows, Edge 159.0.4402.55, real served Factory and an isolated SQLite database. The database is the result of `tests/test_daily_comfy.py::test_ambiguous_submission_and_vram_guard`, which uses a mock ComfyUI and asserts one upstream submission after an ambiguous response. No model or real GPU generation was required for this feature.
- Saved Daily `01M9R8K5Y4DRG0HP10WPD52BB1` showed the recovery state. Keyboard opening resolved exactly one Queue row, `01M9R8K60YDQBSA27MD5XKZCRD`, with expanded details. Reload opened the same row. The `food` account could not retrieve it, **Show queue** restored `gaming`, and the beginning and ending job snapshots both had state `RUNNING` and one attempt. Browser navigation issued zero mutation requests.
- The API regression covers validated IDs, exact lookup independent of list recency, matching account, a different account and factory-wide jobs. The control-center Playwright scenario opens and reloads a real diagnostic job by URL, rejects it in a different account and returns to the whole Queue.

```powershell
python -m pytest tests/test_api.py tests/test_daily_comfy.py -k 'queue_jobs_are_filtered or ambiguous_submission' -q
cd frontend
npm run build
npm run test:unit
npm run test:e2e -- control-center.spec.ts -g 'queue reflects the backend'
```

The Playwright command uses a separately running local Factory with seeded accounts, following `frontend/playwright.config.ts`. The Daily acceptance uses the saved fixture database specified above. The evidence supports a navigation improvement. GPU throughput and recovery after a real upstream outage are outside this trial.
