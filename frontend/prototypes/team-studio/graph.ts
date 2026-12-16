import {
  Telescope,
  Magnet,
  ScrollText,
  Palette,
  Clapperboard,
  Scissors,
  ClipboardList,
  ScanEye,
  Send,
  ChartNoAxesCombined,
  Mic,
  ShieldCheck,
  type LucideIcon,
} from "lucide-react";
export type Text = (ru: string, en: string) => string;
export const keys = [
  "research",
  "hook",
  "script",
  "art",
  "video",
  "edit",
  "manager",
  "review",
  "publish",
  "analyst",
  "voice",
  "rights",
] as const;
export type Id = (typeof keys)[number];
export const roles = keys.slice(0, 10);
export const parent = (id: Id): Id => (id === "voice" ? "edit" : id === "rights" ? "review" : id);
export const children = (id: Id): Id[] =>
  id === "edit" ? ["edit", "voice"] : id === "review" ? ["review", "rights"] : [id];
export type Role = {
  icon: LucideIcon;
  title: string;
  node: string;
  about: string;
  prompt: string;
  path: string;
  tools: string[];
  formats: string[];
  tone: string;
};
export function crew(t: Text): Record<Id, Role> {
  const manual = t("Вручную", "Manual"),
    notes = t("Заметки автора", "Author notes");
  return {
    research: {
      icon: Telescope,
      title: t("Исследователь", "Researcher"),
      node: t("Тема и источники", "Brief & sources"),
      about: t("Выберите тему и укажите источники.", "Choose a topic and cite its sources."),
      prompt: t(
        "Выдели одну тему и укажи, чем её можно подтвердить.",
        "Pick one topic and list supporting evidence.",
      ),
      path: "discovery",
      tools: [notes, "Factory Discovery"],
      formats: [t("Тема и факты", "Topic & facts"), t("Список источников", "Source list")],
      tone: "#ff935b",
    },
    hook: {
      icon: Magnet,
      title: t("Автор хуков", "Hook writer"),
      node: t("Первая фраза", "Opening line"),
      about: t("Сформулируйте начало для первых трёх секунд.", "Write the opening three seconds."),
      prompt: t(
        "Предложи короткое начало с действием. Не обещай неподтверждённых результатов.",
        "Open with an action. Avoid unsupported claims.",
      ),
      path: "workspace?tab=agent",
      tools: [manual, "Qwen · Daily"],
      formats: [t("Вопрос", "Question"), t("Действие", "Action"), t("Контраст", "Contrast")],
      tone: "#d8afff",
    },
    script: {
      icon: ScrollText,
      title: t("Сценарист", "Scriptwriter"),
      node: t("Сценарий", "Script"),
      about: t("Разбейте историю на три сцены с репликами.", "Plan three shots and dialogue."),
      prompt: t(
        "Опиши начало, действие и финал. Сохрани героя в каждой сцене.",
        "Describe an opening, an action and an ending with the same character.",
      ),
      path: "workspace?tab=agent",
      tools: ["Factory Agent · TXT", "Qwen · Daily"],
      formats: [t("3 сцены · 15 с", "3 shots · 15 s")],
      tone: "#89c8fc",
    },
    art: {
      icon: Palette,
      title: t("Дизайнер", "Designer"),
      node: t("Раскадровка", "Storyboard"),
      about: t("Задайте стиль, ракурс и внешний вид героя.", "Set style, framing and character details."),
      prompt: t(
        "Зафиксируй одежду, свет, крупность и направление движения.",
        "Specify clothing, light, framing and direction of motion.",
      ),
      path: "creative-library",
      tools: ["Creative Library", t("Свой референс", "Own reference")],
      formats: ["9:16", "16:9"],
      tone: "#ff97a3",
    },
    video: {
      icon: Clapperboard,
      title: t("Генератор видео", "Video generator"),
      node: t("Видеодубли", "Video takes"),
      about: t("Выберите профиль Wan или свои дубли.", "Choose Wan or supply your own takes."),
      prompt: t(
        "Покажи одно непрерывное действие. Сохрани направление взгляда.",
        "Show a continuous action and maintain the eyeline.",
      ),
      path: "daily",
      tools: ["Wan GGUF · 144 × 256", "Wan GGUF · 288 × 512", t("Свой MP4", "Own MP4")],
      formats: [t("3 дубля · MP4", "3 takes · MP4")],
      tone: "#fdbc67",
    },
    edit: {
      icon: Scissors,
      title: t("Монтажёр", "Editor"),
      node: t("Сборка MP4", "MP4 assembly"),
      about: t("Сведите видео, голос и субтитры.", "Combine video, voice and captions."),
      prompt: t(
        "Проверь стыки, паузы и совпадение субтитров с речью.",
        "Check cuts, pauses and subtitle timing.",
      ),
      path: "daily",
      tools: ["FFmpeg · Daily"],
      formats: ["MP4 + SRT", t("MP4 · титры в кадре", "MP4 · burn-in")],
      tone: "#86d9bd",
    },
    manager: {
      icon: ClipboardList,
      title: t("Менеджер производства", "Production manager"),
      node: t("Очередь", "Queue"),
      about: t("Проверьте очередь, повторы и расписание.", "Check the queue, retries and schedule."),
      prompt: t(
        "Проверь очередь перед выпуском и отметь ошибки.",
        "Check for blocked tasks before the release.",
      ),
      path: "/queue",
      tools: ["Factory Queue"],
      formats: [t("Сводка и ID заданий", "Summary & job IDs")],
      tone: "#93bafc",
    },
    review: {
      icon: ScanEye,
      title: "Review",
      node: t("Проверка master", "Master check"),
      about: t("Сверьте права и посмотрите точную версию.", "Verify rights and watch the exact cut."),
      prompt: t(
        "Сверь текущую версию, речь, титры, права и финальную реплику.",
        "Verify the current cut, voice, subtitles, rights and ending.",
      ),
      path: "review",
      tools: [t("Решение человека", "Human decision")],
      formats: [t("Решение в Review", "Decision in Review")],
      tone: "#77dcbb",
    },
    publish: {
      icon: Send,
      title: t("Паблишер", "Publisher"),
      node: t("Черновик поста", "Post draft"),
      about: t("Подготовьте описание без отправки.", "Prepare copy without sending it."),
      prompt: t(
        "Подготовь заголовок и описание только для проверки автором.",
        "Draft a title and description for the author's review.",
      ),
      path: "social",
      tools: ["Social Hub · " + t("черновик", "draft")],
      formats: [t("Описание", "Description"), t("Заголовок и описание", "Title & description")],
      tone: "#ff9a67",
    },
    analyst: {
      icon: ChartNoAxesCombined,
      title: t("Аналитик", "Analyst"),
      node: t("Итоги работы", "Job summary"),
      about: t("Сравните фактические состояния заданий.", "Compare actual job states."),
      prompt: t(
        "Учитывай только задания этого аккаунта. Отделяй ошибки от ожидания.",
        "Use only jobs for this account. Separate failures from waiting.",
      ),
      path: "/queue",
      tools: ["Factory Queue"],
      formats: [t("По состояниям", "By state"), t("По этапам", "By stage")],
      tone: "#c0aaff",
    },
    voice: {
      icon: Mic,
      title: t("Голос", "Voice"),
      node: t("Озвучка", "Voiceover"),
      about: t("Выберите источник речи для монтажа.", "Choose the voice track for editing."),
      prompt: t(
        "Отметь имена и ударения, проверь последнюю фразу.",
        "Check names, stress and the final line.",
      ),
      path: "daily",
      tools: ["Piper", t("Своя запись WAV", "Your WAV")],
      formats: ["WAV"],
      tone: "#91d7ce",
    },
    rights: {
      icon: ShieldCheck,
      title: t("Права на исходники", "Source rights"),
      node: t("Права", "Rights"),
      about: t("Укажите основание использования материалов.", "Record why the sources may be used."),
      prompt: t(
        "Сопоставь исходники с подтверждением прав владельца.",
        "Match every source with ownership evidence.",
      ),
      path: "overview",
      tools: [t("Проверка владельцем", "Owner check")],
      formats: [t("Подтверждение в Factory", "Proof in Factory")],
      tone: "#f6c382",
    },
  };
}
export type Port =
  | "research"
  | "hook"
  | "script"
  | "art"
  | "dialog"
  | "video"
  | "voice"
  | "master"
  | "job"
  | "legal"
  | "decision"
  | "post";
