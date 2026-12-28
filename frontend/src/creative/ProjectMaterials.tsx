import type { Language, Library, Message, Person, Plan, Revision } from "./types";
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
  if (!saved) return [];
  const { shots, ...context } = plan;
  const { shots: before, ...base } = saved;
  const global = JSON.stringify(context) !== JSON.stringify(base);
  return shots.flatMap((shot, i) =>
    global || JSON.stringify(shot) !== JSON.stringify(before[i]) ? [i + 1] : []);
}

export function ProjectMaterials({ plan, saved, version, cast, library, lang, t, position, select }: Props) {
  const subjects = [plan.character, plan.second_character].filter(p => p?.id);
  const review = changedShots(plan, saved);
  const labels = new Map(library.cards.filter(c => c.kind === "style").map(c => [c.id, c.name[lang]]));
  const unknown = t("Не указано", "Unspecified");
  const roles: Record<string, string> = {
    prop: t("Предмет", "Prop"), style: t("Стиль", "Style"), appearance: t("Внешность", "Appearance"),
    voice: t("Голос", "Voice"), first_frame: t("Первый кадр", "First frame"), last_frame: t("Последний кадр", "Last frame"),
  };
  return <details className="kd-materials">
    <summary>{t("Материалы проекта", "Project materials")} · {version ? "v" + version : t("Черновик", "Draft")}</summary>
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
        {row.payload.person === "real" && <p>{t("Проверьте согласие человека.", "Check the person's consent.")}</p>}
        {row.payload.references.map(r => {
          const key = row.id + ":" + r.role + ":" + r.digest;
          const used = plan.shots.flatMap((s, i) => s.bindings == null || s.bindings.includes(key) ? [i+1] : []);
          return <div key={key} className="kd-source">
            <strong>{roles[r.role] || r.role} · {r.media} · {r.digest.slice(0, 10)}</strong>
            <div>{t("Кадры", "Shots")} {used.join(", ") || "—"}</div>
            <div>{t("Права", "Rights")} · {r.rights || unknown}</div>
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
    {review.length > 0 && <p className="kd-check" role="status">
      {t("После правок проверьте кадры", "After edits, check shots")} {review.join(", ")} · {t("относительно", "relative to")} v{version}
    </p>}
    <small>{t("Привязки в плане не дают разрешения на использование. Необходимость пересчёта определяет проверка результата.",
      "Bindings do not grant rights. Result validation determines which shots require a new render.")}</small>
  </details>;
}
