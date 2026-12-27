import { type KeyboardEvent as ReactKeyboardEvent, type ReactNode, useEffect, useRef, useState } from "react";
import { useI18n } from "../i18n";
import { Button } from "./primitives";

// A held Enter must not both arm and accept a destructive action.
function ignoreRepeat(event: ReactKeyboardEvent<HTMLButtonElement>) {
  if (event.key === "Enter" && event.repeat) event.preventDefault();
}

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
  const triggerRef = useRef<HTMLButtonElement>(null);
  const groupRef = useRef<HTMLSpanElement>(null);
  const restoreFocus = useRef(false);
  const confirmRef = useRef<HTMLButtonElement>(null);

  function dismiss() {
    restoreFocus.current = !!groupRef.current?.contains(document.activeElement);
    setArmed(false);
  }

  useEffect(() => {
    if (!armed) {
      if (restoreFocus.current) triggerRef.current?.focus();
      restoreFocus.current = false;
      return;
    }
    confirmRef.current?.focus();
    const timer = window.setTimeout(dismiss, 5000);
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && dismiss();
    window.addEventListener("keydown", onKey);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("keydown", onKey);
    };
  }, [armed]);

  if (!armed) {
    return (
      <Button ref={triggerRef} onKeyDown={ignoreRepeat} size={size} variant={variant} icon={icon} onClick={() => setArmed(true)} disabled={disabled}>
        {children}
      </Button>
    );
  }
  return (
    <span ref={groupRef} className="confirm" role="group" aria-label={prompt}>
      {prompt}
      <Button
        ref={confirmRef}
        onKeyDown={ignoreRepeat}
        disabled={disabled}
        size="sm"
        variant="solid-danger"
        onClick={() => {
          setArmed(false);
          onConfirm();
        }}
      >
        {confirmLabel ?? t.common.confirm}
      </Button>
      <Button size="sm" variant="ghost" onClick={dismiss}>
        {t.common.keep}
      </Button>
    </span>
  );
}
