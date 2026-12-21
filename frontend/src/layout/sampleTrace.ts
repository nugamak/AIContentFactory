// An opt-in, immutable demo trace. Never build this tuple from a draft or a live job.
export const sampleTrace = {
  slug: "demo-mira", workflow_id: "story", version_id: "v4", run_id: "replay-07", node_id: "video",
} as const;

export function traceMatches(source: Record<string, unknown>) {
  return Object.entries(sampleTrace).every(([k,v])=> source[k] === v);
}
