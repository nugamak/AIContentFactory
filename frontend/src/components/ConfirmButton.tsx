import { type ReactNode, useEffect, useRef, useState } from "react";
import { useI18n } from "../i18n";
import { Button } from "./primitives";

/**
 * Destructive action with an inline confirmation instead of a modal:
 * first click arms it, the second confirms; Escape or 5 s disarms it.
 */
export function ConfirmButton({
  children,
  confirmLabel,
  prompt,
  onConfirm,
  icon,
  size = "sm",
  variant = "danger",
  disabled,
}: {
  children: ReactNode;
  confirmLabel?: string;
  prompt: string;
  onConfirm: () => void;
  icon?: ReactNode;
  size?: "sm" | "md";
  variant?: "danger" | "default" | "ghost";
  disabled?: boolean;
}) {
  const { t } = useI18n();
  const [armed, setArmed] = useState(false);
  const confirmRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!armed) return;
    confirmRef.current?.focus();
    const timer = window.setTimeout(() => setArmed(false), 5000);
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setArmed(false);
    window.addEventListener("keydown", onKey);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("keydown", onKey);
    };
  }, [armed]);

  if (!armed) {
    return (
      <Button size={size} variant={variant} icon={icon} onClick={() => setArmed(true)} disabled={disabled}>
        {children}
      </Button>
    );
  }
  return (
    <span className="confirm" role="group" aria-label={prompt}>
      {prompt}
      <Button
        ref={confirmRef}
        size="sm"
        variant="solid-danger"
        onClick={() => {
          setArmed(false);
          onConfirm();
        }}
      >
        {confirmLabel ?? t.common.confirm}
      </Button>
      <Button size="sm" variant="ghost" onClick={() => setArmed(false)}>
        {t.common.keep}
      </Button>
    </span>
  );
}
