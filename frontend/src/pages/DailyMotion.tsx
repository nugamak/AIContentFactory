import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, errorMessage } from "../api/client";
import { Button } from "../components/primitives";
import { useLocalCopy } from "./socialTools";
import { socialPath } from "./socialTypes";

export interface MotionOffer {
  available: boolean;
  recipe: "paper-current/2";
  prop_sha256: string;
  voice: string;
  job_id?: string;
  moves: {shot:number; direction:number; close:boolean; from:[number,number,number]; to:[number,number,number]}[];
}

export function DailyMotion({root, slug, packet, offer, disabled}: {
  root:string; slug:string; packet:string; offer:MotionOffer; disabled:boolean;
}) {
  const t = useLocalCopy();
  const cache = useQueryClient();
  const [rights, setRights] = useState(false);
  const [basis, setBasis] = useState("");
  const start = useMutation({
    retry: false,
    mutationFn: () => api<{job_id:string}>(root+"/motion-episode", "POST", {
      packet_sha256:packet, prop_sha256:offer.prop_sha256, recipe:offer.recipe,
      confirmed:true, rights_confirmed:rights, evidence:basis.trim()
    }),
    onSuccess: () => void cache.invalidateQueries({queryKey:["daily-episodes",socialPath(slug)+"/daily"]})
  });
  const job = offer.job_id || start.data?.job_id;
  return <fieldset className="stack-sm">
    <legend>{t("Бумажный кораблик · движение по плану","Paper boat · motion from plan")}</legend>
    <p>{t("Для одного красного кораблика с белой складкой по центру PNG на сине-зелёной воде.",
      "For a single red boat with a white fold centred on blue-green water in the PNG.")} · {offer.prop_sha256.slice(0,12)}</p>
    <ol>{offer.moves.map(m=><li key={m.shot}>
      {m.close && t("Крупный план · ","Close-up · ")}
      {m.direction > 0 ? t("Вправо","Right") : m.direction < 0 ? t("Влево","Left")
       : m.to[1] < m.from[1] ? t("Вдаль","Away") : t("К камере","Towards camera")}
    </li>)}</ol>
    <p>Wan · 288 × 512 · 3 × 5 {t("с","s")} · {offer.voice}</p>
    {job ? <p role="status">{t("Ход работы и ссылка на Review в разделе «Автоматические выпуски».",
        "See Automatic episodes for progress and the Review link.")} <code>{job}</code></p>
      : !offer.available ? <p>{t("Запустите Factory.exe с локальной GPU, Wan и закреплённым голосом Piper.",
        "Start Factory.exe with local GPU, Wan and the pinned Piper voice.")}</p> :
      <>
        <p>{t("Разовый выпуск по сохранённой версии с её репликами и субтитрами. Настройки ручного монтажа ниже не применяются. Публикация отключена.",
          "One run using the saved plan, its lines and subtitles. Manual edit settings below are ignored. Publishing is off.")}</p>
        <label>{t("Происхождение рисунка и текста","Origin of artwork and text")}
          <input className="input" value={basis} maxLength={300} disabled={start.isPending}
            onChange={e=>{ setBasis(e.target.value); setRights(false); }}/></label>
        <label><input type="checkbox" checked={rights} disabled={start.isPending || !basis.trim()}
          onChange={e=>setRights(e.target.checked)}/> {t("Рисунок и текст мои. Разрешаю локальную генерацию, озвучку и монтаж всех трёх сцен до Review.",
             "I own the artwork and text and permit local generation, speech and editing of all three scenes through Review.")}</label>
        <Button type="button" disabled={disabled || start.isPending || !rights || !basis.trim()}
          onClick={()=>start.mutate()}>{t("Создать выпуск с движением","Generate moving episode")}</Button>
        {start.error && <p role="alert">{errorMessage(start.error)}</p>}
      </>}
  </fieldset>;
}
