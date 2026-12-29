import { useLocation } from "react-router-dom";
import type { Account } from "../api/types";

// Only an opaque key travels in router history. The search string, scroll
// position and account identity stay in this tab, for the last trip only.
type View = {
  source: string;
  accountId: string;
  slug: string;
  filter: string;
  group: number;
  reverse: boolean;
  attention: boolean;
  mode: number;
  offset: number;
  jobId?: string;
};

let lastVisit: View | undefined;

export function rememberControl(view: View) {
  lastVisit = view;
}

export function useControlOrigin(account: Account) {
  const { state } = useLocation();
  return lastVisit && state?.controlSource === lastVisit.source &&
    lastVisit.accountId === account.id && lastVisit.slug === account.slug
    ? { controlSource: lastVisit.source } : undefined;
}

export function useControlVisit() {
  const { state, key } = useLocation();
  // A Queue trip belongs only to the exact history entry that opened it.
  return lastVisit && (key === lastVisit.source || (!lastVisit.jobId && state?.controlSource === lastVisit.source))
    ? lastVisit : undefined;
}
