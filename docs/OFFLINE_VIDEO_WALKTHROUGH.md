# From an offline test to a reviewed MP4

Use the **MOCK** path to practise without credentials or a paid provider. The simulator makes a test video. A saved workflow, a queued job, a ready file and approval are four separate states. Approval does not publish a video.

The screenshots below come from the installed Windows build at `9ba0a194` using the synthetic **Food** account. The first example ends in cancellation. The last screenshot shows a **different, completed** test. Open any image for a larger view.

## Choose a profile and a connection

1. Keep Factory.exe and Factory.zip together. Launch Factory.exe. After installation, reopen the same copy using its Factory shortcut.
2. Select your account. On a shared screen like Queue, check the account label on the job itself. If no accounts are available, check Accounts and your access to this installation before proceeding.
3. In Providers, choose Muse Video 2 for that account and connect the simulator. Check the MOCK label. An external provider and a local simulation are separate choices.
4. Open Workflow Studio and select **Text to video · MOCK**. Fill in the topic, check the graph, pick the connection and use **Save video workflow**. The browser draft is local. Find the saved version under **Saved video workflows** for this account.

## Start once, then follow the job

Verify the account, prompt, version and model. Choose one option and keep the application running.

- To start immediately, check **I confirm one MOCK run** and choose **Run now**.
- To start later, enable **Schedule for later** and enter a date and time in the displayed time zone. Then check **I confirm one MOCK run** and choose **Schedule run**. Editing the time clears confirmation. The selected time is the earliest start.

| Saved version after scheduling | Same job after cancellation |
| --- | --- |
| [![Food, workflow v2, queued for a later date. Open job leads to Queue.](offline-guide/queued.png)](offline-guide/queued.png) | [![Food, the selected job is cancelled with zero attempts.](offline-guide/cancelled.png)](offline-guide/cancelled.png) |

**Open job** goes to the selected entry. A queued job has no result yet. To cancel an eligible job, use **Cancel** and confirm once. Escape leaves it unchanged. If a response is lost, reopen the saved version and read that job again before acting. A cancelled job will not produce the example below.

## Check the exact file

For a completed test, open the saved video workflow in the same account. Follow its Review link. Check the title, saved version and **Current master**. Watch that file before making a decision. A **Master ready** badge alone says nothing about approval.

[![A separate completed Food example. The current master is ready and still needs review.](offline-guide/review.png)](offline-guide/review.png)

Use **Download master** for the displayed MP4. Workflow revision numbers and edit version numbers are independent. If the link cannot verify the selected version, go back to the originating workflow and check its result. Do not approve another file just because the title matches.

## Return after a restart

Open the same installation, account and saved version. Check the job state and the exact Review master again. For a Daily export use **Saved Daily exports** and choose the correct entry and export version. For a character or storyboard, use Creative Library and the saved version selector. Unsaved drafts are not backups.

See [Workflow Studio](WORKFLOW_STUDIO.md) for the builder design and [Studio review](STUDIO_BETA_REVIEW.md) for the earlier design review.
