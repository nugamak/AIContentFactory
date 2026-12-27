import { useEffect, useState, type RefObject } from "react";
import { watchReservation } from "./reservation";

// No live reads while the guide is off screen. Every resume needs a fresh grant.
export function useGuideMotion(
  ref: RefObject<HTMLElement | null>,
  enabled: boolean,
  read?: Parameters<typeof watchReservation>[0],
) {
  const [ready, setReady] = useState(false);
  useEffect(() => {
    const element = ref.current;
    setReady(false);
    if (!enabled || !element || typeof IntersectionObserver === "undefined") return;
    let inView = false;
    let stop: (() => void) | undefined;
    const reduced = matchMedia("(prefers-reduced-motion: reduce)");
    const refresh = () => {
      if (document.hidden || !inView || reduced.matches) {
        stop?.();
        stop = undefined;
        setReady(false);
      } else if (!read) {
        setReady(true);
      } else {
        stop ??= watchReservation(read, setReady);
      }
    };
    const observer = new IntersectionObserver(([entry]) => {
      inView = !!entry?.isIntersecting;
      refresh();
    });
    observer.observe(element);
    reduced.addEventListener("change", refresh);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      stop?.();
      observer.disconnect();
      reduced.removeEventListener("change", refresh);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [ref, enabled, read]);
  return enabled && ready;
}
