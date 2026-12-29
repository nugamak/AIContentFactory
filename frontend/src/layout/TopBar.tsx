import { Activity, Bell, Cpu, Gauge, HardDrive, Menu, MemoryStick, MonitorCog, OctagonX, Play } from "lucide-react";
import { type ReactNode, type Ref, useCallback, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { errorMessage } from "../api/client";
import { useKillSwitch, useSystemStatus, useTelemetry } from "../api/hooks";
import type { Notice, SystemStatus, Telemetry } from "../api/types";
import { Popover } from "../components/Popover";
import { Badge, Button, Tooltip } from "../components/primitives";
import { loadTone } from "../components/ResourceGauge";
import { useToast } from "../components/Toast";
import { useI18n } from "../i18n";
import { mbToGb, pct, type Tone, useFmt } from "../lib/format";
import { accountSwitchPath, useCurrentAccount } from "./AccountContext";

const OVERALL_TONE: Record<SystemStatus["overall"], Tone> = { RUNNING: "ok", IDLE: "neutral", STOPPED: "danger", DEGRADED: "warn" };

function MiniMeter({ label, icon, percent, text, tip }: { label: string; icon: ReactNode; percent: number | null; text: string; tip: ReactNode }) {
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

function TelemetryRail({ t: tel }: { t: Telemetry | undefined }) {
  const { t, f } = useI18n();
  if (!tel) {
    return (
      <div className="rail" aria-label={t.topbar.telemetryLoading}>
        {["CPU", "RAM", "GPU", "VRAM", "DISK"].map((l) => (
          <div className="rail__item" key={l}>
            <span className="rail__label">{l}</span>
            <span className="skeleton" style={{ width: 38, height: 10 }} />
          </div>
        ))}
      </div>
    );
  }
  const gpu = tel.gpu;
  const gbUnit = t.common.gb;
  const vramPct = gpu.available ? (gpu.used_mb / gpu.total_mb) * 100 : null;
  const diskUsed = ((tel.disk.total_gb - tel.disk.free_gb) / tel.disk.total_gb) * 100;
  return (
    <div className="rail" aria-label={t.topbar.telemetry}>
      <MiniMeter label="CPU" icon={<Cpu />} percent={tel.cpu.percent} text={pct(tel.cpu.percent)} tip={f(t.topbar.cpuTip, { n: tel.cpu.cores })} />
      <MiniMeter
        label="RAM"
        icon={<MemoryStick />}
        percent={tel.ram.percent}
        text={`${tel.ram.used_gb.toFixed(1)}/${Math.round(tel.ram.total_gb)} ${gbUnit}`}
        tip={f(t.topbar.ramTip, { u: tel.ram.used_gb.toFixed(1), t: tel.ram.total_gb.toFixed(1) })}
      />
      <MiniMeter
        label="GPU"
        icon={<Activity />}
        percent={gpu.available ? gpu.utilization_pct : null}
        text={gpu.available && gpu.utilization_pct !== null ? pct(gpu.utilization_pct) : t.common.notAvailable}
        tip={gpu.available ? `${gpu.name} · ${f(t.workers.driver, { v: gpu.driver })}` : t.common.gpuUnavailable}
      />
      <MiniMeter
        label="VRAM"
        icon={<MonitorCog />}
        percent={vramPct}
        text={gpu.available ? `${mbToGb(gpu.used_mb)}/${mbToGb(gpu.total_mb)} ${gbUnit}` : t.common.notAvailable}
        tip={gpu.available ? `${mbToGb(gpu.used_mb)} / ${mbToGb(gpu.total_mb)} ${gbUnit} · ${gpu.name}` : t.common.gpuUnavailable}
      />
      <MiniMeter
        label="DISK"
        icon={<HardDrive />}
        percent={diskUsed}
        text={`${Math.round(tel.disk.free_gb)} ${gbUnit}`}
        tip={f(t.topbar.diskTip, { free: tel.disk.free_gb, warn: tel.disk.warning_gb })}
      />
    </div>
  );
}

function StopControl({ status }: { status: SystemStatus | undefined }) {
  const { t } = useI18n();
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
              onSuccess: () => toast("ok", t.topbar.released, t.topbar.releasedDetail),
              onError: (e) => toast("error", t.topbar.releaseFailed, errorMessage(e)),
            },
          )
        }
      >
        {t.topbar.releaseStop}
      </Button>
    );
  }
  return (
    <Popover
      label={t.topbar.emergencyStop}
      triggerClassName="btn btn--danger btn--sm stop-btn"
      trigger={
        <>
          <OctagonX />
          <span className="stop-btn__text">{t.topbar.stop}</span>
        </>
      }
    >
      {(close) => (
        <div className="stop-panel">
          <div className="stop-panel__title">{t.topbar.stopTitle}</div>
          <p className="faint">{t.topbar.stopText}</p>
          <label className="check">
            <input type="checkbox" checked={terminate} onChange={(e) => setTerminate(e.target.checked)} />
            <span>
              {t.topbar.alsoTerminate}
              <span className="check__hint" style={{ display: "block" }}>
                {t.topbar.alsoTerminateHint}
              </span>
            </span>
          </label>
          <div className="btn-row" style={{ justifyContent: "flex-end" }}>
            <Button size="sm" variant="ghost" onClick={close}>
              {t.common.cancel}
            </Button>
            <Button
              size="sm"
              variant="solid-danger"
              icon={<OctagonX />}
              disabled={kill.isPending}
              onClick={() =>
                kill.mutate(
                  { engaged: true, reason: t.topbar.stopReason, cancel_active: terminate },
                  {
                    onSuccess: () => {
                      toast("ok", t.topbar.stopped, terminate ? t.topbar.stoppedTerminate : t.topbar.stoppedKeep);
                      close();
                    },
                    onError: (e) => toast("error", t.topbar.stopFailed, errorMessage(e)),
                  },
                )
              }
            >
              {t.topbar.stopNow}
            </Button>
          </div>
        </div>
      )}
    </Popover>
  );
}

