export type Lang = "ru" | "en";
export type Text = (ru: string, en: string) => string;
export const words =
  (lang: Lang): Text =>
  (ru, en) =>
    lang === "ru" ? ru : en;
export const templates = {
  story: ["idea", "script", "frames", "video", "voice", "edit", "review"],
  cut: ["source", "asr", "shorts", "captions", "review"],
  render: ["scene", "animate", "render", "ffmpeg", "review"],
} as const;
export type Template = keyof typeof templates;
export type Kind = (typeof templates)[Template][number] | "assembly" | "finalize" | "generate";
export const types = Object.keys(templates) as Template[];

// One typed, non-forking lane in this prototype. Ports describe the whole
// accumulated package (e.g. voice produces video with a dialogue track).
export const ports: Record<Kind, [string, string]> = {
  assembly: ["", "daily"],
  finalize: ["daily", "master"],
  idea: ["", "brief"],
  generate: ["brief", "master"],
  script: ["brief", "script"],
  frames: ["script", "shots"],
  video: ["shots", "takes"],
  voice: ["takes", "voiced"],
  edit: ["voiced", "master"],
  source: ["", "source"],
  asr: ["source", "words"],
  shorts: ["words", "clips"],
  captions: ["clips", "master"],
  scene: ["", "scene"],
  animate: ["scene", "animation"],
  render: ["animation", "mp4"],
  ffmpeg: ["mp4", "master"],
  review: ["master", ""],
};
export const kinds = Object.keys(ports) as Kind[];
export const titles = (t: Text): Record<Kind, string> => ({
  assembly: t("Сборка Daily", "Daily edit"),
  finalize: t("Экспорт FFmpeg", "FFmpeg export"),
  idea: t("Тема", "Brief"),
  generate: t("Генерация · MOCK", "Generate · MOCK"),
  script: t("Сценарий", "Script"),
  frames: t("Кадры", "Shots"),
  video: t("Видео", "Video"),
  voice: t("Голос", "Voice"),
  edit: t("Монтаж", "Edit"),
  source: t("Исходник", "Source"),
  asr: t("Расшифровка", "Transcribe"),
  shorts: "Shorts",
  captions: t("Субтитры", "Captions"),
  scene: "Blender / 3D",
  animate: t("Анимация", "Animation"),
  render: t("Рендер MP4", "Render MP4"),
  ffmpeg: "FFmpeg",
  review: "Review",
});
export const templateTitles = (t: Text) => ({
  story: t("Видео из идеи", "Video from an idea"),
  cut: t("Shorts из видео", "Video to Shorts"),
  render: t("3D-анимация", "3D animation"),
  blank: t("Новый процесс", "New workflow"),
});
export type Point = { x: number; y: number };
export type Step = { id: string; kind: Kind; position: Point; note: string; setting: string };
export type Wire = { source: string; target: string };
export type Graph = { nodes: Step[]; edges: Wire[]; group: string[] };
export type Version = { number: number; date: string; graph: Graph; check?: string[] };
export type Flow = {
  id: string;
  name: string;
  preset: Template | "blank";
  archived: boolean;
  updated: string;
  graph: Graph;
  versions: Version[];
};
export type Shelf = { items: Flow[]; current?: string };
export const stamp = () => new Date().toISOString();
export const uid = () => crypto.randomUUID();
export const keyFor = (id: string) => "factory.workflow.preview.v1." + encodeURIComponent(id);
export function position(i: number, count: number): Point {
  const columns = count > 6 ? 4 : 3;
  const row = Math.floor(i / columns);
  return { x: (row % 2 ? columns - 1 - (i % columns) : i % columns) * 260, y: row * 248 };
}
export function step(kind: Kind, point: Point): Step {
  return { id: uid(), kind, position: { x: point.x, y: point.y }, note: "", setting: "" };
}
export function create(preset: Flow["preset"], t: Text): Flow {
  const recipe = preset === "blank" ? [] : templates[preset];
  const nodes = recipe.map((kind, i) => step(kind, position(i, recipe.length)));
  return {
    id: uid(),
    name: templateTitles(t)[preset],
    preset,
    archived: false,
    updated: stamp(),
    versions: [],
    graph: {
      nodes,
      group: [],
      edges: nodes.slice(1).map((n, i) => ({ source: nodes[i]!.id, target: n.id })),
    },
  };
}
export function localEpisode(t: Text): Flow {
  const flow = create("story", t);
  flow.name = "Qwen → Wan → Piper → Review";
  for (const step of flow.graph.nodes) {
    if (step.kind === "script") step.setting = "2";
    if (step.kind === "video") step.setting = "1";
  }
  return flow;
}

