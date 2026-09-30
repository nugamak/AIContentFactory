import type { UseQueryResult } from "@tanstack/react-query";
import { AlertCircle, CloudOff, Construction, RotateCcw } from "lucide-react";
import type { ReactNode } from "react";
import { ApiError, errorMessage } from "../api/client";
import { Button, SkeletonRows } from "./primitives";

export function EmptyState({
  icon,
  title,
  children,
  action,
  compact = false,
  center = false,
}: {
  icon?: ReactNode;
  title: string;
  children?: ReactNode;
  action?: ReactNode;
  compact?: boolean;
  center?: boolean;
}) {
  return (
    <div className={`state${compact ? " state--compact" : ""}${center ? " state--center" : ""}`}>
      {icon && <div className="state__icon">{icon}</div>}
      <p className="state__title">{title}</p>
      {children && <div className="state__text">{children}</div>}
      {action && <div className="state__actions">{action}</div>}
    </div>
  );
}

export function ErrorState({ error, onRetry, compact }: { error: unknown; onRetry?: () => void; compact?: boolean }) {
  const offline = error instanceof ApiError && error.offline;
  return (
    <div className={`state state--error${compact ? " state--compact" : ""}`} role="alert">
      <div className="state__icon">{offline ? <CloudOff /> : <AlertCircle />}</div>
      <p className="state__title">{offline ? "Factory API is offline" : "Could not load this"}</p>
      <div className="state__text">
        {offline ? (
          <>
            Start it with <code className="mono">.\factory.cmd serve</code> and this page reconnects on its own.
          </>
        ) : (
          errorMessage(error)
        )}
      </div>
      {onRetry && (
        <div className="state__actions">
          <Button size="sm" icon={<RotateCcw />} onClick={onRetry}>
            Try again
          </Button>
        </div>
      )}
    </div>
  );
}

/** Placeholder for a section whose engine arrives in a later phase. */
export function ComingSoon({
  title,
  phase,
  children,
  compact,
}: {
  title: string;
  phase: string;
  children?: ReactNode;
  compact?: boolean;
}) {
  return (
    <EmptyState icon={<Construction />} title={title} compact={compact}>
      <span className="eyebrow" style={{ display: "block", marginBottom: 6 }}>
        Arrives in {phase}
      </span>
      {children}
    </EmptyState>
  );
}

/** Renders loading, error and empty states for a query, then the content. */
export function QueryView<T>({
  query,
  children,
  loading,
  isEmpty,
  empty,
}: {
  query: UseQueryResult<T>;
  children: (data: T) => ReactNode;
  loading?: ReactNode;
  isEmpty?: (data: T) => boolean;
  empty?: ReactNode;
}) {
  if (query.isPending) return <>{loading ?? <SkeletonRows />}</>;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} compact />;
  if (isEmpty?.(query.data) && empty) return <>{empty}</>;
  return <>{children(query.data)}</>;
}
