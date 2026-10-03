import { ScrollText } from "lucide-react";
import { useState } from "react";
import { useLogs } from "../api/hooks";
import { PageHeader } from "../components/PageHeader";
import { Badge, Card, Segmented, SkeletonRows } from "../components/primitives";
import { EmptyState, Fill, QueryView } from "../components/states";
import { useI18n } from "../i18n";
import { type Tone, useFmt } from "../lib/format";

const LEVEL_TONE: Record<string, Tone> = { ERROR: "danger", CRITICAL: "danger", WARNING: "warn", INFO: "info", DEBUG: "neutral" };

function fields(f: Record<string, unknown>): string {
  return Object.entries(f)
    .map(([k, v]) => `${k}=${typeof v === "string" ? v : JSON.stringify(v)}`)
    .join("  ");
}

export function Logs() {
  const { t } = useI18n();
  const fmt = useFmt();
  const x = t.logs;
  const [level, setLevel] = useState<string>("");
  const logs = useLogs(level || undefined);
  return (
    <>
      <PageHeader
        title={x.title}
        description={x.description}
        actions={
          <Segmented
            name="level"
            label={x.level}
            value={level}
            onChange={setLevel}
            options={[
              { value: "", label: x.levels.all },
              { value: "ERROR", label: x.levels.errors },
              { value: "WARNING", label: x.levels.warnings },
              { value: "INFO", label: x.levels.info },
            ]}
          />
        }
      />
      <Card flush title={x.latest} icon={<ScrollText />} meta={x.refresh}>
        <QueryView
          query={logs}
          loading={<div style={{ padding: 16 }}><SkeletonRows rows={8} /></div>}
          isEmpty={(l) => l.length === 0}
          empty={
            <div style={{ padding: 16 }}>
              <EmptyState icon={<ScrollText />} title={level ? x.emptyLevel : x.empty} compact>
                <Fill text={x.emptyText} values={{ dir: <code className="code" translate="no">data\logs</code> }} />
              </EmptyState>
            </div>
          }
        >
          {(list) => (
            <div translate="no">
              {list.map((r, i) => (
                <div key={`${r.timestamp}-${i}`} className="log-row">
                  <span className="mono faint log-row__time">
                    {r.timestamp ? fmt.time(r.timestamp) : "—"} <span style={{ color: "var(--text-4)" }}>{r.source}</span>
                  </span>
                  {/* Level stays raw: it is part of the record. */}
                  <Badge tone={LEVEL_TONE[r.level] ?? "neutral"}>{r.level}</Badge>
                  <span style={{ minWidth: 0, overflowWrap: "anywhere" }}>
                    <span className="mono">{r.event}</span> <span className="mono log-row__fields">{fields(r.fields)}</span>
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
