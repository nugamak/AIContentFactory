import type { ReactNode } from "react";
import type { Tone } from "../lib/format";

const TONE_VAR: Record<Tone, string> = {
  ok: "var(--ok)",
  warn: "var(--warn)",
  danger: "var(--danger)",
  info: "var(--info)",
  accent: "var(--accent)",
  neutral: "var(--neutral)",
  demo: "var(--demo)",
};

export function loadTone(percent: number, warnAt = 75, dangerAt = 90): Tone {
  if (percent >= dangerAt) return "danger";
  if (percent >= warnAt) return "warn";
  return "accent";
}

/** Horizontal meter. `percent = null` renders an unavailable meter with the reason. */
export function ResourceGauge({
  label,
  icon,
  percent,
  value,
  sub,
  tone,
}: {
  label: string;
  icon?: ReactNode;
  percent: number | null;
  value: ReactNode;
  sub?: ReactNode;
  tone?: Tone;
}) {
  const clamped = percent === null ? 0 : Math.max(0, Math.min(100, percent));
  const t = tone ?? (percent === null ? "neutral" : loadTone(clamped));
  return (
    <div className="gauge">
      <div className="gauge__row">
        <span className="gauge__label">
          {icon}
          {label}
        </span>
        <span className="gauge__value">{value}</span>
      </div>
      <div
        className="gauge__track"
        role="meter"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent === null ? undefined : Math.round(clamped)}
        aria-valuetext={percent === null ? "unavailable" : `${Math.round(clamped)}%`}
      >
        <span className="gauge__fill" style={{ width: `${clamped}%`, ["--tone" as string]: TONE_VAR[t] }} />
      </div>
      {sub !== undefined && <span className="gauge__sub">{sub}</span>}
    </div>
  );
}