export function videoGraph(t: Text): Flow {
  return shortGraph(t, "generate");
}

export function dailyGraph(t: Text): Flow {
  return shortGraph(t, "finalize");
}

function shortGraph(t: Text, stage: "generate" | "finalize"): Flow {
  const flow = create("blank", t);
  const lane: Kind[] = [stage === "generate" ? "idea" : "assembly", stage, "review"];
  const nodes = lane.map((kind, i) => step(kind, position(i, lane.length)));
  flow.name = stage === "generate" ? t("Видео по тексту · MOCK", "Text to video · MOCK") : "Daily → FFmpeg → Review";
  flow.graph = {nodes, edges: nodes.slice(1).map((n, i) => ({source: nodes[i]!.id, target: n.id})), group: []};
  return flow;
}
export function mayConnect(g: Graph, source: string, target: string) {
  const a = g.nodes.find((n) => n.id === source),
    b = g.nodes.find((n) => n.id === target);
  if (!a || !b || a.id === b.id || !ports[a.kind][1] || ports[a.kind][1] !== ports[b.kind][0]) return false;
  if (g.edges.some((e) => e.source === source || e.target === target)) return false;
  const visited = new Set([source]);
  let cursor: string | undefined = target;
  while (cursor) {
    if (visited.has(cursor)) return false;
    visited.add(cursor);
    cursor = g.edges.find((e) => e.source === cursor)?.target;
  }
  return true;
}
export function link(g: Graph, source: string, target: string): Graph {
  return mayConnect(g, source, target) ? { ...g, edges: [...g.edges, { source, target }] } : g;
}
export function without(g: Graph, id: string): Graph {
  return {
    nodes: g.nodes.filter((n) => n.id !== id),
    edges: g.edges.filter((e) => e.source !== id && e.target !== id),
    group: [],
  };
}
export function chain(g: Graph, first: string): Step[] {
  const result: Step[] = [];
  let node = g.nodes.find((n) => n.id === first);
  while (node && !result.includes(node)) {
    result.push(node);
    const next = g.edges.find((e) => e.source === node!.id)?.target;
    node = g.nodes.find((n) => n.id === next);
  }
  return result;
}
// Match the checked board, including copies and boards edited after choosing a preset.
export function briefRule(g: Graph, episodes: boolean) {
  if (g.nodes.some(n => n.kind === "generate")) return { mode: "video", limit: 240 } as const;
  if (episodes && g.nodes.some(n => n.kind === "script" && n.setting === "2"))
    return { mode: "episode", limit: 100 } as const;
  return null;
}

export function validate(g: Graph, t: Text, episodes = false) {
  if (!g.nodes.length) return [t("Добавьте первый узел", "Add a starting node")];
  const issues: string[] = [];
  const input = g.nodes.filter((n) => !ports[n.kind][0]);
  if (input.length !== 1) issues.push(t("Нужен один вход в процесс", "Use one starting node"));
  if (g.nodes.filter((n) => n.kind === "review").length !== 1)
    issues.push(t("Завершите процесс одним Review", "Finish with one Review"));
  const names = titles(t);
  const seen: Graph = { ...g, edges: [] };
  for (const e of g.edges) {
    if (!mayConnect(seen, e.source, e.target)) issues.push(t("Несовместимая связь", "Invalid connection"));
    else seen.edges.push(e);
  }
  for (const n of g.nodes) {
    if (ports[n.kind][0] && !g.edges.some((e) => e.target === n.id))
      issues.push(names[n.kind] + t(" — нет входа", " — missing input"));
    if (ports[n.kind][1] && !g.edges.some((e) => e.source === n.id))
      issues.push(names[n.kind] + t(" — нет выхода", " — missing output"));
    if (n.kind === "idea") {
      const lines = n.note
        .trim()
        .split(/\r?\n/)
        .map((x) => x.trim())
        .filter(Boolean);
      const rule = briefRule(g, episodes);
      if (!lines.length) issues.push(t("Введите тему выпуска", "Enter a brief"));
      else if (rule?.mode === "video") {
        if (n.note.length > rule.limit) issues.push(t("Описание видео — до 240 знаков.", "Use up to 240 characters for the video brief."));
      } else if (rule?.mode === "episode" && (n.note.length > rule.limit || lines.length > 1)) {
        issues.push(t("Введите одну тему на русском до 100 знаков в одну строку.",
          "Enter one Russian topic on a single line, up to 100 characters."));
      } else if (n.note.length > 406 || lines.length > 4 || lines.some((x) => x.length > 100))
        issues.push(
          t(
            "Для Factory Agent оставьте тему и до трёх действий, до 100 знаков на строку.",
            "Use a topic and up to three actions, 100 characters per line for Factory Agent.",
          ),
        );
    }
  }
  return issues;
}
// An explicit allowlist across accounts, even for nested values. No free text,
// resource IDs, model choices, credentials, rights or previous decisions.
export function copyFlow(flow: Flow, sameAccount: boolean, t: Text): Flow {
  const fresh = create(flow.preset, t);
  const g = flow.graph;
  const nodes = g.nodes.map((old) => {
    const next = step(old.kind, old.position);
    if (sameAccount) {
      next.note = old.note;
      next.setting = old.setting;
    }
    return next;
  });
  const ids = new Map(g.nodes.map((n, i) => [n.id, nodes[i]!.id]));
  const edges = g.edges.map((e) => ({ source: ids.get(e.source)!, target: ids.get(e.target)! }));
  return {
    ...fresh,
    name: (sameAccount ? flow.name : fresh.name) + t(" · копия", " · copy"),
    graph: { nodes, edges, group: g.group.map((id) => ids.get(id)!) },
  };
}
export type StoryLane = { steps: Kind[]; topics: string[] };
export function projectStory(g: Graph, t: Text): StoryLane | null {
  const head = g.nodes.find(n => n.kind === "idea");
  if (!head || validate(g, t).length || g.nodes.length !== templates.story.length ||
      new Set(g.nodes.map(n => n.id)).size !== g.nodes.length ||
      g.nodes.some(n => (n.setting !== "" && n.setting !== "0") || (n !== head && n.note.trim()))) return null;
  const steps = chain(g, head.id).map(n => n.kind);
  if (steps.length !== templates.story.length || steps.some((s, i) => s !== templates.story[i])) return null;
  const topics = head.note.trim().split(/\r?\n/).map(s => s.trim()).filter(Boolean);
  return topics.length >= 2 && new Set(topics).size === topics.length ? {steps, topics} : null;
}

