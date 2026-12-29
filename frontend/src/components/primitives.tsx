import { type ButtonHTMLAttributes, type ReactNode, forwardRef, useId } from "react";
import { Link } from "react-router-dom";
import type { JobState, Platform } from "../api/types";
import { useI18n } from "../i18n";
import { JOB_TONE, type Tone } from "../lib/format";

/* ---------- Button ---------- */

type ButtonVariant = "default" | "primary" | "ghost" | "danger" | "solid-danger";

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: "sm" | "md" | "lg";
  icon?: ReactNode;
  iconOnly?: boolean;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = "default", size = "md", icon, iconOnly, className = "", children, type = "button", ...rest },
  ref,
) {
  const classes = [
    "btn",
    variant !== "default" && `btn--${variant}`,
    size !== "md" && `btn--${size}`,
    iconOnly && "btn--icon",
    className,
  ]
    .filter(Boolean)
    .join(" ");
  return (
    <button ref={ref} type={type} className={classes} {...rest}>
      {icon}
      {iconOnly ? <span className="visually-hidden">{children}</span> : children}
    </button>
  );
});

export function ButtonLink({
  to,
  state,
  ref,
  onClick,
  children,
  icon,
  variant = "default",
  size = "md",
}: {
  to: string;
  state?: unknown;
  ref?: React.Ref<HTMLAnchorElement>;
  onClick?: React.MouseEventHandler<HTMLAnchorElement>;
  children: ReactNode;
  icon?: ReactNode;
  variant?: ButtonVariant;
  size?: "sm" | "md" | "lg";
}) {
  const classes = ["btn", variant !== "default" && `btn--${variant}`, size !== "md" && `btn--${size}`]
    .filter(Boolean)
    .join(" ");
  return (
    <Link to={to} state={state} className={classes} ref={ref} onClick={onClick}>
      {icon}
      {children}
    </Link>
  );
}

/* ---------- Badges ---------- */

export function Badge({
  tone = "neutral",
  children,
  dot = true,
  pulse = false,
  title,
}: {
  tone?: Tone;
  children: ReactNode;
  dot?: boolean;
  pulse?: boolean;
  title?: string;
}) {
  return (
    <span className={`badge tone-${tone}${pulse ? " badge--pulse" : ""}`} title={title}>
      {dot && <span className="badge__dot" aria-hidden />}
      {children}
    </span>
  );
}

/** Canonical state in data; translated label on screen. */
export function JobStateBadge({ state }: { state: JobState }) {
  const { t } = useI18n();
  return (
    <Badge tone={JOB_TONE[state]} pulse={state === "RUNNING"} title={state}>
      {t.enums.jobState[state]}
    </Badge>
  );
}

/** Marks any value that is sample data, never live system state. */
export function DemoBadge({ short = false }: { short?: boolean }) {
  const { t } = useI18n();
  return (
    <Badge tone="demo" title={t.common.demoTip}>
      {short ? t.common.demo : t.common.demoData}
    </Badge>
  );
}

export function Chip({ children, icon }: { children: ReactNode; icon?: ReactNode }) {
  return (
    <span className="chip">
      {icon}
      {children}
    </span>
  );
}

const PLATFORM_MONO: Record<Platform, string> = { YOUTUBE: "YT", TIKTOK: "TT", INSTAGRAM: "IG" };
/** Brand names are not translated. */
export const PLATFORM_NAME: Record<Platform, string> = { YOUTUBE: "YouTube", TIKTOK: "TikTok", INSTAGRAM: "Instagram" };

/** Neutral monogram, deliberately not a brand logo. */
export function PlatformMark({ platform, withLabel = false }: { platform: Platform; withLabel?: boolean }) {
  return (
    <span className="platform-mark" title={PLATFORM_NAME[platform]}>
      <span className="platform-mark__glyph" aria-hidden>
        {PLATFORM_MONO[platform]}
      </span>
      {withLabel ? (
        <span>{PLATFORM_NAME[platform]}</span>
      ) : (
        <span className="visually-hidden">{PLATFORM_NAME[platform]}</span>
      )}
    </span>
  );
}

