import { useCallback, useState } from "react";

const KEY = "aicf.demo";

/** Per-viewer switch for DEMO data. Off by default; never affects the backend. */
export function useDemoMode(): [boolean, (on: boolean) => void] {
  const [on, setOn] = useState(() => {
    try {
      return window.localStorage.getItem(KEY) === "1";
    } catch {
      return false;
    }
  });
  const set = useCallback((value: boolean) => {
    setOn(value);
    try {
      window.localStorage.setItem(KEY, value ? "1" : "0");
    } catch {
      /* ignore */
    }
  }, []);
  return [on, set];
}