export function snapshot(flow: Flow, check?: string[]): Flow {
  const latest = flow.versions.at(-1);
  const version = {
    number: (latest?.number ?? 0) + 1,
    date: stamp(),
    graph: structuredClone(flow.graph),
    check,
  };
  return { ...flow, updated: version.date, versions: [...flow.versions, version] };
}
export function restore(flow: Flow, version: Version): Flow {
  const backup = snapshot(flow);
  return { ...backup, graph: structuredClone(version.graph) };
}
// Reject damaged storage without overwriting it. Drafts may be incomplete
// (unconnected inputs), but every saved reference must resolve locally.
function intact(g: Graph) {
  if (!Array.isArray(g?.nodes) || !Array.isArray(g.edges) || !Array.isArray(g.group)) return false;
  const ids = new Set(g.nodes.map((n) => n.id));
  if (
    ids.size !== g.nodes.length ||
    g.nodes.some(
      (n) =>
        typeof n.id !== "string" ||
        !n.id ||
        !kinds.includes(n.kind) ||
        typeof n.note !== "string" ||
        typeof n.setting !== "string" ||
        !Number.isFinite(n.position?.x) ||
        !Number.isFinite(n.position?.y),
    )
  )
    return false;
  const read: Graph = { ...g, edges: [] };
  for (const e of g.edges) {
    if (!mayConnect(read, e.source, e.target)) return false;
    read.edges.push(e);
  }
  if (g.group.length) {
    const sequence = chain(g, g.group[0]!);
    if (g.group.some((id, i) => id !== sequence[i]?.id)) return false;
  }
  return true;
}
export function parseShelf(raw: string): Shelf {
  const data = JSON.parse(raw) as Shelf;
  if (
    !Array.isArray(data?.items) ||
    new Set(data.items.map((f) => f.id)).size !== data.items.length ||
    data.items.some(
      (f) =>
        typeof f.id !== "string" ||
        !f.id ||
        typeof f.name !== "string" ||
        typeof f.updated !== "string" ||
        typeof f.archived !== "boolean" ||
        (f.preset !== "blank" && !types.includes(f.preset)) ||
        !intact(f.graph) ||
        !Array.isArray(f.versions) ||
        f.versions.some(
          (v, i) =>
            v.number !== i + 1 ||
            typeof v.date !== "string" ||
            !intact(v.graph) ||
            (v.check !== undefined &&
              (!Array.isArray(v.check) || v.check.some((c) => typeof c !== "string"))),
        ),
    )
  )
    throw Error("Invalid draft");
  return data;
}
export function readShelf(id: string): Shelf {
  const raw = localStorage.getItem(keyFor(id));
  return raw === null ? { items: [] } : parseShelf(raw);
}
export function insert(shelf: Shelf, flow: Flow): Shelf {
  return { current: flow.id, items: [flow, ...shelf.items] };
}
