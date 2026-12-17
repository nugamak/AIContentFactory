import { useState } from "react";
import { Button } from "../components/primitives";
import { useLocalCopy } from "./socialTools";

interface Pair {
  root: string;
  packet: string;
  scene: string;
  grant: string;
  take: string;
  prop: string;
  hasLine: boolean;
  disabled: boolean;
  onUse: () => void;
}

export function DailyPropComparison(pair: Pair) {
  const t = useLocalCopy();
  const [open, setOpen] = useState(false);
  return <details onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>{t("Сравнить дубль с исходным PNG", "Compare take with source PNG")}</summary>
    {open && <PairView {...pair}/>}
  </details>;
}

function PairView({ root, packet, scene, grant, take, prop, hasLine, disabled, onUse }: Pair) {
  const t = useLocalCopy();
  const [imageReady, setImageReady] = useState(false);
  const [videoReady, setVideoReady] = useState(false);
  const [failed, setFailed] = useState(false);
  const [releaseLine, setReleaseLine] = useState(false);
  const url = (media: "prop" | "take") => root + "/assembly/returned-takes/compare/" + media + "?" +
    new URLSearchParams({packet_sha256: packet, scene_id: scene, grant_sha256: grant, take_sha256: take, prop_sha256: prop});
  if (failed) return <p role="alert">{t("Не удалось открыть пару. Обновите список дублей и проверьте права.",
    "Could not load the pair. Refresh the take list and check permissions.")}</p>;
  const size = {width:"100%", aspectRatio:"9 / 16", objectFit:"contain", borderRadius:"0.5rem"} as const;
  return <div className="stack-sm">
    <p>{t("Сверьте контур, цвет и мелкие детали. На видео показан дубль до монтажа.",
      "Check the outline, colour and small details. The video shows the unedited take.")}</p>
    <div style={{display:"grid", maxWidth:"31rem", gridTemplateColumns:"repeat(2, minmax(0, 1fr))", gap:"0.6rem"}}>
      <strong>{t("Оригинал", "Source PNG")}</strong>
      <strong>{t("Дубль", "Take")}</strong>
      <img style={size} alt={t("Предмет из плана", "Object from plan")} src={url("prop")}
        onLoad={() => setImageReady(true)} onError={() => setFailed(true)}/>
      <video style={size} aria-label={t("Дубль до монтажа", "Unedited take")} controls muted playsInline
        src={url("take")} preload="auto" onLoadedData={() => setVideoReady(true)} onError={() => setFailed(true)}/>
    </div>
    <p className="muted">{t("PNG заменит видео только в этой сцене. Дубль и готовые версии сохранятся.",
      "The PNG will replace the video in this shot only. The take and completed versions will remain available.")}</p>
    {hasLine && <label><input type="checkbox" checked={releaseLine} disabled={disabled}
      onChange={event => setReleaseLine(event.target.checked)}/>
      {t(" Снять привязку реплики и субтитра этого дубля. Для PNG я выберу их заново.",
        " Detach this take’s dialogue and caption. I will select them again for the PNG.")}</label>}
    <div><Button variant="ghost" disabled={disabled || !imageReady || !videoReady || (hasLine && !releaseLine)}
      onClick={onUse}>{t("Выбрать исходный PNG", "Use source PNG")}</Button></div>
  </div>;
}
