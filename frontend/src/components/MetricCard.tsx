import type { ReactNode } from "react";

/** One number with a label. `value = null` means "not measured", shown as an em dash, never as 0. */
export function MetricCard({
  label,
  value,
  icon,
  hint,
  unit,
}: {
  label: string;
  value: number | string | null;
  icon?: ReactNode;
  hint?: ReactNode;
  unit?: string;
}) {
  const missing = value === null;
  return (
    <div className="metric">
      <span className="metric__label">
        {icon}
        {label}
      </span>
      <span className={`metric__value${missing ? " metric__value--muted" : ""}`}>
        {missing ? "—" : value}
        {!missing && unit && <small className="faint" style={{ fontSize: 13, marginLeft: 3 }}>{unit}</small>}
      </span>
      <span className="metric__hint">{hint}</span>
    </div>
  );
}