/* ---------- Tooltip ---------- */

export function Tooltip({
  content,
  children,
  placement = "top",
  align = "center",
}: {
  content: ReactNode;
  children: ReactNode;
  placement?: "top" | "below";
  align?: "center" | "end";
}) {
  const id = useId();
  return (
    <span className={`tip${placement === "below" ? " tip--below" : ""}${align === "end" ? " tip--end" : ""}`}>
      <span aria-describedby={id} style={{ display: "inline-flex" }}>
        {children}
      </span>
      <span role="tooltip" id={id} className="tip__bubble">
        {content}
      </span>
    </span>
  );
}

/* ---------- Card ---------- */

export function Card({
  title,
  icon,
  meta,
  actions,
  children,
  flush = false,
  footer,
  className = "",
  id,
}: {
  title?: ReactNode;
  icon?: ReactNode;
  meta?: ReactNode;
  actions?: ReactNode;
  children?: ReactNode;
  flush?: boolean;
  footer?: ReactNode;
  className?: string;
  id?: string;
}) {
  const headingId = useId();
  return (
    <section className={`card ${className}`} aria-labelledby={title ? headingId : undefined} id={id}>
      {(title || actions || meta) && (
        <header className="card__head">
          <h2 className="card__title" id={headingId}>
            {icon}
            <span className="truncate">{title}</span>
          </h2>
          <div className="row">
            {meta && <span className="card__meta">{meta}</span>}
            {actions}
          </div>
        </header>
      )}
      {children !== undefined && <div className={flush ? "card__body--flush" : "card__body"}>{children}</div>}
      {footer && <footer className="card__foot">{footer}</footer>}
    </section>
  );
}

/* ---------- Callout ---------- */

export function Callout({
  tone = "info",
  icon,
  children,
}: {
  tone?: "info" | "warn" | "danger" | "demo" | "neutral";
  icon?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className={`callout${tone !== "neutral" ? ` callout--${tone}` : ""}`} role={tone === "danger" ? "alert" : undefined}>
      {icon}
      <div>{children}</div>
    </div>
  );
}

/* ---------- Skeleton ---------- */

export function Skeleton({ width = "100%", height = 12, radius }: { width?: number | string; height?: number; radius?: number }) {
  return <span className="skeleton" style={{ width, height, borderRadius: radius }} aria-hidden />;
}

export function SkeletonRows({ rows = 4, height = 14 }: { rows?: number; height?: number }) {
  const { t } = useI18n();
  return (
    <div className="stack-sm" role="status" aria-label={t.common.loading}>
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} height={height} width={`${92 - ((i * 13) % 30)}%`} />
      ))}
    </div>
  );
}

/* ---------- Segmented control ---------- */

export function Segmented<T extends string | number>({
  name,
  value,
  options,
  onChange,
  label,
}: {
  name: string;
  value: T;
  options: { value: T; label: ReactNode }[];
  onChange: (value: T) => void;
  label: string;
}) {
  return (
    <div className="seg" role="radiogroup" aria-label={label}>
      {options.map((o) => (
        <label key={String(o.value)} className="seg__opt">
          <input
            type="radio"
            name={name}
            value={String(o.value)}
            checked={o.value === value}
            onChange={() => onChange(o.value)}
          />
          {o.label}
        </label>
      ))}
    </div>
  );
}

/* ---------- Field ---------- */

export function Field({
  label,
  hint,
  error,
  children,
  htmlFor,
}: {
  label: ReactNode;
  hint?: ReactNode;
  error?: string | null;
  children: ReactNode;
  htmlFor?: string;
}) {
  return (
    <div className="field">
      {htmlFor ? (
        <label className="field__label" htmlFor={htmlFor}>
          {label}
        </label>
      ) : (
        <span className="field__label">{label}</span>
      )}
      {children}
      {error ? <span className="field__error">{error}</span> : hint ? <span className="field__hint">{hint}</span> : null}
    </div>
  );
}
