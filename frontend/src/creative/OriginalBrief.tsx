import { useState, type ReactNode } from "react";
import { exportFile, shot, type Compiled, type Message, type Plan, type Ref, type Summary } from "./types";
import { recipeCard, recipes, type RecipeCard } from "./recipes";

export function originalBriefs(t: Message) {
  return [
    { id: "original.own", name: t("Свой продукт · дизайн и услуги", "Own product · design and services"), category: "OWN_PRODUCT" },
    { id: "original.sponsor", name: t("Спонсорское размещение", "Sponsorship"), category: "SPONSORSHIP" },
    { id: "original.affiliate", name: t("VK/Ozon · партнёрский ролик", "VK/Ozon Affiliate Short"), category: "AFFILIATE" },
    { id: "original.creator", name: t("Авторский выпуск", "Daily Original Creator"), category: "PLATFORM_REVENUE" },
  ] as const;
}

function owned(ref: Partial<Ref> | undefined) {
  return !!ref && ref.media === "image" && ref.rights === "OWN" && !!ref.evidence?.trim() &&
    !ref.depicts_real_person && !ref.exclusions;
}

// Match the saved structure, never the last template selected in this tab.
export function RecipeNotes({ compiled, slug, id, version, t }: {
  compiled: Compiled; slug: string; id: string; version: number; t: Message;
}) {
  const { plan, shots } = compiled.document;
  const recipe = recipes((ru, en) => plan.language === "ru" ? ru : en).find(r =>
    plan.shots.length === r.beats.length && r.beats.every(([scene, action, , camera], i) => {
      const row = plan.shots[i]!;
      return row.scene === scene && row.action === action && row.duration === 5 && row.camera === "camera." + camera;
    }));
  const refs = shots.map(s => (s.references ?? []) as Partial<Ref>[]);
  const digest = refs[0]?.find(p => p.role === "prop")?.digest;
  if (!recipe || plan.second_character || plan.ratio !== "9:16" || plan.workflow ||
      shots.length !== 3 || !digest || refs.some(row =>
        row.filter(p => p.role === "prop" && p.digest === digest).length !== 1 ||
        row.some(p => !owned(p)) || row.length > 2 ||
        (row.length === 2 && !row.some(p => p.role === "style" && p.digest && p.digest !== digest)))) return null;
  const handoff = {
    schema: "kadrdeck.original-recipe.v1", account_slug: slug,
    plan_id: id, plan_version: version, plan_sha256: compiled.sha256, prop_sha256: digest,
    category: recipe.category, angle: recipe.angle, placement_instructions: recipe.placement,
    metadata_draft: {title: plan.name, subject: plan.goal, language: plan.language, aspect_ratio: plan.ratio,
      closing_line: plan.shots[2]!.dialogue},
    shots: shots.map((s, i) => {
      const { scene_id, scene, action, camera, dialogue } = plan.shots[i]!;
      const layout = refs[i]!.find(p => p.role === "style");
      return { scene_id, layout_sha256: layout?.digest ?? null, start_s: s.start_s, end_s: s.end_s,
        scene, action, camera, dialogue };
    }),
    manual_checks: recipe.checks, review_master: null, publication_authorized: false,
  };
  return <details>
    <summary>{t("План выпуска", "Episode brief")} · {recipe.name}</summary>
    <p>{recipe.placement} {recipe.checks}</p>
    <p>{t("Файл содержит текущую раскадровку и черновые метаданные. Сверьте готовый MP4 и права в Review.",
      "The file contains the current storyboard and draft metadata. Check the finished MP4 and rights in Review.")}</p>
    <button type="button" onClick={() => exportFile("recipe-" + compiled.sha256.slice(0, 12) + ".json", handoff)}>
      {t("Скачать план выпуска", "Download episode brief")}</button>
  </details>;
}

export interface LoadedReference {
  key: string;
  label: string;
  version: number;
  fictional: boolean;
  ref: Ref;
}

