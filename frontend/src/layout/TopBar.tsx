import { Activity, Bell, Gauge, HardDrive, Menu, MemoryStick, OctagonX, Play, Cpu, MonitorCog } from "lucide-react";
import { type ReactNode, useState } from "react";
import { errorMessage } from "../api/client";
import { useKillSwitch, useSystemStatus, useTelemetry } from "../api/hooks";
import type { SystemStatus, Telemetry } from "../api/types";
import { Popover } from "../components/Popover";
import { Badge, Button, Tooltip } from "../components/primitives";
import { useToast } from "../components/Toast";
import { loadTone } from "../components/ResourceGauge";
import { mbToGb, pct, type Tone } from "../lib/format";
import { useCurrentAccount } from "./AccountContext";

const OVERALL: Record<SystemStatus["overall"], { tone: Tone; label: string }> = {
  RUNNING: { tone: "ok", label: "Running" },
  IDLE: { tone: "neutral", label: "Idle" },
  STOPPED: { tone: "danger", label: "Stopped" },
  DEGRADED: { tone: "warn", label: "Degraded" },
};

function MiniMeter({ label, icon, percent, text, tip }: {
  label: string;
  icon: ReactNode;
  percent: number | null;
  text: string;
  tip: ReactNode;
}) {
  const tone = percent === null ? "neutral" : loadTone(percent);
  return (
    <Tooltip content={tip} placement="below">
      <div className="rail__item" tabIndex={0} aria-label={`${label} ${text}`}>
        <span className="rail__label">
          {icon}
          {label}
        </span>
        <span className={`rail__value mono${percent === null ? " faint" : ""}`}>{text}</span>
        <span className="rail__track" aria-hidden>
          <span className={`rail__fill tone-${tone}`} style={{ width: `${percent ?? 0}%` }} />
        </span>
      </div>
    </Tooltip>
  );
}

function TelemetryRail({ t }: { t: Telemetry | undefined }) {
  if (!t) {
    return (
      <div className="rail" aria-label="Machine telemetry loading">
        {["CPU", "RAM", "GPU", "VRAM", "Disk"].map((l) => (
          <div className="rail__item" key={l}>
            <span className="rail__label">{l}</span>
            <span className="skeleton" style={{ width: 38, height: 10 }} />
          </div>
        ))}
      </div>
    );
  }
  const gpu = t.gpu;
  const vramPct = gpu.available ? (gpu.used_mb / gpu.total_mb) * 100 : null;
  const diskUsed = ((t.disk.total_gb - t.disk.free_gb) / t.disk.total_gb) * 100;
  return (
    <div className="rail" aria-label="Machine telemetry">
      <MiniMeter label="CPU" icon={<Cpu />} percent={t.cpu.percent} text={pct(t.cpu.percent)}
        tip={`${t.cpu.cores} logical cores, whole machine`} />
      <MiniMeter label="RAM" icon={<MemoryStick />} percent={t.ram.percent}
        text={`${t.ram.used_gb.toFixed(1)}/${Math.round(t.ram.total_gb)} GB`}
        tip={`${t.ram.used_gb.toFixed(1)} of ${t.ram.total_gb.toFixed(1)} GB in use, whole machine`} />
      <MiniMeter label="GPU" icon={<Activity />} percent={gpu.available ? gpu.utilization_pct : null}
        text={gpu.available ? (gpu.utilization_pct === null ? "n/a" : pct(gpu.utilization_pct)) : "n/a"}
        tip={gpu.available ? `${gpu.name} · driver ${gpu.driver}` : gpu.reason} />
      <MiniMeter label="VRAM" icon={<MonitorCog />} percent={vramPct}
        text={gpu.available ? `${mbToGb(gpu.used_mb)}/${mbToGb(gpu.total_mb)} GB` : "n/a"}
        tip={gpu.available ? `${mbToGb(gpu.used_mb)} / ${mbToGb(gpu.total_mb)} GB · ${gpu.name}` : gpu.reason} />
      <MiniMeter label="Disk" icon={<HardDrive />} percent={diskUsed} text={`${Math.round(t.disk.free_gb)} GB`}
        tip={`${t.disk.state}: ${t.disk.free_gb} GB free on the data drive (warning below ${t.disk.warning_gb} GB)`} />
    </div>
  );
}

