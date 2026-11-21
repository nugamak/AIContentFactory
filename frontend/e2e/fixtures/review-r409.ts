import type { EditView, History, ReviewItem, ReviewRun, Version } from "../../src/review/types";

// Deliberately synthetic DTOs, not real media or evidence of Backend acceptance.
export function reviewFixture(index = 0) {
  const itemId = "fixture-clip-" + index;
  const range = { first_word: 0, last_word: 9, start_us: 0, end_us: 5_000_000,
    duration_us: 5_000_000, time_derivation_algo: "s2.editdoc/1" };
  const version: Version = { id: "fixture-v1-" + index, version_no: 1,
    created_at: "2026-11-08T00:00:00Z", created_by: "ui", payload_sha256: "a".repeat(64),
    based_on_version_id: null, is_current: true, range, framing: "CENTER", captions: { enabled: false } };
  const edit: EditView = { item_id: itemId, item_version: 1, persisted: true, version,
    based_on_version_id: version.id, range, framing: "CENTER", captions: { enabled: false },
    words: Array.from({ length: 256 }, (_, index) => ({ index, text: "fixture-word-" + index,
      start_us: index * 500_000, end_us: (index + 1) * 500_000 })),
    word_count: 256, media_duration_us: 128_000_000 };
  const item: ReviewItem = { id: itemId, run_id: "fixture-run", rank: index + 1,
    label: "FIXTURE: isolated Review conflict " + index, item_version: 1,
    review_state: "NEW", current_edit_version_id: version.id, reviewable: true, decision: null,
    technical_check: { state: "PASS", reasons: [] }, preview: { available: false, artifact_id: null },
    rights: { class: "OWN", blocked: false }, why: [],
    edit: { persisted: true, version_no: 1, framing: "CENTER", range },
    approval_render: { state: "NOT_STARTED", edit_version_id: version.id } };
  const history: History = { item_id: itemId, item_version: 1, versions: [{ ...version, reviews: [] }] };
  return { item, edit, history, path: "/api/accounts/gaming/content-items/" + itemId };
}

export function fixtureResponses() {
  const fixtures = [0, 1, 2].map(reviewFixture);
  const run: ReviewRun = { id: "fixture-run", title: "Owned synthetic talk — R409 DTO fixture",
    state: "COMPLETED", finished_at: "2026-11-08T00:00:00Z",
    counts: { items: 3, reviewable: 3, new: 3, approved: 0, rejected: 0 },
    items: fixtures.map(f => f.item) };
  const data: Record<string, unknown> = {
    "/api/ui/preferences": { language: "en" },
    "/api/accounts": [{ id: "fixture-account", slug: "gaming", name: "FIXTURE account", status: "ACTIVE" }],
    "/api/accounts/gaming/review/inbox": { runs: [run] },
    "/api/system/status": { version: "FIXTURE", overall: "IDLE",
      kill_switch: { engaged: false, reason: null, cancel_active: false }, notices: [],
      supervisor_running: false, workers_live: 0, checked_at: "2026-11-08T00:00:00Z",
      jobs: { active: 0, waiting: 0, dead_letter: 0, failed: 0, completed: 0, by_state: {} } },
    "/api/system/telemetry": { cpu: { available: false, percent: 0, cores: 0 },
      ram: { available: false, used_gb: 0, total_gb: 1, percent: 0 },
      disk: { available: false, total_gb: 1, free_gb: 1, warning_gb: 0, critical_gb: 0, state: "OK", path: "FIXTURE" },
      gpu: { available: false, reason: "FIXTURE" } },
  };
  for (const f of fixtures) {
    data[f.path + "/edit"] = f.edit;
    data[f.path + "/edit/versions"] = f.history;
    data[f.path + "/approval-render"] = { approval_render: f.item.approval_render, item_version: 1 };
  }
  return data;
}