interface Props {
  initialAngle?: string;
  t: Message;
  brief: ReturnType<typeof originalBriefs>[number];
  plan: Plan;
  goalInput: ReactNode;
  documents: Summary[];
  references: LoadedReference[];
  select: (who: Summary) => void;
  create: () => void;
  apply: (plan: Plan) => void;
}

export function CardDetails({ card, t }: { card: RecipeCard; t: Message }) {
  const shape = card.resources;
  return <details>
    <summary>{t("Как собрать выпуск", "Production guide")} · v{card.version}</summary>
    <p>{t("Редакционная подборка", "Editorial selection")} · {shape.localEngine} · {shape.durationSeconds
      ? t("9:16, 15 с", "9:16, 15 s") : t("По исходнику и выбранному диапазону", "Source and selected range")}</p>
    <p>{card.inputs} {card.capability} {card.voiceAndCaptions}</p>
    <p>{card.process}</p>
    <small>{t("Для локального пути платные вызовы не нужны. Отдельно оцените затраты на материалы и права.",
      "This local path needs no paid calls. Estimate materials and rights separately.")}</small>
  </details>;
}

export function OriginalBrief({ t, initialAngle, brief, plan, goalInput, documents, references, select, create, apply }: Props) {
  const [binding, setBinding] = useState("");
  const [second, setSecond] = useState(false);
  const primary = plan.character;
  const [views, setViews] = useState<string[]>([]);
  const eligible = references.filter(({ key, version, fictional, ref }) =>
    fictional && key.startsWith(primary.id + ":") && version === primary.version && owned(ref));
  const props = eligible.filter(r => r.ref.role === "prop");
  const prop = props.find(r => r.key === binding);
  const layouts = eligible.filter(r => r.ref.role === "style" && r.ref.digest !== prop?.ref.digest);
  const view = (i: number) => layouts.find(r => r.key === views[i])?.key;
  const localized: Message = (ru, en) => plan.language === "ru" ? ru : en;
  const angles = recipes(t).filter(r => r.category === brief.category);
  const [angle, setAngle] = useState(angles.find(r => r.angle === initialAngle)?.angle ?? angles[0]!.angle);
  const subtitle = angles.find(item => item.angle === angle)!;
  const copy = recipes(localized).find(item => item.angle === angle)!;
  const topic = plan.goal.trim();

  function draft() {
    if (!prop || !topic || plan.second_character) return;
    const bindings = (index: number) => {
      const layout = view(index);
      return layout ? [prop.key, layout] : [prop.key];
    };
    apply({ ...plan, name: plan.name.trim() || copy.name, goal: topic, workflow: null, ratio: "9:16",
      profile: "structured_previs", shots: copy.beats.map(([scene, action, dialogue, camera], index) => ({
        ...shot(scene, action), recipe: "recipe.camera_move", camera: "camera." + camera,
        bindings: bindings(index), dialogue: second && index === 0 ? copy.alternate : dialogue,
      })) });
  }

  return <div className="creative-original">
    {angles.length > 1 && <label>{t("Подача", "Story angle")}
      <select value={angle} onChange={event => { setAngle(event.target.value); setSecond(false); setViews([]); }}>
        {angles.map(item => <option key={item.angle} value={item.angle}>{item.name}</option>)}
      </select>
    </label>}
    <p>{subtitle.placement} {subtitle.checks}</p>
    <CardDetails card={recipeCard(subtitle, t)} t={t}/>
    <ol>{copy.beats.map(([scene, , dialogue], i) =>
      <li key={scene}><strong>{scene}</strong> · {i === 0 && second ? copy.alternate : dialogue}</li>)}</ol>
    <small>{t("Это план для трёх дублей. Из одного неподвижного PNG автоматически не появятся разные ракурсы. Подготовьте нужные виды и проверьте монтаж.",
      "Plan three takes. A single still PNG cannot create new viewpoints automatically. Supply the intended views and check the cut.")}</small>
    <div className="creative-grid">
      {goalInput}
      <label>{t("Карточка с предметом", "Subject card")}
        <select value={primary.id} onChange={event => {
          const card = documents.find(d => d.kind === "character" && d.id === event.target.value);
          if (card) { setBinding(""); setViews([]); select(card); }
        }}>
          <option value="" disabled>{t("Выберите карточку", "Select a card")}</option>
          {documents.filter(d => d.kind === "character").map(d =>
            <option key={d.id} value={d.id}>{d.name} · v{d.id === primary.id ? primary.version : d.version}</option>)}
        </select>
      </label>
      <label>{t("Один предмет на три сцены", "One prop across all shots")}
        <select value={prop?.key ?? ""} onChange={event => { setBinding(event.target.value); setViews([]); }}>
          <option value="">{t("Выберите изображение", "Select an image")}</option>
          {props.map(r => <option key={r.key} value={r.key}>{t("Предмет", "Prop")} · {r.ref.digest.slice(0, 12)}</option>)}
        </select>
      </label>
    </div>
    {!props.length && <div>
      {t("Нужна вымышленная карточка с собственным PNG в роли «Предмет», основанием прав и без людей. Для озвучки выберите голос в карточке.",
        "Use a fictional card with an owned PNG in the Prop role, rights evidence and no people. Select a voice on the card for dialogue.")}
      <button type="button" onClick={create}>{t("Открыть персонажей", "Open characters")}</button>
    </div>}
    {prop && layouts.length > 0 && <details>
      <summary>{t("Макеты сцен из карточки", "Shot layouts from this card")}</summary>
      <p>{t("Можно добавить собственные изображения с ролью «Стиль». Проверьте соответствие предмету. В Daily выберите нужные файлы по отпечатку.",
        "Add owned Style images. Verify the product in each layout. Select the corresponding files by digest in Daily.")}</p>
      {copy.beats.map(([scene], i) => <label key={scene}>{scene}
        <select value={view(i) ?? ""} onChange={event => {
          const next = views.slice();
          next[i] = event.target.value;
          setViews(next);
        }}>
          <option value="">{t("Только предмет", "Prop only")}</option>
          {layouts.map(r => <option key={r.key} value={r.key}>{r.ref.digest.slice(0,12)} · {r.ref.evidence}</option>)}
        </select>
      </label>)}
    </details>}
    {plan.goal.length >= 100 && <p role="status">{t(
      "В цели 100 знаков. Проверьте конец текста перед созданием сцен.",
      "The goal has reached 100 characters. Check the last words before drafting.")}</p>}
    {prop && <small>{t("Основание прав", "Rights evidence")} · {prop.ref.evidence}</small>}
    <label>{t("Первая реплика", "Opening line")}
      <select value={Number(second)} onChange={event => setSecond(event.target.value === "1")}>
        {[copy.beats[0][2], copy.alternate].map((line, i) => <option key={i} value={i}>{line}</option>)}
      </select>
    </label>
    <small>{t("Опишите в цели внешний вид предмета. Три сцены по 5 с, 9:16. Для точного вида оставьте исходный PNG в Daily. Wan может изменить форму и детали предмета. Сверьте каждый дубль с оригиналом. Черновик бесплатный, без публикации.",
      "Describe the object in the goal. Three 5 s shots, 9:16. Keep the original PNG in Daily for product accuracy. Wan can change the shape and details. Check every take against the original. Drafting is free and never publishes.")}</small>
    {plan.second_character && <p role="alert">{t("Оставьте одну карточку.", "Use one subject card.")}</p>}
    <button type="button" className="creative-primary" onClick={draft} disabled={!prop || !topic || !!plan.second_character}>
      {t("Создать три сцены", "Draft three shots")}
    </button>
  </div>;
}
