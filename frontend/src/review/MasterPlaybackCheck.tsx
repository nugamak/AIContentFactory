import { useEffect, useRef, useState, type RefObject } from "react";

type Props = { player: RefObject<HTMLVideoElement | null>; ru: boolean };

function drops(video: HTMLVideoElement) {
  try {
    const n = video.getVideoPlaybackQuality?.().droppedVideoFrames;
    return Number.isSafeInteger(n) && n >= 0 ? n : null;
  } catch { return null; }
}

// Mount once per selected artifact. Count presentation losses since play or
// the last completed seek. Never change the render, its URL or Review state.
export function MasterPlaybackCheck({ player, ru }: Props) {
  const [lost, setLost] = useState(0);
  const [slow, setSlow] = useState(false);
  const [failed, setFailed] = useState(false);
  const previous = useRef<number | null>(null);

  function restore(video: HTMLVideoElement) {
    if (previous.current !== null && video.playbackRate === 0.5) video.playbackRate = previous.current;
    previous.current = null;
  }

  useEffect(() => {
    const video = player.current;
    if (!video) return;
    let baseline: number | null = null;
    const start = () => {
      baseline = video.seeking || video.paused ? null : drops(video);
      setLost(0);
      setFailed(false);
    };
    const finish = () => {
      const count = drops(video);
      if (baseline !== null && count !== null && count > baseline) setLost(count - baseline);
      baseline = null;
      restore(video);
      setSlow(false);
    };
    const rate = () => {
      if (video.playbackRate !== 0.5) {
        previous.current = null;
        setSlow(false);
      }
    };
    video.addEventListener("play", start);
    video.addEventListener("seeked", start);
    video.addEventListener("ended", finish);
    video.addEventListener("ratechange", rate);
    return () => {
      video.removeEventListener("play", start);
      video.removeEventListener("seeked", start);
      video.removeEventListener("ended", finish);
      video.removeEventListener("ratechange", rate);
      restore(video);
    };
  }, [player]);

  async function replay() {
    const video = player.current;
    if (!video || !video.ended || previous.current !== null) return;
    previous.current = video.playbackRate;
    try {
      video.playbackRate = 0.5;
      setSlow(true);
      await video.play(); // Native replay of this ended resource starts at zero.
    } catch {
      restore(video);
      setSlow(false);
      setFailed(true);
    }
  }

  if (slow) return <button type="button" className="btn" onClick={() => {
    if (player.current) restore(player.current);
    setSlow(false);
  }}>{ru ? "Вернуть прежнюю скорость" : "Restore previous speed"}</button>;
  if (failed) return <p role="status">{ru ? "Повторите просмотр через плеер." : "Replay using the player controls."}</p>;
  if (!lost) return null;
  return <div>
    <p className="review-muted" role="status">{ru
      ? `Пропущено кадров при показе в браузере — ${lost}. Проверьте этот мастер ещё раз.`
      : `The browser dropped ${lost} ${lost === 1 ? "frame" : "frames"} during playback. Check this master again.`}</p>
    <button className="btn" type="button" onClick={replay}>
      {ru ? "Повторить с начала на 0,5×" : "Replay from start at 0.5×"}
    </button>
  </div>;
}
