import { isDirection, type Direction } from "./director.ts";
import {
  acyclic,
  crew,
  gaps,
  inputs,
  portsFor,
  portsValid,
  recipeTitle,
  recipes,
  template,
  toggleBlender,
  visible,
  type Draft,
  type Id,
  type Doc,
  type Recipe,
  type Text,
} from "./graph.ts";
import type { Feed, Profile } from "./data.ts";

export const engines = [
  "DEMO",
  "Qwen · Factory",
  "OpenAI API",
  "Claude API",
  "Gemini API",
  "Factory Router",
] as const;
export type Intent = {
  direction?: Direction;
  recipe?: Recipe;
  brief?: string;
  language?: "ru" | "en";
  cadence?: "daily";
  blender?: boolean;
  tools?: Partial<Record<"art" | "video" | "script" | "voice", number>>;
  dialog?: "hook" | "script";
  engine?: (typeof engines)[number];
};
export type Proposal = {
  account: string;
  uid: string;
  stamp: number;
  count: number;
  change: Intent;
  target?: string;
};
export type Response =
  | { kind: "plan"; proposal: Proposal }
  | { kind: "help" | "models" | "diagnose" | "settings" | "blocked"; text: string };

export function propose(
  question: string,
  doc: Doc,
  a: Profile,
  accounts: Profile[],
  t: Text,
  engine: (typeof engines)[number] = "DEMO",
  briefFromHome = false,
): Response {
  const director = /^AI Director: /i.test(question);
  const q = question.trim().replace(/^(?:AI Director|Workflow):\s*/i, ""),
    d = doc.draft;
  const patch: Intent = {};
  const reply = (kind: "help" | "models" | "diagnose" | "settings" | "blocked", text: string): Response => ({
    kind,
    text,
  });
  if (
    !q ||
    q.length > 700 ||
    /(secret|password|api[-_ ]?key|sk-[a-zA-Z0-9]{10}|токен|парол|секрет|ключ[а-я]* API)/i.test(q)
  )
    return reply(
      "blocked",
      t(
        "Не вставляйте секреты в чат. Настройте доступ в Провайдерах.",
        "Do not paste secrets. Configure credentials in Providers.",
      ),
    );
  if (
    /(удал|обой(ти|ди)|отключ[иа].*(права|review)|автопубли|опублику|запусти|купи|заплат|publish now|skip review|delete|execute|bypass|install|download weights|https?:|powershell|cmd\.exe|[<>{}])/i.test(
      q,
    )
  )
    return reply(
      "blocked",
      t(
        "Могу изменить только локальный план. Запуск, публикация и доступы остаются в штатных инструментах.",
        "I can only propose a local edit. Execution, delivery and permissions stay in Factory.",
      ),
    );
  if (/(ошиб|почему|диагност|завис|сбо|error|fail|gpu|vram|why|diagnos)/i.test(q))
    return reply(
      "diagnose",
      t(
        "Для узлов этого черновика нет серверного запуска. Проверьте фактические задания аккаунта по их ID. Порядок в очереди не определяет номер узла.",
        "This draft has no server run. Check account jobs by ID. Job order is not a node association.",
      ),
    );
  if (/(доступн|какие модели|подключен|подключён|list models|available|connected models)/i.test(q))
    return reply(
      "models",
      t(
        "Показываю только данные Factory. Наличие модели в каталоге не подтверждает готовность исполнителя.",
        "Showing Factory data. Listing a model does not verify its runtime.",
      ),
    );
  const plan = (target?: string): Response => ({
    kind: "plan",
    proposal: {
      account: a.id,
      uid: d.uid,
      stamp: d.stamp,
      count: doc.versions.length,
      change: patch,
      target,
    },
  });
  if (/копи|copy|duplicate/i.test(q)) {
    const choices = accounts.filter(
      (x) => x.id !== a.id && [x.slug, x.name].some((v) => v && q.toLowerCase().includes(v.toLowerCase())),
    );
    const dest = choices.length === 1 ? choices[0] : undefined;
    if (!dest)
      return reply(
        "help",
        t("Укажите другой контент-аккаунт по имени.", "Name the destination content account."),
      );
    if (/язык|language|\ben\b|\bru\b/i.test(q) && ["ru", "en"].includes(dest.language))
      patch.language = dest.language as "en" | "ru";
    return plan(dest.id);
  }
  if (/(как |объясн|зачем|что такое|расскажи|how |explain|what is)/i.test(q)) {
    if (/(провер|review|прав|rights|мастер|master)/i.test(q))
      return reply(
        "help",
        t(
          "Проверьте основания прав, речь и переходы. В Review выберите «Текущий master» и сверьте версию. Решение принимает автор.",
          "Verify rights, speech and cuts. In Review choose Current master and check its version. The author decides.",
        ),
      );
    if (/(режим|схем|узел|workflow|node|draft|процесс)/i.test(q))
      return reply(
        "help",
        t(
          "В простом режиме заполните тему и откройте нужный этап. В профессиональном откройте узел и выберите источник во «Входах и связях». Версии доступны под названием.",
          "Enter a brief and open a stage. In Professional choose a source under Inputs & wiring. Versions are in the workflow menu.",
        ),
      );
    return reply(
      "help",
      t(
        "Начните с шаблона, укажите задачу и права. «Проверить процесс» покажет недостающие данные. Готовый TXT можно открыть в Agent. Выпуск проверяет автор в Review.",
        "Start from a template and provide a brief and rights. Check workflow lists missing inputs. Take the TXT into Agent. The author reviews the master.",
      ),
    );
  }
  // Detailed direction lives in the stacked Director study. Base Studio can
  // only prepare the existing three-shot recipe.
  if (director) {
    patch.recipe = "story";
    patch.brief = q.slice(0, 100);
    return plan();
  }
  const build =
    /shorts|созда|собер|сдела|спроект|план для|workflow для|build|create|make |draft a|plan for|нуж(ен|но|на)/i.test(
      q,
    );
  if (
    build ||
    ((briefFromHome || /^Workflow: /i.test(question)) &&
      !/распис|schedule|настрой|setting|аккаунт|qwen|piper|gemini|\bwan\b|добав|add blender/i.test(q))
  ) {
    patch.recipe = /продукт|товар|скриншот|product|demo of/i.test(q)
      ? "product"
      : /нарез|highlight|recut/i.test(q)
        ? "recut"
        : /исходник|запис|recording|footage/i.test(q)
          ? "shorts"
          : /3d|blender/i.test(q)
            ? "render"
            : /персонаж|аватар|avatar/i.test(q)
              ? "avatar"
              : /озвуч|voiceover/i.test(q)
                ? "voice"
                : /команд|team/i.test(q)
                  ? "team"
                  : "story";
    patch.brief = q.replace(/^.*?(?:\sпро\s|\sо\s|\sabout\s)/i, "").slice(0, 100);
  }
  if (/(ежеднев|каждый день|daily|every day)/i.test(q)) patch.cadence = "daily";
  if (/blender|3d/i.test(q) && !patch.recipe) patch.blender = !/убер|remove|без blender/i.test(q);
  if (/(английск|english|язык en)/i.test(q)) patch.language = "en";
  if (/(русск|russian|язык ru)/i.test(q)) patch.language = "ru";
  if (/хук.*(реч|голос|озвуч)|(реч|голос|озвуч).*хук|hook.*voice|voice.*hook/i.test(q)) patch.dialog = "hook";
  const tools: Intent["tools"] = {};
  if (/qwen/i.test(q)) tools.script = 1;
  if (/gemini/i.test(q)) tools.art = 2;
  if (/\bwan\b/i.test(q)) tools.video = /288|512/i.test(q) ? 1 : 0;
  if (/piper/i.test(q)) tools.voice = 0;
  if (Object.keys(tools).length) patch.tools = tools;
  if (!Object.keys(patch).length)
    return reply(
      /распис|schedule|настрой|setting|аккаунт/i.test(q) ? "settings" : "help",
      t(
        "Уточните действие. Можно собрать план по теме, сменить язык черновика, выбрать модели или проверить очередь. Время запуска меняется только в Daily.",
        "Try a topic, change draft language, choose models or inspect the queue. Only Daily changes run times.",
      ),
    );
  if (engine !== "DEMO") patch.engine = engine;
  return plan();
}

