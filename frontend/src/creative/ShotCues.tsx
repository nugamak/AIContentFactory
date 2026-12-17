import { useState } from "react";
import type { Card, Language, Message, Plan, Shot } from "./types";
import "./shot-cues.css";

// Each path is an original 48 × 32 framing or light diagram. Only text travels to the draft.
const guides = [
  ["size", "Крупность", "Shot size", [
    ["Общий план", "Wide shot", "M21 13h6v6h-6z M18 29v-7h12v7 M5 24l6-6 4 3 M32 20l5-4 6 8"],
    ["Средний план", "Medium shot", "M19 6h10v10H19z M13 30v-7l6-4h10l6 4v7"],
    ["Крупный план", "Close-up", "M12 2v14q12 25 24 0V2 M17 12h4m6 0h4 M21 21h6"],
  ]],
  ["angle", "Ракурс", "Angle", [
    ["Сверху", "High angle", "M5 5h10v6H5z M16 9l17 14m-1-7 1 7-7-1 M22 27h22"],
    ["На уровне глаз", "Eye level", "M4 13h10v7H4z M14 16h20m-5-5 5 5-5 5 M39 5v22"],
    ["Снизу", "Low angle", "M5 21h10v6H5z M16 23L33 9m-1 7 1-7-7 1 M22 5h22"],
  ]],
  ["move", "Камера", "Camera", [
    ["Без движения", "Locked off", "M15 5h18v11H15z M24 16v12m-9 0 9-11 9 11"],
    ["Наезд", "Push in", "M4 28 20 12m-8 0h8v8 M44 28 28 12m0 8v-8h8"],
    ["Панорама вправо", "Pan right", "M5 23Q24 5 42 17m-3-9 3 9-9 2"],
  ]],
  ["frame", "Композиция", "Composition", [
    ["Левая треть", "Left third", "M16 3v26 M32 3v26 M10 10h12v12H10z"],
    ["По центру", "Centred", "M5 16h38 M24 3v26 M18 10h12v12H18z"],
    ["Правая треть", "Right third", "M16 3v26 M32 3v26 M26 10h12v12H26z"],
  ]],
  ["source", "Источник света", "Light source", [
    ["Свет из окна", "Window light", "M12 4h24v24H12z M24 4v24 M12 14h24"],
    ["Мягкий свет", "Softbox", "M17 3h14l7 7v12l-7 7H17l-7-7V10z M17 10h14v12H17z"],
    ["Точечный свет", "Spotlight", "M20 3h8v7h-8z M18 12 9 28m21-16 9 16 M12 28h24"],
  ]],
  ["side", "Направление света", "Light direction", [
    ["Слева", "From left", "M3 5l19 11-19 6z M31 8a8 8 0 1 0 0 16a8 8 0 1 0 0-16"],
    ["Справа", "From right", "M45 5 26 16l19 6z M17 8a8 8 0 1 0 0 16a8 8 0 1 0 0-16"],
    ["Контровой свет", "Backlight", "M24 3 12 20m12-17 12 17 M24 13a8 8 0 1 0 0 16a8 8 0 1 0 0-16"],
  ]],
] as const;

type Choices = Partial<Record<typeof guides[number][0], number>>;
interface Props {
  plan: Plan; position: number; t: Message; lang: Language; styles: Card[];
  apply: (shots: Shot[]) => void;
}

export function ShotCues({ plan, position, t, lang, styles, apply }: Props) {
  const shot = plan.shots[position]!;
  // An external edit to this draft invalidates the pending selection.
  const [proposal, setProposal] = useState<{ base: Plan; choices: Choices; all: boolean }>();
  const { choices, all } = proposal?.base === plan ? proposal : { choices: {} as Choices, all: false };
  const hints = { camera_direction: [] as string[], lighting_direction: [] as string[] };
  for (const [key,,, items] of guides) {
    const index = choices[key];
    const option = index == null ? null : items[index];
    if (option) hints[key === "source" || key === "side" ? "lighting_direction" : "camera_direction"].push(t(option[0],option[1]));
  }
  const fields = ["camera_direction", "lighting_direction"] as const;
  const next = { ...shot };
  for (const k of fields) {
    const additions = hints[k].filter(value => !shot[k].split(" · ").includes(value));
    if (additions.length) next[k] = [shot[k], ...additions].filter(Boolean).join(" · ");
  }
  const changed = fields.filter(k => next[k] !== shot[k]);
  const tooLong = changed.some(k => next[k].length > 1000);
  const rest = plan.shots.flatMap((s, i) => s.style !== shot.style ? [i] : []);
  const style = (id: string) => styles.find(c => c.id === id)?.name[lang] || id;
  const copyStyle = all && rest.length > 0;
  return <details className="kd-guides">
    <summary>{t("Камера и свет", "Camera and light")} · {t("Кадр", "Shot")} {position + 1}</summary>
    <p>{t("Текстовые подсказки для модели. Сверьте их с режиссёрскими настройками. Точный результат не гарантирован.",
      "Text cues for the model. Check them against the director settings. Exact framing and light are not guaranteed.")}</p>
    <div className="kd-cue-grid">{guides.map(([key, ru, en, options]) =>
      <div key={key} role="group" aria-label={t(ru,en)}>
        <strong>{t(ru,en)}</strong>
        <div>{options.map(([a,b,path], i) =>
          <button type="button" aria-pressed={choices[key]===i} key={b} onClick={()=>{
            const pick = { ...choices };
            if (pick[key] === i) delete pick[key]; else pick[key] = i;
            setProposal({base:plan, choices:pick, all});
          }}>
            <svg viewBox="0 0 48 32" width="48" height="32" fill="none" stroke="currentColor"
              strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={path}/></svg>
            {t(a,b)}
          </button>)}</div>
      </div>)}</div>
    {!!rest.length && <label><span><input type="checkbox" checked={all}
      onChange={e=>setProposal({base:plan, choices, all:e.target.checked})}/>
      {" "}{t("Применить стиль этого кадра ко всем", "Use this shot’s style across the storyboard")} · {style(shot.style)}</span></label>}
    <div aria-live="polite">
      {changed.map(k => <p key={k}><strong>{k==="camera_direction" ? t("Камера","Camera") : t("Свет","Lighting")}</strong>
        {" · "}{shot[k] || "—"} → {next[k]}</p>)}
      {copyStyle && rest.map(i=><p key={i}>{t("Кадр","Shot")} {i+1} · {style(plan.shots[i]!.style)} → {style(shot.style)}</p>)}
      {tooLong && <p>{t("Сократите текст до 1000 символов.", "Shorten the text to 1,000 characters.")}</p>}
    </div>
    <div className="creative-row">
      <button type="button" className="creative-primary" disabled={tooLong || (!changed.length && !copyStyle)}
        onClick={()=>{
          apply(plan.shots.map((s,i)=>i===position ? next : copyStyle ? {...s,style:shot.style} : s));
          setProposal(undefined);
        }}>{t("Внести в черновик", "Apply to draft")}</button>
      <button type="button" onClick={()=>setProposal(undefined)}>{t("Сбросить выбор","Clear selection")}</button>
    </div>
  </details>;
}
