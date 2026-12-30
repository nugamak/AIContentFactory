import { useCallback, useLayoutEffect, useRef } from "react";
import type { UseQueryResult } from "@tanstack/react-query";
import { CircleAlert, RotateCcw } from "lucide-react";
import { ApiError } from "../api/client";
import { Button } from "../components/primitives";
import { useI18n } from "../i18n";
import { useLocalCopy } from "../pages/socialTools";

// Keep the same retry button through a pending read, also when the first
// request failed without cached data. A retry never invokes an export action.
export function useReadRecovery<T extends HTMLElement = HTMLSelectElement>(
  query: UseQueryResult, title: string, malformed = false, retryHint?: string
) {
  const t = useLocalCopy();
  const {t:messages} = useI18n();
  const target = useRef<T>(null);
  const restore = useRef(false);
  const retry = useRef<HTMLButtonElement>(null);
  // Only restore focus if it was in the region that disappeared.
  const region = useCallback((node: HTMLDivElement | null) => {
    if (node) return () => { restore.current = node.contains(document.activeElement); };
  }, []);
  const failed = query.isError || query.isPaused || (query.isPending && query.isFetched) || malformed;
  useLayoutEffect(() => {
    if (restore.current && document.activeElement === document.body) {
      (failed ? retry.current : target.current)?.focus();
    }
    restore.current = false;
  }, [failed]);

  const busy = query.fetchStatus !== "idle";
  const code = query.error instanceof ApiError ? query.error.status : null;
  const hint = query.isPaused ? t("Ждём подключения к сети.", "Waiting for a network connection.")
    : busy ? t("Обновляем данные…", "Refreshing data…")
    : code === 401 || code === 403 ? t("Проверьте права доступа к этому аккаунту.", "Check your access to this account.")
    : code === 404 ? t("Данные недоступны. Проверьте аккаунт и выпуск.", "Data unavailable. Check the account and entry.")
    : malformed ? t("Сервер вернул неполные данные. Загрузите их заново.", "The server returned incomplete data. Reload it to continue.")
    : retryHint ?? t("Повторная загрузка не запустит экспорт.", "Retrying will not start an export.");

  const issue = failed && <div key="failure" ref={region} className="export-read-error">
    <div role={busy ? "status" : "alert"}>
      <strong><CircleAlert aria-hidden size={18}/>{title}</strong>
      <p>{hint}</p>
    </div>
    <Button ref={retry} aria-disabled={busy} aria-busy={busy} icon={<RotateCcw/>}
      onKeyDown={e=>{ if (e.key==="Enter" && e.repeat) e.preventDefault(); }}
      onClick={()=>{ if (!busy) void query.refetch({cancelRefetch:false}); }}>
      {messages.common.tryAgain}
    </Button>
  </div>;
  return {issue, target, region};
}
