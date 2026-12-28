import { useState } from "react";
import type { Language, Library, Message, Person, Plan, Revision } from "./types";
import { needsConsent, referenceKey, referenceRoles } from "./referenceBindings";
import "./project-materials.css";

interface Props {
  plan: Plan;
  saved?: Plan;
  version: number;
  cast: Revision<Person>[];
  library: Library;
  lang: Language;
  t: Message;
  position: number;
  select: (position: number) => void;
}

// This is an impact hint for a draft. Only the server can determine reuse of a rendered shot.
function changedShots(plan: Plan, saved?: Plan) {
  if (!saved || saved === plan) return { review: [], removed: [] };
  const { shots, ...context } = plan;
  const { shots: before, ...base } = saved;
  const global = JSON.stringify(context) !== JSON.stringify(base);
  const review = shots.flatMap((shot, i) =>
    global || JSON.stringify(shot) !== JSON.stringify(before[i]) ? [i + 1] : []);
  // Deletions have no row in the draft. Report their former position in the saved plan.
  const present = new Set(shots.map((shot, i) => shot.scene_id ?? i));
  const removed = before.flatMap((shot, i) => present.has(shot.scene_id ?? i) ? [] : [i + 1]);
  return { review, removed };
}

export function ProjectMaterials(props: Props) {
  const { t, version } = props;
  const [open, setOpen] = useState(false);
  return <details className="kd-materials" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>{t("Материалы проекта", "Project materials")} · {version ? "v" + version : t("Черновик", "Draft")}</summary>
    {open && <MaterialDetails {...props}/>}
  </details>;
}

function MaterialDetails({ plan, saved, version, cast, library, lang, t, position, select }: Props) {
  const subjects = [plan.character, plan.second_character].filter(p => p?.id);
  const { review, removed } = changedShots(plan, saved);
  const labels = new Map(library.cards.filter(c => c.kind === "style").map(c => [c.id, c.name[lang]]));
  const unknown = t("Не указано", "Unspecified");
  const roles = referenceRoles(t);
  const media: Record<string, string> = {
    image: t("Изображение", "Image"), video: t("Видео", "Video"), audio: t("Аудио", "Audio"),
  };
  return <>
    <p>{plan.name || t("Новая раскадровка", "New storyboard")} · {plan.ratio} · {plan.language.toUpperCase()}</p>
    {plan.goal && <p>{plan.goal}</p>}
    {subjects.length === 0 && <p>{t("Выберите карточку персонажа или товара выше.", "Choose a character or product card above.")}</p>}
    <div className="kd-subjects">{subjects.map(pointer => {
      if (!pointer) return null;
      const row = cast.find(r => r.id === pointer.id && r.version === pointer.version);
      if (!row) return <p key={pointer.id}>{t("Нет данных о версии", "Revision data unavailable")} v{pointer.version}</p>;
      return <section key={row.id}>
        <strong>{row.payload.name} · v{row.version}</strong>
        <p>{t("Голос", "Voice")} · {row.payload.avatar_voice || unknown}</p>
        {needsConsent(row.payload) && <p className="kd-check">{t("Проверьте согласие человека.", "Check the person's consent.")}</p>}
        {row.payload.references.map(r => {
          const key = referenceKey(row.id, r);
          const used = plan.shots.flatMap((s, i) => s.bindings == null || s.bindings.includes(key) ? [i+1] : []);
          return <div key={key} className="kd-source">
            <strong>{roles[r.role] || r.role} · {media[r.media] || r.media} · {r.digest.slice(0, 10)}</strong>
            <div>{t("Кадры", "Shots")} {used.join(", ") || "—"}</div>
            <div>{t("Заявленные права", "Declared rights")} · {r.rights || unknown}</div>
            {r.exclusions && <div className="kd-check">{r.exclusions}</div>}
          </div>;
        })}
      </section>;
    })}</div>
    <p>{t("Локация и стиль по кадрам", "Location and style by shot")}</p>
    <div className="kd-shot-list">{plan.shots.map((s, i) =>
      <button type="button" key={s.scene_id ?? i} aria-pressed={i===position} onClick={() => select(i)}>
        <b>{String(i + 1).padStart(2, "0")}</b>
        <span>{s.scene || unknown} · {labels.get(s.style) || s.style || unknown}
          {s.style_direction && " · " + s.style_direction}</span>
      </button>
    )}</div>
    {(review.length > 0 || removed.length > 0) && <p className="kd-check" role="status">
      {review.length > 0 && <span>{t("После правок проверьте кадры", "After edits, check shots")} {review.join(", ")} · {t("относительно", "relative to")} v{version}</span>}
      {removed.length > 0 && <span>{t("Убраны кадры из версии", "Removed shots from")} v{version} · {removed.join(", ")}</span>}
    </p>}
    <small>{t("Привязки в плане не дают разрешения на использование. Необходимость пересчёта определяет проверка результата.",
      "Bindings do not grant rights. Result validation determines which shots require a new render.")}</small>
  </>;
}
