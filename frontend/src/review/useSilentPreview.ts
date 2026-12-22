import { useEffect, useRef, useState, type RefObject } from "react";

type Position = { time: number; muted: boolean; volume: number; rate: number };
type View = { master: string; silent: boolean; failed: boolean; position: Position };

// A switch is a paused, explicit inspection at the same FINAL time. Only the
// original player can count as watched. Never carry a view into another edit.
export function useSilentPreview(master: string | null, player: RefObject<HTMLVideoElement | null>) {
  const [view, setView] = useState<View | null>(null);
  const pending = useRef<View | null>(null);
  const current = view?.master === master ? view : null;
  const silent = !!current?.silent;
  const source = silent ? master + "/silent-preview" : master;

  useEffect(() => {
    if (pending.current?.master !== master) pending.current = null;
    setView(v => v?.master === master ? v : null);
  }, [master]);

  function change(failed = false) {
    const video = player.current;
    if (!master || !video) return;
    video.pause();
    const position = silent && current ? {
      ...current.position,
      time: video.readyState ? video.currentTime : current.position.time,
    } : current && pending.current === current ? current.position : {
      time: video.currentTime, muted: video.muted, volume: video.volume, rate: video.playbackRate,
    };
    const next = { master, silent: !silent, failed, position };
    pending.current = next;
    setView(next);
  }

  function loaded(video: HTMLVideoElement) {
    if (!current || video !== player.current || pending.current !== current) return;
    pending.current = null;
    const { time, muted, volume, rate } = current.position;
    video.muted = silent || muted;
    video.volume = volume;
    video.playbackRate = silent ? 1 : rate;
    if (time > 0) video.currentTime = Math.min(time, video.duration);
  }

  return { silent, source, change, loaded, failed: current?.failed };
}
