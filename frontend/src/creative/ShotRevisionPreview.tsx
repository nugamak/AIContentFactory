import type { Compiled, Message, Pair } from "./types";

// Saved JSON can return with a different object key order. Array order still carries meaning.
function comparable(value: unknown): string | undefined {
  return JSON.stringify(value, (_key, item) =>
    item && typeof item === "object" && !Array.isArray(item)
      ? Object.fromEntries(Object.keys(item).sort().map(key => [key, item[key]]))
      : item);
}

const reasons: Record<string, Pair> = {
  stage_plan:{ru:"расстановка",en:"stage placement"},
  prompt: {ru:"промпт", en:"prompt"}, recipe_text: {ru:"рецепт", en:"recipe"},
  dialogue: {ru:"реплика", en:"dialogue"}, operation: {ru:"операция", en:"operation"},
  start_s: {ru:"тайминг", en:"timing"}, end_s: {ru:"тайминг", en:"timing"},
  references: {ru:"референсы", en:"references"}, provider_bindings: {ru:"референсы", en:"references"},
  camera_status: {ru:"камера", en:"camera"}, camera_plan: {ru:"камера", en:"camera"},
  director: {ru:"постановка", en:"direction"}, warnings: {ru:"предупреждения", en:"warnings"},
};

const settings = {
  profile: ["профиль", "profile"], ratio: ["формат", "aspect ratio"], resolution: ["разрешение", "resolution"],
  language: ["язык", "language"], music: ["музыка", "music"], captions: ["субтитры", "captions"],
} as const;

function shotInputs(compiled: Compiled, index: number): Record<string, unknown> {
  return {...compiled.document.shots[index], dialogue: compiled.document.plan.shots[index]?.dialogue ?? ""};
}

export function ShotRevisionPreview({saved, preview, version, planId, t}: {
  saved: Compiled; preview: Compiled; version: number; planId:string; t: Message;
}) {
  if (saved.sha256 === preview.sha256) return null;
  const before = saved.document, after = preview.document;
  const changes = [];
  const prior = new Map(before.plan.shots.map((s,i)=>[s.scene_id??`legacy:${planId}:${version}:${i+1}`,i]));
  for (const [i,shot] of after.plan.shots.entries()) {
    const id=shot.scene_id??`legacy:${planId}:${version}:${i+1}`;
    const previous=prior.get(id);
    prior.delete(id);
    let detail: string;
    if (previous===undefined) detail = t("добавлен", "added");
    else {
      const old = shotInputs(saved, previous), current = shotInputs(preview, i);
      const fields = [...new Set([...Object.keys(old), ...Object.keys(current)])]
        .filter(key => comparable(old[key]) !== comparable(current[key]));
      if (!fields.length) continue;
      const labels = fields.map(key => key==="number"?t("перемещён","moved"):reasons[key] ? t(reasons[key].ru, reasons[key].en) : key);
      detail = [...new Set(labels)].join(", ");
    }
    changes.push(<li key={id}>{t("Кадр", "Shot")} {i+1} — {detail}</li>);
  }
  for(const [id,i] of prior)changes.push(<li key={id}>{t("Кадр","Shot")} {i+1} — {t("удалён","removed")}</li>);
  const global = (Object.keys(settings) as (keyof typeof settings)[])
    .filter(key => before.plan[key] !== after.plan[key]);
  return <section aria-label={t("Сравнение версий", "Revision comparison")}>
    <h3>{t("Изменения относительно версии", "Changes since version")} {version}</h3>
    {global.length > 0 && <p>{t("Параметры всего выпуска", "Whole-program settings")} — {global.map(key =>
      t(settings[key][0], settings[key][1]) + " " + before.plan[key] + " → " + after.plan[key]).join(", ")}</p>}
    {changes.length ? <><p>{t("Изменённые кадры", "Changed shots")}</p>
      <ul>{changes}</ul></> : <p>{t("Данные скомпилированных кадров совпадают.", "Compiled shot inputs match.")}</p>}
  </section>;
}