export type Wire = { source: Id; target: Id; port: Port };
export const inputs: Record<Id, Port[]> = {
  research: [],
  hook: ["research"],
  script: ["hook"],
  art: ["script"],
  video: ["art"],
  voice: ["dialog"],
  edit: ["video", "voice"],
  manager: ["master"],
  rights: ["job"],
  review: ["legal"],
  publish: ["decision"],
  analyst: ["post"],
};
export const outputs: Record<Id, Port[]> = {
  research: ["research"],
  hook: ["hook", "dialog"],
  script: ["script", "dialog"],
  art: ["art"],
  video: ["video"],
  voice: ["voice"],
  edit: ["master"],
  manager: ["job"],
  rights: ["legal"],
  review: ["decision"],
  publish: ["post"],
  analyst: [],
};
export const portNames = (t: Text): Record<Port, string> => ({
  research: t("Тема", "Topic"),
  hook: t("Хук", "Hook"),
  script: t("Сцены", "Scenes"),
  art: t("Кадры", "Frames"),
  dialog: t("Реплики", "Dialogue"),
  video: t("Дубли", "Takes"),
  voice: t("Голос", "Voice"),
  master: "Master",
  job: t("Задание", "Job"),
  legal: t("Основание", "Evidence"),
  decision: t("Решение автора", "Human decision"),
  post: t("Контекст поста", "Post context"),
});
export const routes = keys.flatMap((target) =>
  inputs[target].map((port) => ({
    source: port === "dialog" ? ("script" as Id) : keys.find((k) => outputs[k].includes(port))!,
    target,
    port,
  })),
);
export function allowed(a: string, b: string, p: string, q: string) {
  return (
    p === q &&
    keys.some((k) => k === a && outputs[k].includes(p as Port)) &&
    keys.some((k) => k === b && inputs[k].includes(q as Port))
  );
}
export function attach(edges: Wire[], source: Id, target: Id, port: Port) {
  if (!allowed(source, target, port, port)) return edges;
  return [...edges.filter((w) => w.port !== port || w.target !== target), { source, target, port }];
}
export const layout: Record<Id, [number, number]> = {
  research: [0, 0],
  hook: [1, 0],
  script: [2, 0],
  art: [3, 0],
  video: [3, 1],
  voice: [2, 1],
  edit: [1, 1],
  manager: [0, 1],
  rights: [0, 2],
  review: [1, 2],
  publish: [2, 2],
  analyst: [3, 2],
};
export type Point = { x: number; y: number };
export const startPositions = () =>
  Object.fromEntries(keys.map((k) => [k, { x: layout[k][0] * 278, y: layout[k][1] * 206 }])) as Record<
    Id,
    Point
  >;
