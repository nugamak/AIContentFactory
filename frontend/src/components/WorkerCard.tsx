import { Cpu, Globe, Send, Sparkles } from "lucide-react";
import type { ReactNode } from "react";
import type { WorkerRow } from "../api/types";
import { duration, shortId, type Tone } from "../lib/format";
import { Badge } from "./primitives";

const KIND_ICON: Record<string, ReactNode> = {
  CPU: <Cpu />,
  NET: <Globe />,
  PUB: <Send />,
  AI: <Sparkles />,
  GPU: <Cpu />,
};

const KIND_ROLE: Record<string, string> = {
  CPU: "Probe, proxies, render, tracking",
  NET: "Discovery API, downloads",
  PUB: "Publishing, reconciliation",
  AI: "LLM calls, structured output",
  GPU: "Whisper, vision — one job per process",
};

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

const TONE: Record<SlotState, Tone> = { IDLE: "ok", BUSY: "accent", WAITING: "warn", ERROR: "danger", OFFLINE: "neutral" };

export function WorkerCard({ slot, worker }: { slot: string; worker?: WorkerRow }) {
  const kind = slot.replace(/\d+$/, "");
  const state = slotState(worker);
  return (
    <article className="worker card" aria-label={`Worker ${slot}`}>
      <div className="worker__head">
        <span className="worker__icon" aria-hidden>
          {KIND_ICON[kind]}
        </span>
        <div className="grow">
          <div className="worker__name mono">{slot}</div>
          <div className="worker__role faint truncate">{KIND_ROLE[kind]}</div>
        </div>
        <Badge tone={TONE[state]} pulse={state === "BUSY"}>
          {state}
        </Badge>
      </div>
      <dl className="worker__stats">
        <div>
          <dt>PID</dt>
          <dd className="mono">{worker?.pid ?? "—"}</dd>
        </div>
        <div>
          <dt>Job</dt>
          <dd className="mono">{worker?.current_job_id ? shortId(worker.current_job_id) : "—"}</dd>
        </div>
        <div>
          <dt>Heartbeat</dt>
          <dd className="mono">{worker ? `${Math.round(worker.heartbeat_age_s)}s` : "—"}</dd>
        </div>
        <div>
          <dt>Runtime</dt>
          <dd className="mono">{worker ? duration(worker.runtime_s) : "—"}</dd>
        </div>
      </dl>
    </article>
  );
}
