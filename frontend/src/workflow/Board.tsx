import { useEffect, useMemo, useRef, useState } from "react";
import {
  ReactFlow,
  ReactFlowProvider,
  Background,
  MiniMap,
  Handle,
  Position,
  useReactFlow,
  type Node,
  type Edge,
  type NodeProps,
  type Connection,
  type NodeChange,
  type IsValidConnection,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { useCanvasNavigation } from "./useCanvasNavigation";
import {
  Box,
  Captions,
  CheckCheck,
  ChevronDown,
  ChevronRight,
  Clapperboard,
  FileVideo,
  Film,
  Focus,
  FolderOpen,
  Group,
  Image,
  Layers3,
  Lightbulb,
  Maximize,
  Mic,
  Minus,
  Move,
  Plus,
  Search,
  Scissors,
  ScrollText,
  Sparkles,
  Speech,
  WandSparkles,
  X,
} from "lucide-react";
import {
  kinds,
  ports,
  mayConnect,
  titles,
  type Graph,
  type Kind,
  type Point,
  type Step,
  type Text,
} from "./graph";
import { Poster } from "./Posters";

export const icons: Record<Kind, typeof Box> = {
  assembly: FileVideo,
  finalize: Film,
  idea: Lightbulb,
  script: ScrollText,
  frames: Image,
  video: Clapperboard,
  voice: Mic,
  edit: Scissors,
  source: FileVideo,
  asr: Speech,
  shorts: Film,
  captions: Captions,
  scene: Box,
  animate: Move,
  render: WandSparkles,
  ffmpeg: Film,
  review: CheckCheck,
};
export function choices(k: Kind, t: Text): string[] {
  switch (k) {
    case "finalize":
      return ["AAC 96 kb/s", "AAC 128 kb/s"];
    case "video":
      return ["Wan GGUF · 144 × 256", "Wan GGUF · 288 × 512", t("Загрузить дубль", "Import take")];
    case "frames":
      return [t("3 сцены · 9:16", "3 shots · 9:16"), t("3 сцены · 16:9", "3 shots · 16:9")];
    case "voice":
      return ["Piper", t("Своя запись WAV", "Your WAV")];
    case "script":
      return [t("Свой текст", "Own script"), t("Предложение Daily", "Daily proposal"), "Qwen · RU"];
    case "edit":
    case "ffmpeg":
      return ["FFmpeg · MP4", "MP4 + SRT"];
    case "asr":
      return ["Whisper · small"];
    case "shorts":
      return ["9:16", "1:1", "16:9"];
    case "captions":
      return ["SRT", t("В кадре", "Burn in")];
    case "animate":
      return ["24 fps", "30 fps", "60 fps"];
    case "render":
      return ["MP4 · H.264"];
    default:
      return [];
  }
}
function hint(n: Step, t: Text) {
  if (n.kind === "review") return t("Ручная проверка", "Manual review");
  if (n.kind === "scene") return t("Внешняя сцена", "External scene");
  if (n.kind === "source") return t("Нужны права", "Rights required");
  if (n.kind === "idea") return n.note || t("Добавьте описание", "Enter a brief");
  return choices(n.kind, t)[Number(n.setting)] || "";
}
export type LocalPreview = { url: string; video: boolean };
function TileVisual({ item, media }: { item: Step; media?: LocalPreview }) {
  if (media)
    return (
      <div className="wf-sample">
        {media.video ? (
          <video className="nodrag nopan nokey" muted preload="metadata" playsInline src={media.url + "#t=0.1"} />
        ) : (
          <img src={media.url} alt="" />
        )}
      </div>
    );
  if (["voice", "asr"].includes(item.kind))
    return (
      <div className="wf-waves" aria-hidden>
        {Array.from({ length: 44 }, (_, i) => (
          <i key={i} style={{ height: 6 + Math.abs(Math.sin(i * 1.73) * Math.sin(i * 0.27)) * 34 }} />
        ))}
      </div>
    );
  if (["frames", "video", "edit", "source", "shorts", "scene", "animate", "render"].includes(item.kind))
    return (
      <div className={"wf-sample wf-sample-" + item.kind} aria-hidden>
        <Poster
          kind={
            ["scene", "render", "animate"].includes(item.kind)
              ? "render"
              : ["shorts", "source"].includes(item.kind)
                ? "cut"
                : "story"
          }
        />
        {item.kind === "frames" && (
          <>
            <i />
            <i />
          </>
        )}
      </div>
    );
  return (
    <div className="wf-lines" aria-hidden>
      <i />
      <i />
      <i />
    </div>
  );
}
type FlowNode = Node<
  {
    item: Step;
    t: Text;
    index: number;
    input: Position;
    output: Position;
    groupSize: number;
    active: boolean;
    media?: LocalPreview;
  },
  "step"
>;
function Tile({ data: d }: NodeProps<FlowNode>) {
  const { item: n, t } = d,
    Icon = d.groupSize ? Layers3 : icons[n.kind];
  return (
    <div className={"wf-tile" + (d.active ? " picked" : "")} data-kind={n.kind}>
      {(ports[n.kind][0] || d.groupSize > 0) && (
        <Handle type="target" position={d.input} isConnectable={!d.groupSize} />
      )}
      <div>
        <span className="wf-icon">
          <Icon size={18} />
        </span>
        <strong>{d.groupSize ? t("Группа", "Group") : titles(t)[n.kind]}</strong>
        <small>{String(d.index + 1).padStart(2, "0")}</small>
      </div>
      {d.groupSize ? (
        <div className="wf-folded">
          <FolderOpen />
          {d.groupSize} {t("узл.", "steps")}
        </div>
      ) : n.kind === "review" ? (
        <div className="wf-approval">
          <CheckCheck size={18} />
          {t("Решение автора", "Human decision")}
        </div>
      ) : (
        <TileVisual item={n} media={d.media} />
      )}
      <p>{d.groupSize ? t("Развернуть", "Expand") : hint(n, t)}</p>
      {(ports[n.kind][1] || d.groupSize > 0) && (
        <Handle type="source" position={d.output} isConnectable={!d.groupSize} />
      )}
    </div>
  );
}
const nodeTypes = { step: Tile };
export type BoardProps = {
  graph: Graph;
  selected: string;
  select: (id: string) => void;
  pro: boolean;
  t: Text;
  update: (g: Graph) => void;
  add: (k: Kind, point?: Point) => void;
  connect: (src: string, dst: string) => void;
  library: boolean;
  setLibrary: (open: boolean) => void;
  group: () => void;
  previews: Record<string, LocalPreview>;
  folded: boolean;
  setFolded: (fold: boolean) => void;
};
function surface(g: Graph, fold: boolean) {
  if (!fold || g.group.length < 2) return g;
  const first = g.group[0]!;
  const remap = (id: string) => (g.group.includes(id) ? first : id);
  return {
    ...g,
    nodes: g.nodes.filter((n) => remap(n.id) === n.id),
    edges: g.edges
      .map((e) => ({ source: remap(e.source), target: remap(e.target) }))
      .filter((e) => e.source !== e.target),
  };
}
function Canvas(props: BoardProps) {
  const navigation = useCanvasNavigation();
  const { graph, select, t, selected, pro, folded, setFolded } = props;
  const [query, search] = useState("");
  const [zoom, setZoom] = useState(1);
  const flow = useReactFlow<FlowNode, Edge>();
  const [moving, move] = useState<Record<string, Point>>({});
  const g = useMemo(() => surface(graph, folded), [graph, folded]);
  const groupId = folded ? graph.group[0] : undefined;
  const choose = (id: string) => {
    if (id === groupId) setFolded(false);
    select(id);
  };
  const focus = (id: string) => {
    const node = graph.nodes.find((n) => n.id === id);
    if (!node) return;
    if (graph.group.includes(id)) setFolded(false);
    select(id);
    void flow.setCenter(node.position.x + 102, node.position.y + 76, { zoom: 1 });
  };
  const bounds = useRef<HTMLDivElement>(null);
  const fit = () => void flow.fitView({ padding: { x: 27, top: 82, bottom: 90 }, maxZoom: 1.1 });
  useEffect(() => {
    const box = bounds.current;
    if (!box) return;
    let timer = 0;
    const resize = new ResizeObserver(() => {
      window.clearTimeout(timer);
      timer = window.setTimeout(
        () => void flow.fitView({ padding: { x: 27, top: 82, bottom: 90 }, maxZoom: 1.1 }),
        60,
      );
    });
    resize.observe(box);
    return () => {
      resize.disconnect();
      window.clearTimeout(timer);
    };
  }, [flow, folded, g.nodes.length]);
  function changes(list: NodeChange<FlowNode>[]) {
    const next = { ...moving };
    const saved = new Map<string, Point>();
    for (const c of list) if (c.type === "select" && c.selected) choose(c.id);
    for (const c of list)
      if (c.type === "position" && c.position) {
        if (c.dragging) next[c.id] = c.position;
        else {
          delete next[c.id];
          saved.set(c.id, c.position);
        }
      }
    if (!saved.size && !Object.keys(next).length) return;
    move(next);
    if (saved.size)
      props.update({
        ...graph,
        nodes: graph.nodes.map((n) => (saved.has(n.id) ? { ...n, position: saved.get(n.id)! } : n)),
      });
  }
  const visible = g.nodes.map((n, i) => {
    const index = graph.nodes.findIndex((step) => step.id === n.id);
    const reverse = Math.floor(index / (graph.nodes.length > 6 ? 4 : 3)) % 2 === 1;
    const turn = (index + 1) % (graph.nodes.length > 6 ? 4 : 3) === 0;
    const first = index > 0 && index % (graph.nodes.length > 6 ? 4 : 3) === 0;
    const groupSize = n.id === groupId ? graph.group.length : 0;
    return {
      id: n.id,
      type: "step" as const,
      position: moving[n.id] ?? n.position,
      draggable: groupSize ? false : undefined,
      selected: n.id === selected && !groupSize,
      ariaLabel: i + 1 + " · " + (groupSize ? t("Развернуть группу", "Expand group") : titles(t)[n.kind]),
      data: {
        item: n,
        index,
        t,
        groupSize,
        media: props.previews[n.id],
        active: !groupSize ? n.id === selected : graph.group.includes(selected),
        input: first ? Position.Top : reverse ? Position.Right : Position.Left,
        output: turn ? Position.Bottom : reverse ? Position.Left : Position.Right,
      },
    };
  });
  const wires: Edge[] = g.edges.map((e) => ({
    ...e,
    id: e.source + "-" + e.target,
    type: "smoothstep",
    style: {
      stroke: e.target === selected || e.source === selected ? "var(--accent)" : "#939fb6",
      strokeWidth: 2.1,
    },
  }));
  const ok: IsValidConnection<Edge> = (c) => !folded && mayConnect(graph, c.source, c.target);
  const receive = (c: Connection) => props.connect(c.source, c.target);
  const filter = (k: Kind) => titles(t)[k].toLowerCase().includes(query.trim().toLowerCase());
  return (
    <div
      ref={bounds}
      className="wf-canvas"
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => {
        e.preventDefault();
        const k = e.dataTransfer.getData("application/x-factory-node") as Kind;
        if (kinds.includes(k))
          props.add(k, flow.screenToFlowPosition({ x: e.clientX - 95, y: e.clientY - 62 }));
      }}
    >
      <ReactFlow<FlowNode, Edge>
        {...navigation}
        nodes={visible}
        edges={wires}
        nodeTypes={nodeTypes}
        onNodesChange={(batch) => changes(batch.toArray())}
        onNodeClick={(_, n) => choose(n.id)}
        onNodeDoubleClick={(_, n) => focus(n.id)}
        onConnect={receive}
        isValidConnection={ok}
        onMoveEnd={(_, v) => setZoom(v.zoom)}
        onInit={fit}
        maxZoom={1.8}
        deleteKeyCode={null}
        nodesConnectable={!folded}
        nodesFocusable
        edgesFocusable={false}
        fitView
        fitViewOptions={{ padding: { x: 27, top: 82, bottom: 90 }, maxZoom: 1.1 }}
        ariaLabelConfig={{
          "node.a11yDescription.default": t(
            "Выберите узел клавишей Enter или Пробел. Стрелки перемещают его.",
            "Enter or Space selects the node. Arrow keys move it.",
          ),
        }}
        aria-label={t("Схема процесса", "Workflow canvas")}
      >
        <Background gap={22} size={1.2} color="#414652" />
        {pro && graph.nodes.length > 0 && (
          <MiniMap
            pannable
            zoomable
            position="bottom-right"
            nodeColor={(n) => (n.id === selected ? "#FF5800" : "#808ca6")}
            maskColor="#080b13aa"
            bgColor="#202432"
            style={{ width: 126, height: 74, bottom: 13 }}
          />
        )}
      </ReactFlow>
      {!graph.nodes.length && !props.library && (
        <div className="wf-empty-board">
          <span>
            <Group size={34} />
          </span>
          <h2>{t("Начните с первого узла", "Start with a node")}</h2>
          <p>
            {t("Добавьте тему, исходник или сцену Blender.", "Add a brief, a source or a Blender scene.")}
          </p>
          <button className="hot" onClick={() => props.setLibrary(true)}>
            <Plus />
            {t("Добавить узел", "Add node")}
          </button>
        </div>
      )}
      <div className="wf-floating">
        <button
          className="wf-add"
          onClick={() => props.setLibrary(!props.library)}
          aria-expanded={props.library}
        >
          {props.library ? <X /> : <Plus />}
          {t("Узлы", "Nodes")}
        </button>
        {pro && graph.nodes.length > 1 && (
          <button onClick={props.group}>
            <Layers3 />
            {t("Группа", "Group")}
          </button>
        )}
        {!!graph.group.length && (
          <button onClick={() => setFolded(!folded)}>
            <ChevronDown />
            {folded ? t("Развернуть", "Expand") : t("Свернуть", "Collapse")}
          </button>
        )}
      </div>
      {props.library && (
        <div
          className="wf-picker"
          onKeyDown={(e) => {
            if (e.key === "Escape") {
              props.setLibrary(false);
              bounds.current?.querySelector<HTMLButtonElement>(".wf-add")?.focus();
            }
          }}
        >
          <label>
            <Search />
            <input
              autoFocus
              aria-label={t("Поиск узлов", "Node search")}
              placeholder={t("Найти узел", "Search nodes")}
              value={query}
              onChange={(e) => search(e.target.value)}
            />
          </label>
          {graph.nodes.some((n) => filter(n.kind)) && (
            <>
              <small>{t("На доске", "On board")}</small>
              {graph.nodes
                .filter((n) => filter(n.kind))
                .map((n) => (
                  <button
                    key={n.id}
                    onClick={() => {
                      focus(n.id);
                      props.setLibrary(false);
                    }}
                  >
                    <Focus />
                    {titles(t)[n.kind]}
                    <ChevronRight />
                  </button>
                ))}
            </>
          )}
          <small>{t("Добавить или перетащить", "Add or drag")}</small>
          {kinds.filter(filter).map((k) => {
            const Icon = icons[k];
            return (
              <button
                key={k}
                draggable
                onDragStart={(e) => {
                  e.dataTransfer.setData("application/x-factory-node", k);
                  e.dataTransfer.effectAllowed = "copy";
                }}
                onClick={() => props.add(k)}
              >
                <Icon />
                {titles(t)[k]}
                <Plus />
              </button>
            );
          })}
          {!kinds.some(filter) && <p>{t("Ничего не найдено", "No matches")}</p>}
        </div>
      )}
      <div className="wf-camera">
        <button aria-label={t("Уменьшить", "Zoom out")} onClick={() => void flow.zoomOut()}>
          <Minus />
        </button>
        <button title="100%" onClick={() => void flow.zoomTo(1)}>
          {Math.round(zoom * 100)}%
        </button>
        <button aria-label={t("Увеличить", "Zoom in")} onClick={() => void flow.zoomIn()}>
          <Plus />
        </button>
        <button aria-label={t("Вместить схему", "Fit view")} onClick={fit}>
          <Maximize />
        </button>
      </div>
      <span className="wf-caption">
        <Sparkles size={12} />
        {t("Двойной клик приближает узел", "Double-click a node to zoom")}
      </span>
    </div>
  );
}
export function Board(props: BoardProps) {
  return (
    <ReactFlowProvider>
      <Canvas {...props} />
    </ReactFlowProvider>
  );
}
