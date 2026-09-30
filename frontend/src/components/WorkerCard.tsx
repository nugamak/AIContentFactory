import { Cpu, Globe, Send, Sparkles } from "lucide-react";
import type { ReactNode } from "react";
import type { WorkerRow } from "../api/types";
import { useI18n } from "../i18n";
import { shortId, type Tone, useFmt } from "../lib/format";
import { Badge } from "./primitives";

const KIND_ICON: Record<string, ReactNode> = { CPU: <Cpu />, NET: <Globe />, PUB: <Send />, AI: <Sparkles />, GPU: <Cpu /> };

/** UI state vocabulary for a worker slot, derived only from backend fields. */
export type SlotState = "IDLE" | "BUSY" | "WAITING" | "ERROR" | "OFFLINE";

export function slotState(worker: WorkerRow | undefined): SlotState {
  if (!worker) return "OFFLINE";
  if (worker.state === "BUSY") return "BUSY";
  if (worker.state === "IDLE") return "IDLE";
  if (worker.state === "STOPPING") return "WAITING";
  if (worker.state === "DEAD") return "ERROR";
  return "OFFLINE";
}

export const SLOT_TONE: Record<SlotState, Tone> = { IDLE: "ok", BUSY: "accent", WAITING: "warn", ERROR: "danger", OFFLINE: "neutral" };

export function WorkerCard({ slot, worker }: { slot: string; worker?: WorkerRow }) {
  const { t, f } = useI18n();
  const fmt = useFmt();
  const kind = slot.replace(/\d+$/, "") as keyof typeof t.enums.workerRole;
  const state = slotState(worker);
  const role = t.enums.workerRole[kind] ?? "";
  return (
    <article className="worker card" aria-label={f(t.workers.worker, { slot })}>
      <div className="worker__head">
        <span className="worker__icon" aria-hidden>
          {KIND_ICON[kind]}
        </span>
        <div className="grow">
          <div className="row-between" style={{ alignItems: "flex-start" }}>
            <span className="worker__name mono">{slot}</span>
            <Badge tone={SLOT_TONE[state]} pulse={state === "BUSY"} title={worker?.state ?? "OFFLINE"}>
              {t.enums.slot[state]}
            </Badge>
          </div>
          <div className="worker__role faint" title={role}>
            {role}
          </div>
        </div>
      </div>
      <dl className="worker__stats">
        <div>
          <dt>{t.workers.pid}</dt>
          <dd className="mono">{worker?.pid ?? "—"}</dd>
        </div>
        <div>
          <dt>{t.workers.job}</dt>
          <dd className="mono">{worker?.current_job_id ? shortId(worker.current_job_id) : "—"}</dd>
        </div>
        <div>
          <dt>{t.workers.heartbeat}</dt>
          <dd className="mono">{worker ? fmt.duration(worker.heartbeat_age_s) : "—"}</dd>
        </div>
        <div>
          <dt>{t.workers.runtime}</dt>
          <dd className="mono">{worker ? fmt.duration(worker.runtime_s) : "—"}</dd>
        </div>
      </dl>
    </article>
  );
}