// No patch paths, shell commands, URLs or provider tools enter the reducer.
export function preview(p: Proposal, doc: Doc, a: Profile, accounts: Profile[], t: Text) {
  const d = doc.draft,
    c = p.change;
  if (p.account !== a.id || p.uid !== d.uid || p.stamp !== d.stamp || p.count !== doc.versions.length)
    throw Error(
      t("Черновик изменился. Запросите новый план.", "The draft changed. Request a fresh proposal."),
    );
  if (
    Object.keys(p).some((k) => !["account", "uid", "stamp", "count", "change", "target"].includes(k)) ||
    !c ||
    typeof c !== "object" ||
    Array.isArray(c) ||
    Object.keys(c).some(
      (k) =>
        ![
          "recipe",
          "brief",
          "language",
          "cadence",
          "tools",
          "blender",
          "dialog",
          "engine",
          "direction",
        ].includes(k),
    ) ||
    (c.direction !== undefined &&
      (!isDirection(c.direction) ||
        c.recipe !== "story" ||
        c.brief !== c.direction.brief.idea ||
        Object.keys(c).length !== 3)) ||
    (c.recipe !== undefined && !recipes.includes(c.recipe)) ||
    (c.brief !== undefined && (typeof c.brief !== "string" || !c.recipe || c.brief.length > 100)) ||
    (c.language !== undefined && c.language !== "ru" && c.language !== "en") ||
    (c.cadence !== undefined && c.cadence !== "daily") ||
    (c.blender !== undefined && typeof c.blender !== "boolean") ||
    (c.engine !== undefined && !engines.includes(c.engine)) ||
    (c.dialog !== undefined && c.dialog !== "hook" && c.dialog !== "script")
  )
    throw Error(t("Неизвестная операция", "Unsupported edit"));
  const diff: { label: string; before: string; after: string }[] = [];
  const row = (label: string, before: string, after: string) => diff.push({ label, before, after });
  const spec = crew(t),
    none = t("Не задано", "Unset");
  const target = accounts.find((x) => x.id === p.target && x.id !== a.id);
  if (
    p.target !== undefined &&
    (!target ||
      Object.keys(c).some((k) => k !== "language") ||
      (c.language && target.language !== c.language))
  )
    throw Error(t("Проверьте аккаунт назначения", "Verify destination"));
  let next = structuredClone(d);
  if (target) {
    row(t("Новая копия", "New copy"), a.name, target.name);
    row(t("Содержимое", "Contents"), d.name, t("Только узлы и связи", "Structure only"));
  } else if (c.recipe) {
    const fresh = template(c.recipe, t).draft;
    next = { ...fresh, uid: d.uid, stamp: d.stamp };
    row(t("Шаблон", "Template"), recipeTitle(d.recipe ?? "team", t), fresh.name);
    row(t("Тема", "Brief"), d.brief || none, c.brief || none);
    row(
      t("Исходники и права", "Sources & rights"),
      d.ownership || none,
      t("Указать заново", "Provide again"),
    );
    next.brief = c.brief ?? "";
    if (c.direction) {
      next.direction = structuredClone(c.direction);
      next.language = c.direction.brief.language;
      next.name = c.direction.brief.idea;
      next.nodes.script = { tool: 0, format: 0, output: c.direction.shots.map((s) => s.action).join("\n") };
      row("AI Director", d.direction?.brief.goal ?? none, c.direction.brief.goal);
    }
  }
  if (c.blender !== undefined) {
    if ((!visible(next).includes("video") && !next.blender) || !!next.blender === c.blender)
      throw Error(
        t(
          "Эта замена подходит для схемы с генератором видео. Проверьте текущий шаблон.",
          "This swap requires a video generator. Check the template.",
        ),
      );
    next = toggleBlender(next, c.blender);
    const a = t("Видеодубли", "Video takes"),
      b = t("3D-сцена → камера → Blender Render", "3D scene → camera → Blender Render");
    row(t("После раскадровки", "After storyboard"), c.blender ? a : b, c.blender ? b : a);
  }
  const members = visible(next);
  if (c.tools !== undefined && (!c.tools || typeof c.tools !== "object" || Array.isArray(c.tools)))
    throw Error("Invalid selection");
  for (const [id, index] of Object.entries(c.tools ?? {})) {
    const k = id as Id;
    if (
      !["script", "art", "video", "voice"].includes(k) ||
      !members.includes(k) ||
      !Number.isInteger(index) ||
      !spec[k].tools[index]
    )
      throw Error(
        t("В этой схеме нет такого узла или инструмента.", "This graph lacks the requested node or tool."),
      );
    row(spec[k].node, spec[k].tools[next.nodes[k]?.tool ?? 0]!, spec[k].tools[index]!);
    next.nodes[k] = { format: 0, ...next.nodes[k], tool: index };
  }
  if (c.dialog) {
    if (!members.includes(c.dialog) || !members.includes("voice"))
      throw Error(t("Нет ветки озвучки", "No voice track"));
    const old = next.edges.find((w) => w.port === "dialog");
    row(spec.voice.node, old ? spec[old.source].node : none, spec[c.dialog].node);
    next.edges = [
      ...next.edges.filter((e) => e.port !== "dialog"),
      { port: "dialog", target: "voice", source: c.dialog },
    ];
  }
  if (c.engine) {
    row(t("Предпочтение AI", "AI preference"), d.engine ?? "DEMO", c.engine);
    next.engine = c.engine;
  }
  if (c.cadence) {
    row(
      t("Пожелание", "Preference"),
      next.cadence ?? none,
      t("Ежедневно · без расписания", "Daily · no schedule"),
    );
    next.cadence = c.cadence;
  }
  if (c.language) {
    row(t("Язык плана", "Plan language"), d.language ?? a.language, c.language);
    next.language = c.language;
  }
  if (
    !diff.length ||
    !portsValid(next.edges) ||
    !acyclic(members, next.edges) ||
    next.edges.length !== portsFor(next).length ||
    members.some((id) =>
      inputs[id].some((port) => !next.edges.some((e) => e.target === id && port === e.port)),
    )
  )
    throw Error(t("Сначала восстановите обязательные связи.", "Reconnect required inputs first."));
  return { next, diff, target, missing: gaps(next) };
}
export function gpuInUse(f: Feed) {
  return (
    f.gpuReserved === true ||
    f.jobs?.some((j) => j.resource_class === "GPU" && ["RUNNING", "LEASED"].includes(j.state)) ||
    !!(f.tel?.gpu.available && (f.tel.gpu.utilization_pct ?? 0) > 80)
  );
}
export function versioned(doc: Doc, next: Draft) {
  const now = Date.now();
  return {
    draft: { ...next, stamp: Math.max(now, doc.draft.stamp + 1) },
    versions: [
      ...doc.versions,
      { draft: structuredClone(doc.draft), kind: "save" as const, time: now, issues: [] },
      {
        draft: structuredClone(next),
        kind: "save" as const,
        time: now + 1,
        issues: [],
        origin: "copilot" as const,
      },
    ],
  };
}