/**
 * The global account selector shows "All accounts" on a whole-factory page.
 * It shares the sidebar’s account switch policy.
 */
function AccountSelect() {
  const { t, lang } = useI18n();
  const navigate = useNavigate();
  const { accounts, slug, section, accountsStatus } = useCurrentAccount();
  const unavailable = accountsStatus === "error";
  const disabled = unavailable || !accounts.length;
  const { search } = useLocation();
  const current = unavailable ? undefined : accounts.find((a) => a.slug === slug);
  const restore = useRef(false);
  // A disabled select drops keyboard focus. Keep it on its label until the list returns.
  const label = useCallback((node: HTMLLabelElement | null) => {
    if (!node) return;
    if (restore.current && document.activeElement === document.body) {
      (node.querySelector<HTMLSelectElement>("select:enabled") ?? node).focus({ preventScroll: true });
    }
    return () => { restore.current = node.contains(document.activeElement); };
  }, []);

  return (
    <label className="acct-select" key={disabled ? "disabled" : "ready"} ref={label} tabIndex={disabled ? -1 : undefined}>
      <span className="visually-hidden">{t.topbar.currentAccount}</span>
      {!unavailable && <span className="acct-select__avatar" aria-hidden>
        {current?.name.slice(0, 1) ?? "·"}
      </span>}
      <select
        className="acct-select__control"
        value={current ? current.slug : ""}
        onChange={(e) => navigate(e.target.value ? accountSwitchPath(e.target.value, section, search) : "/")}
        disabled={disabled}
      >
        {unavailable ? <option value="">{lang === "ru" ? "Список недоступен" : "List unavailable"}</option> :
          <option value="">{accounts.length ? t.topbar.allAccounts : t.topbar.noAccounts}</option>}
        {!unavailable && accounts.map((a) => (
          <option key={a.slug} value={a.slug}>
            {a.name}
          </option>
        ))}
      </select>
    </label>
  );
}

export function useNoticeText() {
  const { t, f } = useI18n();
  return (n: Notice) => {
    const m = t.notices[n.code];
    return m ? { title: f(m.title, n.params), detail: f(m.detail, n.params) } : { title: n.title, detail: n.detail };
  };
}

export function TopBar({ onMenu, menuOpen, menuRef }: { onMenu: () => void; menuOpen: boolean; menuRef: Ref<HTMLButtonElement> }) {
  const { t, f, plural } = useI18n();
  const fmt = useFmt();
  const noticeText = useNoticeText();
  const status = useSystemStatus();
  const telemetry = useTelemetry();
  const s = status.data;
  const overall = status.isError
    ? { tone: "danger" as Tone, label: t.enums.overall.OFFLINE }
    : s
      ? { tone: OVERALL_TONE[s.overall], label: t.enums.overall[s.overall] }
      : null;
  const notices = s?.notices ?? [];

  return (
    <header className="topbar">
      <Button ref={menuRef} variant="ghost" iconOnly icon={<Menu />} className="topbar__menu" onClick={onMenu}
        aria-expanded={menuOpen} aria-controls="studio-navigation">
        {t.nav.open}
      </Button>

      <AccountSelect />

      <div className="topbar__status">
        {overall ? (
          <Tooltip
            placement="below"
            content={
              s
                ? `${s.supervisor_running ? plural(s.workers_live, t.topbar.workersOnline) : t.topbar.supervisorOff} · ${f(t.topbar.checked, { time: fmt.time(s.checked_at) })}`
                : t.topbar.apiNoAnswer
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
          <Tooltip placement="below" content={f(t.topbar.jobsTip, { a: s.jobs.active, w: s.jobs.waiting })}>
            <span className="jobs-pill mono" tabIndex={0}>
              <span className={`jobs-pill__dot${s.jobs.active ? " is-live" : ""}`} aria-hidden />
              {s.jobs.active} <span className="faint">{t.topbar.active}</span>
              <span className="jobs-pill__sep" aria-hidden />
              {s.jobs.waiting} <span className="faint">{t.topbar.queued}</span>
            </span>
          </Tooltip>
        )}
      </div>

      <div className="grow" />
      <TelemetryRail t={telemetry.data} />
      <Popover label={t.topbar.machineResources} className="rail-compact" trigger={<Gauge />}>
        {() => (
          <div className="rail-stack">
            <div className="notices__head">{t.topbar.resources}</div>
            <TelemetryRail t={telemetry.data} />
          </div>
        )}
      </Popover>

      <Popover
        label={`${t.topbar.notifications}${notices.length ? ` (${notices.length})` : ""}`}
        trigger={
          <>
            <Bell />
            {notices.length > 0 && <span className="bell-count mono">{notices.length}</span>}
          </>
        }
      >
        {() => (
          <div className="notices">
            <div className="notices__head">{t.topbar.notifications}</div>
            {notices.length === 0 ? (
              <p className="faint notices__empty">{t.topbar.nothing}</p>
            ) : (
              <ul>
                {notices.map((n) => {
                  const text = noticeText(n);
                  return (
                    <li key={n.code} className={`notice notice--${n.level}`}>
                      <span className="notice__bar" aria-hidden />
                      <div>
                        <div className="notice__title">{text.title}</div>
                        <div className="notice__detail">{text.detail}</div>
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        )}
      </Popover>
      <StopControl status={s} />
    </header>
  );
}