export const mobileLayout: Record<Id, [number, number]> = {
  research: [0, 0],
  hook: [1, 0],
  script: [1, 1],
  art: [0, 1],
  video: [0, 2],
  voice: [1, 2],
  edit: [0, 3],
  manager: [1, 3],
  rights: [1, 4],
  review: [0, 4],
  publish: [0, 5],
  analyst: [1, 5],
};
export const phonePositions = () =>
  Object.fromEntries(
    keys.map((k) => [k, { x: mobileLayout[k][0] * 216, y: mobileLayout[k][1] * 127 }]),
  ) as Record<Id, Point>;
export type Setting = { tool: number; format: number; prompt?: string; output?: string };
export type Draft = {
  name: string;
  uid: string;
  stamp: number;
  brief: string;
  ownership: "" | "own" | "license";
  proof: string;
  edges: Wire[];
  positions: Record<Id, Point>;
  phone?: Record<Id, Point>;
  nodes: Partial<Record<Id, Setting>>;
  archived: boolean;
};
export type Version = { draft: Draft; time: number; kind: "save" | "check"; issues: Id[] };
export type Doc = { draft: Draft; versions: Version[] };
export type Shelf = { current: string; items: Doc[] };
export const fresh = (t: Text): Doc => ({
  draft: {
    name: t("Новый выпуск", "New episode"),
    uid: crypto.randomUUID(),
    stamp: Date.now(),
    brief: "",
    ownership: "",
    proof: "",
    positions: startPositions(),
    edges: routes,
    nodes: {},
    archived: false,
  },
  versions: [],
});
export function safeCopy(d: Draft, t: Text): Doc {
  const next = fresh(t);
  next.draft.name = t("Копия шаблона", "Template copy");
  next.draft.edges = d.edges
    .filter((e) => allowed(e.source, e.target, e.port, e.port))
    .map(({ source, target, port }) => ({ source, target, port }));
  for (const k of keys) {
    const { x, y } = d.positions[k];
    if (Number.isFinite(x) && Number.isFinite(y)) next.draft.positions[k] = { x, y };
  }
  if (d.phone) {
    const layout = phonePositions();
    for (const id of keys) {
      const { x, y } = d.phone[id];
      if (Number.isFinite(x) && Number.isFinite(y)) layout[id] = { x, y };
    }
    next.draft.phone = layout;
  }
  return next;
}
// Check even imported data before considering a local transfer.
export function acyclic(ids: readonly string[], links: readonly { source: string; target: string }[]) {
  const out = new Map(ids.map((k) => [k, [] as string[]])),
    seen = new Set<string>(),
    path = new Set<string>();
  if (out.size !== ids.length) return false;
  for (const { source, target } of links) {
    if (!out.has(source) || !out.has(target)) return false;
    out.get(source)!.push(target);
  }
  function visit(id: string): boolean {
    if (path.has(id)) return false;
    if (seen.has(id)) return true;
    path.add(id);
    if (!out.get(id)!.every(visit)) return false;
    path.delete(id);
    seen.add(id);
    return true;
  }
  return ids.every(visit);
}
export function portsValid(edges: Wire[]) {
  return (
    edges.every((w) => allowed(w.source, w.target, w.port, w.port)) &&
    new Set(edges.map((w) => w.port)).size === edges.length
  );
}
export function gaps(d: Draft): Id[] {
  const issues = keys.filter((k) =>
    inputs[k].some((p) => !d.edges.some((e) => e.port === p && e.target === k && allowed(e.source, k, p, p))),
  );
  if (!portsValid(d.edges) || !acyclic(keys, d.edges)) issues.push("manager");
  if (!d.brief.trim() || d.brief.trim().length > 100) issues.unshift("research");
  if (!d.proof.trim() || !d.ownership) issues.push("rights");
  const lines = txt(d).split("\n");
  if (lines.length > 4 || lines.some((s) => s.length > 100)) issues.push("script");
  return [...new Set(issues)];
}
export function getSetting(d: Draft, id: Id, all: Record<Id, Role>) {
  const node = d.nodes[id],
    spec = all[id];
  return {
    tool: node?.tool ?? 0,
    format: node?.format ?? 0,
    prompt: node?.prompt ?? spec.prompt,
    output: node?.output ?? "",
  };
}
export function txt(d: Draft) {
  return [
    d.brief.trim(),
    ...(d.nodes.script?.output || "")
      .split(/\r?\n/)
      .map((x) => x.trim())
      .filter(Boolean),
  ].join("\n");
}
export function shelfKey(id: string) {
  return "acf.team.ux.v2/" + encodeURIComponent(id);
}
function intact(d: Draft) {
  return (
    !!d &&
    typeof d.name === "string" &&
    typeof d.uid === "string" &&
    typeof d.brief === "string" &&
    typeof d.proof === "string" &&
    ["own", "license", ""].includes(d.ownership) &&
    Array.isArray(d.edges) &&
    d.edges.every((e) => allowed(e.source, e.target, e.port, e.port)) &&
    new Set(d.edges.map((e) => e.port)).size === d.edges.length &&
    keys.every((k) => Number.isFinite(d.positions[k]?.x) && Number.isFinite(d.positions[k]?.y)) &&
    (!d.phone || keys.every((k) => Number.isFinite(d.phone![k]?.x) && Number.isFinite(d.phone![k]?.y))) &&
    !!d.nodes &&
    Object.entries(d.nodes).every(
      ([id, n]) =>
        keys.includes(id as Id) &&
        Number.isSafeInteger(n.tool) &&
        n.tool >= 0 &&
        n.tool < crew((r) => r)[id as Id].tools.length &&
        Number.isSafeInteger(n.format) &&
        n.format >= 0 &&
        n.format < crew((r) => r)[id as Id].formats.length &&
        (n.prompt === undefined || typeof n.prompt === "string") &&
        (n.output === undefined || typeof n.output === "string"),
    )
  );
}
export function readShelf(value: string | null, t: Text): Shelf {
  if (value === null) {
    const x = fresh(t);
    return { current: x.draft.uid, items: [x] };
  }
  const s = JSON.parse(value) as Shelf;
  if (
    !Array.isArray(s.items) ||
    !s.items.some((x) => x.draft.uid === s.current && !x.draft.archived) ||
    s.items.some(
      (x) => !intact(x.draft) || !x.versions.every((v) => intact(v.draft) && Array.isArray(v.issues)),
    )
  )
    throw Error("Invalid Studio data");
  return s;
}
export function add(s: Shelf, doc: Doc) {
  return { current: doc.draft.uid, items: [doc, ...s.items] };
}
