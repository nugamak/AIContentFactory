import { useState, type ReactNode } from "react";
import { shot, type Message, type Plan, type Ref, type Summary } from "./types";

export function originalBriefs(t: Message) {
  return [
    {
      id: "original.own", name: t("Спонсор / свой продукт", "Sponsor / own product"),
      openings: [t("Посмотрите на форму предмета.", "Look at the shape of the object."),
        t("Какая деталь бросается в глаза?", "Which detail catches your eye?")],
      lines: [t("А теперь рассмотрим деталь вблизи.", "Now take a closer look at the detail."),
        t("Как вам этот вариант?", "What do you think of this design?")],
      hold: t("Для спонсора проверьте условия и маркировку. Добавьте отдельную плашку в Daily.",
        "Check sponsorship terms and disclosures. Add a separately cleared banner in Daily."),
    },
    {
      id: "original.creator", name: t("Авторский выпуск", "Daily Original Creator"),
      openings: [t("Что видно на общем плане?", "What do you see in the wide shot?"),
        t("Как крупность меняет восприятие?", "How does framing change what you see?")],
      lines: [t("Что вы заметили вблизи?", "What do you notice up close?"),
        t("Сравните с общим планом.", "Compare it with the wide shot.")],
      hold: t("Покажите собственный пример. Проверьте, что сравнение видно в готовом видео.",
        "Use your own example. Check the comparison in the final video."),
    },
    {
      id: "original.affiliate", name: t("VK/Ozon · партнёрский ролик", "VK/Ozon Affiliate Short"),
      openings: [t("На что посмотреть перед выбором?", "What should you look at before choosing?"),
        t("Сравниваете несколько вариантов?", "Comparing a few options?")],
      lines: [t("Рассмотрите форму и отделку.", "Look at the shape and finish."),
        t("Сверьте характеристики в карточке товара.", "Check the specifications on the product page.")],
      hold: t("Проверьте условия оффера, правила об ИИ и точность изображения. Привязка товара выполняется отдельно в VK AdBlogger.",
        "Verify offer and AI terms and check product accuracy. Attach the product separately in VK AdBlogger."),
    },
  ];
}

export interface LoadedReference {
  key: string;
  label: string;
  version: number;
  fictional: boolean;
  ref: Ref;
}

interface Props {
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

export function OriginalBrief({ t, brief, plan, goalInput, documents, references, select, create, apply }: Props) {
  const [binding, setBinding] = useState("");
  const [second, setSecond] = useState(false);
  const primary = plan.character;
  const eligible = references.filter(({ key, version, fictional, ref }) =>
    fictional && key.startsWith(primary.id + ":") && version === primary.version &&
    ref.role === "prop" && ref.rights === "OWN" && ref.media === "image" &&
    ref.evidence.trim() && !ref.depicts_real_person && !ref.exclusions);
  const prop = eligible.find(r => r.key === binding);
  const localized: Message = (ru, en) => plan.language === "ru" ? ru : en;
  const copy = originalBriefs(localized).find(item => item.id === brief.id)!;
  const topic = plan.goal.trim();

  function draft() {
    if (!prop || !topic || plan.second_character) return;
    const moments = [
      [localized("Общий план", "Wide shot"), localized("предмет целиком в центре кадра", "the whole object centered in frame")],
      [localized("Крупный план", "Close-up"), localized("плавное приближение к поверхности предмета", "a gentle push in towards the surface")],
      [localized("Итог", "Closing shot"), localized("плавное возвращение к общему плану", "a slow return to the wide shot")],
    ] as const;
    const lines = [copy.openings[second ? 1 : 0]!, ...copy.lines];
    // Ordinary one-off board. LOCAL_TEMPLATE is reserved for an FFmpeg-only edit.
    apply({ ...plan, name: plan.name.trim() || copy.name, goal: topic, workflow: null, ratio: "9:16",
      profile: "structured_previs", shots: moments.map(([scene, action], index) => ({
        ...shot(scene, action), recipe: "recipe.camera_move", camera: ["camera.static", "camera.dolly_in", "camera.dolly_out"][index]!,
        bindings: [prop.key], dialogue: lines[index]!,
      })) });
  }

  return <div className="creative-original">
    <p>{brief.hold}</p>
    <div className="creative-grid">
      {goalInput}
      <label>{t("Карточка с предметом", "Subject card")}
        <select value={primary.id} onChange={event => {
          const card = documents.find(d => d.kind === "character" && d.id === event.target.value);
          if (card) { setBinding(""); select(card); }
        }}>
          <option value="" disabled>{t("Выберите карточку", "Select a card")}</option>
          {documents.filter(d => d.kind === "character").map(d =>
            <option key={d.id} value={d.id}>{d.name} · v{d.id === primary.id ? primary.version : d.version}</option>)}
        </select>
      </label>
      <label>{t("Один предмет на три сцены", "One prop across all shots")}
        <select value={prop?.key ?? ""} onChange={event => setBinding(event.target.value)}>
          <option value="">{t("Выберите изображение", "Select an image")}</option>
          {eligible.map(r => <option key={r.key} value={r.key}>{t("Предмет", "Prop")} · {r.ref.digest.slice(0, 12)}</option>)}
        </select>
      </label>
    </div>
    {!eligible.length && <div>
      {t("Нужна вымышленная карточка с собственным PNG в роли «Предмет», основанием прав и без людей. Для озвучки выберите голос в карточке.",
        "Use a fictional card with an owned PNG in the Prop role, rights evidence and no people. Select a voice on the card for dialogue.")}
      <button type="button" onClick={create}>{t("Открыть персонажей", "Open characters")}</button>
    </div>}
    {prop && <small>{t("Основание прав", "Rights evidence")} · {prop.ref.evidence}</small>}
    <label>{t("Первая реплика", "Opening line")}
      <select value={Number(second)} onChange={event => setSecond(event.target.value === "1")}>
        {copy.openings.map((line, i) => <option key={i} value={i}>{line}</option>)}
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
