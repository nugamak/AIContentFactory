import type { Messages } from "../i18n/en";
import type { ControlItem } from "./control";

export function controlLabel(labels: Record<string, string>, code: string) {
  return Object.hasOwn(labels, code) ? labels[code]! : code;
}

// Display strings only. Keep the original account snapshot intact for filters and routing.
// WAITING_RESOURCE can occur in both lists. Respect the server's attention
// order and keep a distinct active job even when it has the same stage.
export function controlStages(row: ControlItem, labels: Messages["enums"]) {
  const seen = new Set<string>();
  const stages = [];
  for (const jobs of [row.errors, row.jobs]) {
    for (const job of jobs) {
      if (seen.has(job.job_id)) continue;
      seen.add(job.job_id);
      stages.push({
        job_id: job.job_id, attention: jobs === row.errors,
        stage: controlLabel(labels.pipeline, job.stage),
        state: controlLabel(labels.jobState, job.state),
      });
    }
  }
  return stages;
}
