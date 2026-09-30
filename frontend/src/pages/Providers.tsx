import { ArrowRight, Cloud, Cpu, Laptop, Route } from "lucide-react";
import { errorMessage } from "../api/client";
import { useProviders, useSetRouting, useTelemetry } from "../api/hooks";
import type { RoutingMode } from "../api/types";
import { PageHeader } from "../components/PageHeader";
import { Badge, Callout, Card, Segmented, SkeletonRows } from "../components/primitives";
import { QueryView } from "../components/states";
import { useToast } from "../components/Toast";
import { mbToGb } from "../lib/format";

const ROUTING_TEXT: Record<RoutingMode, string> = {
  LOCAL_FIRST: "Try local models first, fall back to cloud.",
  CLOUD_FIRST: "Use cloud providers, fall back to local.",
  LOCAL_ONLY: "Never call a cloud provider.",
  CLOUD_ONLY: "Never use local models.",
  HYBRID: "Local models filter cheaply, cloud models analyse deeply.",
};

export function Providers() {
  const providers = useProviders();
  const telemetry = useTelemetry();
  const setRouting = useSetRouting();
  const toast = useToast();
  const gpu = telemetry.data?.gpu;

  return (
    <>
      <PageHeader
        title="AI Providers"
        description="Which models do which job. No provider is required: every role works on the free mock provider until you add one."
      />
      <QueryView query={providers} loading={<Card><SkeletonRows rows={8} /></Card>}>
        {(p) => (
          <div className="stack">
            <Card title="Routing" icon={<Route />} meta={p.routing.is_default ? "default" : "saved"}>
              <div className="stack">
                <Segmented
                  name="routing"
                  label="Routing mode"
                  value={p.routing.mode}
                  options={p.routing.modes.map((m) => ({ value: m, label: m.replace("_", " ").toLowerCase().replace(/^\w/, (c) => c.toUpperCase()) }))}
                  onChange={(mode) =>
                    setRouting.mutate(mode, {
                      onSuccess: () => toast("ok", "Routing saved", ROUTING_TEXT[mode]),
                      onError: (e) => toast("error", "Routing not saved", errorMessage(e)),
                    })
                  }
                />
                <p className="muted" style={{ fontSize: "var(--fs-sm)" }}>{ROUTING_TEXT[p.routing.mode]}</p>
                <Callout>
                  Right now <strong>{p.mock_roles.length} of 4 roles</strong> ({p.mock_roles.join(", ").replace(/_/g, " ")}) run on the
                  mock provider, so routing has no effect yet. It applies once a real provider is connected (Phase 5).
                </Callout>
              </div>
            </Card>

            <div className="grid grid-2">
              <Card title="Cloud AI" icon={<Cloud />} flush>
                {p.cloud.map((c) => (
                  <div key={c.id} className="provider-row">
                    <div className="grow">
                      <div style={{ fontWeight: 600 }}>{c.name}</div>
                      <div className="faint" style={{ fontSize: "var(--fs-xs)" }}>
                        {c.planned ? `Integration in Phase ${c.phase}` : "Possible later"}
                        {c.key_stored ? " · key stored" : ""}
                      </div>
                    </div>
                    <Badge tone="neutral">{c.planned ? "Not connected" : "Not planned yet"}</Badge>
                  </div>
                ))}
              </Card>

              <Card title="Local AI" icon={<Laptop />} flush>
                {p.local.map((l) => (
                  <div key={l.id} className="provider-row">
                    <div className="grow">
                      <div style={{ fontWeight: 600 }}>{l.name}</div>
                      <div className="faint" style={{ fontSize: "var(--fs-xs)" }}>
                        {l.detected === null ? "Not probed" : l.detected ? `${l.models.length} model(s) installed` : "Not running on 127.0.0.1:11434"}
                      </div>
                    </div>
                    <Badge tone={l.detected ? "ok" : "neutral"}>{l.detected ? "Detected" : l.detected === null ? "Not probed" : "Not detected"}</Badge>
                  </div>
                ))}
                <div className="provider-row">
                  <div className="grow">
                    <div style={{ fontWeight: 600 }}>Future local provider</div>
                    <div className="faint" style={{ fontSize: "var(--fs-xs)" }}>Any OpenAI-compatible local server</div>
                  </div>
                  <Badge tone="neutral" dot={false}>Later</Badge>
                </div>
                <div style={{ padding: "var(--s-4)", borderTop: "1px solid var(--line)" }}>
                  <dl className="kv">
                    <dt>Status</dt>
                    <dd>{p.local.some((l) => l.detected) ? "Local server found (not used yet)" : "No local model running"}</dd>
                    <dt>Backend</dt>
                    <dd className="faint">Not configured</dd>
                    <dt>Model</dt>
                    <dd className="faint">Not configured</dd>
                    <dt>Device</dt>
                    <dd>{gpu?.available ? gpu.name : "CPU"}</dd>
                    <dt>Free VRAM</dt>
                    <dd className="mono">{gpu?.available ? `${mbToGb(gpu.free_mb)} GB` : "—"}</dd>
                    <dt>Free RAM</dt>
                    <dd className="mono">{telemetry.data ? `${(telemetry.data.ram.total_gb - telemetry.data.ram.used_gb).toFixed(1)} GB` : "—"}</dd>
                  </dl>
                </div>
              </Card>
            </div>

            <Card title="Hybrid pipeline" icon={<Cpu />} meta="planned">
              <div className="funnel" aria-label="Planned hybrid filtering">
                <div className="funnel__stage">
                  <div className="funnel__num">100</div>
                  <div className="faint" style={{ fontSize: "var(--fs-xs)" }}>candidates from discovery</div>
                </div>
                <div className="funnel__stage">
                  <div className="row" style={{ gap: 6 }}>
                    <ArrowRight size={14} className="faint" />
                    <span className="funnel__num">20</span>
                  </div>
                  <div className="faint" style={{ fontSize: "var(--fs-xs)" }}>left after a cheap local filter</div>
                </div>
                <div className="funnel__stage">
                  <div className="row" style={{ gap: 6 }}>
                    <ArrowRight size={14} className="faint" />
                    <span className="funnel__num">3</span>
                  </div>
                  <div className="faint" style={{ fontSize: "var(--fs-xs)" }}>chosen by deep cloud analysis</div>
                </div>
              </div>
              <p className="faint" style={{ fontSize: "var(--fs-xs)", marginTop: 12 }}>
                An example of how HYBRID routing will work, not a measurement. Local model execution is not implemented yet.
              </p>
            </Card>
          </div>
        )}
      </QueryView>
    </>
  );
}