function StopControl({ status }: { status: SystemStatus | undefined }) {
  const kill = useKillSwitch();
  const toast = useToast();
  const [terminate, setTerminate] = useState(false);
  const engaged = status?.kill_switch.engaged ?? false;

  if (engaged) {
    return (
      <Button
        variant="primary"
        size="sm"
        icon={<Play />}
        disabled={kill.isPending}
        onClick={() =>
          kill.mutate(
            { engaged: false },
            {
              onSuccess: () => toast("ok", "Factory released", "New jobs can start again."),
              onError: (e) => toast("error", "Could not release the stop", errorMessage(e)),
            },
          )
        }
      >
        Release stop
      </Button>
    );
  }
  return (
    <Popover
      label="Emergency stop"
      triggerClassName="btn btn--danger btn--sm stop-btn"
      trigger={
        <>
          <OctagonX />
          <span className="stop-btn__text">Stop</span>
        </>
      }
    >
      {(close) => (
        <div className="stop-panel">
          <div className="stop-panel__title">Stop the factory</div>
          <p className="faint">
            No new job starts until you release it. The setting is stored in the database, so it holds even if this
            page closes.
          </p>
          <label className="check">
            <input type="checkbox" checked={terminate} onChange={(e) => setTerminate(e.target.checked)} />
            <span>
              Also terminate running jobs
              <span className="check__hint" style={{ display: "block" }}>
                They go back to the queue without losing an attempt.
              </span>
            </span>
          </label>
          <div className="btn-row" style={{ justifyContent: "flex-end" }}>
            <Button size="sm" variant="ghost" onClick={close}>
              Cancel
            </Button>
            <Button
              size="sm"
              variant="solid-danger"
              icon={<OctagonX />}
              disabled={kill.isPending}
              onClick={() =>
                kill.mutate(
                  { engaged: true, reason: "Stopped from the Control Center", cancel_active: terminate },
                  {
                    onSuccess: () => {
                      toast("ok", "Factory stopped", terminate ? "Running jobs are being terminated." : "Running jobs finish; nothing new starts.");
                      close();
                    },
                    onError: (e) => toast("error", "Could not stop the factory", errorMessage(e)),
                  },
                )
              }
            >
              Stop now
            </Button>
          </div>
        </div>
      )}
    </Popover>
  );
}

export function TopBar({ onMenu }: { onMenu: () => void }) {
  const status = useSystemStatus();
  const telemetry = useTelemetry();
  const { accounts, slug, setSlug } = useCurrentAccount();
  const s = status.data;
  const overall = status.isError ? { tone: "danger" as Tone, label: "API offline" } : s ? OVERALL[s.overall] : null;
  const notices = s?.notices ?? [];

  return (
    <header className="topbar">
      <Button variant="ghost" iconOnly icon={<Menu />} className="topbar__menu" onClick={onMenu}>
        Open navigation
      </Button>

      <label className="acct-select">
        <span className="visually-hidden">Current account</span>
        <span className="acct-select__avatar" aria-hidden>
          {accounts.find((a) => a.slug === slug)?.name.slice(0, 1) ?? "·"}
        </span>
        <select
          className="acct-select__control"
          value={slug ?? ""}
          onChange={(e) => setSlug(e.target.value)}
          disabled={!accounts.length}
        >
          {!accounts.length && <option value="">No accounts</option>}
          {accounts.map((a) => (
            <option key={a.slug} value={a.slug}>
              {a.name}
            </option>
          ))}
        </select>
      </label>

      <div className="topbar__status">
        {overall ? (
          <Tooltip
            placement="below"
            content={
              s
                ? `${s.supervisor_running ? `${s.workers_live} worker(s) online` : "Supervisor not running"} · checked ${new Date(s.checked_at).toLocaleTimeString()}`
                : "The API did not answer"
            }
          >
            <Badge tone={overall.tone} pulse={s?.overall === "RUNNING"}>
              {overall.label}
            </Badge>
          </Tooltip>
        ) : (
          <span className="skeleton" style={{ width: 64, height: 20 }} />
        )}
        {s && (
          <Tooltip placement="below" content={`${s.jobs.active} running · ${s.jobs.waiting} waiting in the queue`}>
            <span className="jobs-pill mono" tabIndex={0}>
              <span className={`jobs-pill__dot${s.jobs.active ? " is-live" : ""}`} aria-hidden />
              {s.jobs.active} <span className="faint">active</span>
              <span className="jobs-pill__sep" aria-hidden />
              {s.jobs.waiting} <span className="faint">queued</span>
            </span>
          </Tooltip>
        )}
      </div>

      <div className="grow" />
      <TelemetryRail t={telemetry.data} />
      <Popover label="Machine resources" className="rail-compact" trigger={<Gauge />}>
        {() => (
          <div className="rail-stack">
            <div className="notices__head">Resources</div>
            <TelemetryRail t={telemetry.data} />
          </div>
        )}
      </Popover>

      <Popover
        label={`Notifications${notices.length ? ` (${notices.length})` : ""}`}
        trigger={
          <>
            <Bell />
            {notices.length > 0 && <span className="bell-count mono">{notices.length}</span>}
          </>
        }
      >
        {() => (
          <div className="notices">
            <div className="notices__head">Notifications</div>
            {notices.length === 0 ? (
              <p className="faint notices__empty">Nothing needs your attention.</p>
            ) : (
              <ul>
                {notices.map((n) => (
                  <li key={n.title} className={`notice notice--${n.level}`}>
                    <span className="notice__bar" aria-hidden />
                    <div>
                      <div className="notice__title">{n.title}</div>
                      <div className="notice__detail">{n.detail}</div>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </Popover>
      <StopControl status={s} />
    </header>
  );
}
