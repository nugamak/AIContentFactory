import type { Job } from "../../src/api/types";

type Snapshot = Pick<Job, "id" | "account_id" | "attempts" | "state">[];

// A gesture describes one observed job transition. Never infer the outcome
// of the whole graph from a queue page, a different attempt or an old row.
export function guideEvent(account: string, previous?: Snapshot, current?: Snapshot) {
  if (!previous || !current) return "idle";
  const active = current.filter(j => j.account_id === account && j.state === "RUNNING");
  if (active.length) return "running";
  const running = previous.filter(j => j.account_id === account && j.state === "RUNNING");
  if (running.length !== 1) return "idle";
  const last = running[0]!;
  const job = current.find(j => j.account_id === account && j.id === last.id && j.attempts === last.attempts);
  if (job?.state === "COMPLETED") return "done";
  if (job?.state === "FAILED") return "error";
  return "idle";
}
