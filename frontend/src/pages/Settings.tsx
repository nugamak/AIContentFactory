import { Stethoscope } from "lucide-react";
import { useState } from "react";
import { useDoctor, useSettingsView } from "../api/hooks";
import { PageHeader } from "../components/PageHeader";
import { Badge, Button, Callout, Card, SkeletonRows } from "../components/primitives";
import { QueryView } from "../components/states";
import type { Tone } from "../lib/format";

const TITLES: Record<string, string> = {
  paths: "Paths",
  server: "Server",
  workers: "Workers",
  queue: "Queue",
  gpu: "GPU lock",
  disk: "Disk thresholds",
};

const DOCTOR_TONE: Record<string, Tone> = { OK: "ok", WARN: "warn", FAIL: "danger" };

function Doctor() {
  const [run, setRun] = useState(false);
  const doctor = useDoctor(run);
  return (
    <Card
      title="Doctor"
      icon={<Stethoscope />}
      actions={
        <Button size="sm" onClick={() => (run ? void doctor.refetch() : setRun(true))} disabled={doctor.isFetching}>
          {doctor.isFetching ? "Checking…" : run ? "Run again" : "Run checks"}
        </Button>
      }
      flush
    >
      {!run ? (
        <p className="faint" style={{ padding: 16, fontSize: "var(--fs-sm)" }}>
          The same checks as <code className="code">factory doctor --quick</code>: Python, FFmpeg, GPU, database, queue, ports.
        </p>
      ) : (
        <QueryView query={doctor} loading={<div style={{ padding: 16 }}><SkeletonRows rows={8} /></div>}>
          {(d) => (
            <div>
              <div className="list-row">
                <Badge tone="ok">{d.summary.OK} OK</Badge>
                <Badge tone="warn">{d.summary.WARN} warn</Badge>
                <Badge tone="danger">{d.summary.FAIL} fail</Badge>
              </div>
              {d.checks.map((c) => (
                <div key={`${c.group}-${c.name}`} className="list-row" style={{ alignItems: "flex-start" }}>
                  <Badge tone={DOCTOR_TONE[c.status] ?? "neutral"}>{c.status}</Badge>
                  <span className="mono faint" style={{ width: 90, fontSize: "var(--fs-xs)", flex: "none" }}>{c.group}</span>
                  <div className="grow">
                    <div style={{ fontWeight: 500 }}>{c.name}</div>
                    <div className="faint" style={{ fontSize: "var(--fs-xs)", overflowWrap: "anywhere" }}>{c.detail}</div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </QueryView>
      )}
    </Card>
  );
}

export function SettingsPage() {
  const settings = useSettingsView();
  return (
    <>
      <PageHeader title="Settings" description="Machine-level settings of this installation. They are read-only here." />
      <div className="stack">
        <Callout>
          Change these in a <code className="code">.env</code> file in the project folder (for example <code className="code">FACTORY_CPU_WORKERS=2</code>)
          and restart. Account settings are edited on each account's pages.
        </Callout>
        <QueryView query={settings} loading={<Card><SkeletonRows rows={8} /></Card>}>
          {(s) => (
            <div className="grid grid-2">
              {Object.entries(s).map(([section, values]) => (
                <Card key={section} title={TITLES[section] ?? section}>
                  <dl className="kv">
                    {Object.entries(values).map(([k, v]) => (
                      <div key={k} style={{ display: "contents" }}>
                        <dt>{k.replace(/_/g, " ")}</dt>
                        <dd className="mono" style={{ fontSize: "var(--fs-xs)" }}>{v === null ? "—" : String(v)}</dd>
                      </div>
                    ))}
                  </dl>
                </Card>
              ))}
            </div>
          )}
        </QueryView>
        <Doctor />
      </div>
    </>
  );
}
