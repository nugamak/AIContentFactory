import { useSyncExternalStore } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type { ReviewRun } from "./types";
export function useReviewInbox(slug: string | null) {
  return useQuery({
    queryKey: ["review", slug, "inbox"],
    queryFn: ({ signal }) => api<{ runs: ReviewRun[] }>(`/api/accounts/${encodeURIComponent(slug!)}/review/inbox`, "GET", undefined, { signal }),
    enabled: !!slug, refetchInterval: 3000, retry: false,
  });
}

const mediaQuery = "(max-width: 1000px)";
function subscribe(listener: () => void) {
  const query = window.matchMedia(mediaQuery);
  query.addEventListener("change", listener);
  return () => query.removeEventListener("change", listener);
}
export function useReviewMobile() {
  return useSyncExternalStore(subscribe, () => window.matchMedia(mediaQuery).matches, () => false);
}
