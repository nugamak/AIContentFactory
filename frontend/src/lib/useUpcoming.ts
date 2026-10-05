import { useCallback, useEffect, useState } from "react";

const KEY = "aicf.upcoming";
const EVENT = "aicf.upcoming.changed";

function stored(): boolean {
  try {
    return window.localStorage.getItem(KEY) === "1";
  } catch {
    return false;
  }
}

/**
 * Owner/development switch that reveals the sections whose phase has not
 * landed (spec §7). Hidden by default; per browser, never factory state, so
 * it changes navigation only — the routes exist either way.
 */
export function useShowUpcoming(): [boolean, (on: boolean) => void] {
  const [on, setOn] = useState(stored);

  useEffect(() => {
    const sync = () => setOn(stored());
    window.addEventListener(EVENT, sync);
    window.addEventListener("storage", sync);
    return () => {
      window.removeEventListener(EVENT, sync);
      window.removeEventListener("storage", sync);
    };
  }, []);

  const set = useCallback((value: boolean) => {
    try {
      window.localStorage.setItem(KEY, value ? "1" : "0");
    } catch {
      /* storage blocked: the switch still holds for this view */
    }
    setOn(value);
    window.dispatchEvent(new Event(EVENT));          // the sidebar reacts without a reload
  }, []);

  return [on, set];
}
