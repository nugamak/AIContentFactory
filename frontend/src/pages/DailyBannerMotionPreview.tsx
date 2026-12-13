import { useEffect, useState } from "react";
import { useLocalCopy } from "./socialTools";
import type { BannerDraft } from "./DailyPartnerBanner";
import { bannerPreviewAt, DAILY_BANNER_FPS, DAILY_BANNER_FRAMES } from "./dailyBannerPreview";

export function DailyBannerMotionPreview({src, banner, dimensions = [9, 16]}: {
  src: string; banner: BannerDraft; dimensions?: [number, number];
}) {
  const t = useLocalCopy();
  const [frame, setFrame] = useState<number | null>(null);
  const [playFrom, setPlayFrom] = useState<number | null>(null);
  const [imageError, setImageError] = useState(false);
  const midpoint = Math.floor((banner.start_s + banner.end_s) * DAILY_BANNER_FPS / 2);
  const current = frame ?? (midpoint >= 0 && midpoint < DAILY_BANNER_FRAMES ? midpoint : 0);
  const placement = bannerPreviewAt(banner, current);

  useEffect(() => {
    if (playFrom === null) return;
    const start = playFrom;
    const began = performance.now();
    let request = 0;
    function tick(now: number) {
      const next = Math.min(DAILY_BANNER_FRAMES - 1, start + Math.floor((now - began) * DAILY_BANNER_FPS / 1000));
      setFrame(next);
      if (next < DAILY_BANNER_FRAMES - 1) request = requestAnimationFrame(tick);
      else setPlayFrom(null);
    }
    request = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(request);
  }, [playFrom]);

  if (imageError) {
    return <p role="status">{t("Предпросмотр баннера недоступен.", "Banner preview is unavailable.")}</p>;
  }

  return <figure className="daily-banner-motion stack-sm">
    <figcaption>{t("Предпросмотр слоя баннера", "Banner layer preview")}</figcaption>
    <div className="daily-banner-motion-frame" data-preview-frame={current}
      style={{aspectRatio: dimensions.join(" / ")}}>
      <div className="daily-banner-motion-overlay" style={{
        top: `${placement.y * 100}%`,
        width: `${Number.isFinite(banner.width_percent) ? banner.width_percent : 60}%`,
        opacity: placement.alpha,
      }}>
        <img src={src} onError={() => setImageError(true)}
          alt={t("Выбранный баннер", "Selected banner")} />
      </div>
    </div>
    <div className="daily-banner-motion-controls">
      <button type="button" onClick={() => {
        if (playFrom !== null) setPlayFrom(null);
        else {
          const start = frame === null || current === DAILY_BANNER_FRAMES - 1 ? 0 : current;
          setFrame(start);
          setPlayFrom(start);
        }
      }}>{playFrom !== null ? t("Пауза", "Pause") : t("Воспроизвести", "Play")}</button>
      <output>{(current / DAILY_BANNER_FPS).toFixed(2)} / 15 {t("с", "s")}</output>
    </div>
    <label>{t("Кадр предпросмотра баннера", "Banner preview frame")}
      <input type="range" min={0} max={DAILY_BANNER_FRAMES - 1} step={1} value={current}
        aria-valuetext={t(`Кадр ${current}`, `Frame ${current}`)}
        onChange={event => {
          setPlayFrom(null);
          setFrame(event.currentTarget.valueAsNumber);
        }}/>
    </label>
  </figure>;
}
