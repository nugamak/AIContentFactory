import { ApiError, errorMessage } from "../../api/client";
import type { Coded, RunState } from "../../api/types";
import { Badge } from "../../components/primitives";
import { useI18n } from "../../i18n";
import type { Tone } from "../../lib/format";

export const RUN_TONE: Record<RunState, Tone> = {
  QUEUED: "info",
  RUNNING: "accent",
  WAITING_RETRY: "warn",
  COMPLETED: "ok",
  FAILED: "danger",
  CANCELLED: "neutral",
};

export const LEVEL_TONE: Record<"HIGH" | "MEDIUM" | "LOW", Tone> = { HIGH: "ok", MEDIUM: "info", LOW: "neutral" };

export function RunStateBadge({ state }: { state: RunState }) {
  const { t } = useI18n();
  return (
    <Badge tone={RUN_TONE[state]} pulse={state === "RUNNING"} title={state}>
      {t.discovery.runState[state]}
    </Badge>
  );
}

/** A terminal command, shown and never run by the page. */
export function Cmd({ children }: { children: string }) {
  return (
    <code className="code" translate="no">
      {children}
    </code>
  );
}

type Params = Record<string, string | number | null | undefined>;

function clean(params: Params): Record<string, string | number> {
  const out: Record<string, string | number> = {};
  for (const [k, v] of Object.entries(params)) if (v !== null && v !== undefined) out[k] = v;
  return out;
}

/**
 * Factory codes to words. Codes are canonical; the words are the UI's. An
 * unknown code falls back to the server's own Factory wording, never to raw
 * provider text (the backend never passes that on).
 */
export function useDiscoveryText() {
  const { t, f } = useI18n();
  const x = t.discovery;
  const lookup = <T extends Record<string, string>>(table: T, code: string): string | undefined =>
    Object.prototype.hasOwnProperty.call(table, code) ? table[code as keyof T] : undefined;

  const code = (value: string, fallback?: string | null): string => lookup(x.code, value) ?? fallback ?? value;
  return {
    code,
    reason(r: Coded): string {
      if (r.code === "AI_NOTE") return f(x.aiNote, { text: String(r.params.text ?? "") });
      const text = lookup(x.reason, r.code);
      return text ? f(text, clean(r.params)) : r.code;
    },
    warning(w: Coded): string {
      const text = lookup(x.warning, w.code);
      if (!text) return w.code;
      const params = clean(w.params);
      if (typeof params.reason === "string") params.reason = code(params.reason); // a Factory code, as words
      return f(text, params);
    },
    filter(value: string | null): string {
      return (value && lookup(x.filterReason, value)) ?? value ?? "";
    },
    /** An API error as words: the code's text when known; INVALID_PARAMS keeps the server's field detail. */
    error(err: unknown): string {
      if (err instanceof ApiError && err.code) {
        const text = code(err.code, err.message);
        return err.code === "INVALID_PARAMS" ? `${text}: ${err.message}` : text;
      }
      return errorMessage(err);
    },
  };
}

/** "12:34" or "1:02:03" for a source's duration. */
export function clock(seconds: number): string {
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = Math.floor(seconds % 60);
  const mm = h > 0 ? String(m).padStart(2, "0") : String(m);
  return `${h > 0 ? `${h}:` : ""}${mm}:${String(s).padStart(2, "0")}`;
}
