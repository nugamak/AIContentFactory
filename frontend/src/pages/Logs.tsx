import { ScrollText } from "lucide-react";
import { useState } from "react";
import { useLogs } from "../api/hooks";
import { PageHeader } from "../components/PageHeader";
import { Badge, Card, Segmented, SkeletonRows } from "../components/primitives";
import { EmptyState, QueryView } from "../components/states";
import type { Tone } from "../lib/format";

const LEVEL_TONE: Record<string, Tone> = { ERROR: "danger", CRITICAL: "danger", WARNING: "warn", INFO: "info", DEBUG: "neutral" };

function fields(f: Record<string, unknown>): string {
  return Object.entries(f)
    .map(([k, v]) => `${k}=${typeof v === "string" ? v : JSON.stringify(v)}`)
    .join("  ");
}

export function Logs() {
  const [level, setLevel] = useState<string>("");
  const logs = useLogs(level || undefined);
  return (
    <>
      <PageHeader
        title="Logs"
        description="Recent structured records from the supervisor, workers and API. Secrets are masked before anything is written."
        actions={
          <Segmented
            name="level"
            label="Level"
            value={level}
            onChange={setLevel}
            options={[
              { value: "", label: "All" },
              { value: "ERROR", label: "Errors" },
              { value: "WARNING", label: "Warnings" },
              { value: "INFO", label: "Info" },
            ]}
          />
        }
      />
      <Card flush title="Latest first" icon={<ScrollText />} meta="refreshes every 5 s">
        <QueryView
          query={logs}
          loading={<div style={{ padding: 16 }}><SkeletonRows rows={8} /></div>}
          isEmpty={(l) => l.length === 0}
          empty={
            <div style={{ padding: 16 }}>
              <EmptyState icon={<ScrollText />} title={level ? "No records at this level" : "No log records yet"} compact>
                Records appear in <code className="code">data\logs</code> once the supervisor or the API writes them.
              </EmptyState>
            </div>
          }
        >
          {(list) => (
            <div>
              {list.map((r, i) => (
                <div key={`${r.timestamp}-${i}`} className="log-row">
                  <span className="mono faint log-row__time">{r.timestamp ? new Date(r.timestamp).toLocaleTimeString() : "—"} <span style={{ color: "var(--text-4)" }}>{r.source}</span></span>
                  <Badge tone={LEVEL_TONE[r.level] ?? "neutral"}>{r.level}</Badge>
                  <span style={{ minWidth: 0 }}>
                    <span className="mono">{r.event}</span>{" "}
                    <span className="mono log-row__fields">{fields(r.fields)}</span>
                  </span>
                </div>
              ))}
            </div>
          )}
        </QueryView>
      </Card>
    </>
  );
}
