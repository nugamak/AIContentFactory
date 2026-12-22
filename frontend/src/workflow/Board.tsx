import { memo, useEffect, useMemo, useRef, useState } from "react";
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
import { MediaPreview, mediaLabel, onlyPlayer } from "./MediaPreview";
import { StageLabel, SignalEdge, useSignals } from "./Signals";
import { wireKey, type Preview, type Stage, type Frame } from "./executionFrame";
import "./nodeMedia.css";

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
  if (n.kind === "review") return t("Требуется решение", "Decision required");
  if (n.kind === "scene") return t("Внешняя сцена", "External scene");
  if (n.kind === "source") return t("Нужны права", "Rights required");
  if (n.kind === "idea") return n.note || t("Добавьте описание", "Enter a brief");
  return choices(n.kind, t)[Number(n.setting)] || "";
}
export type LocalPreview = Preview;
const edgeTypes={signal:SignalEdge};
type FlowNode = Node<
  {
    item: Step;
    t: Text;
    index: number;
    input: Position;
    output: Position;
    groupSize: number;
    picked: boolean;
    stage?: Stage;
    readOnly?:boolean;
    media?: LocalPreview;
  },
  "step"
>;
function Tile({data}: NodeProps<FlowNode>) { return <TileBody {...data}/>; }
const TileBody=memo(function TileBody(d:FlowNode["data"]) {
  const { item: n, t } = d,
    Icon = d.groupSize ? Layers3 : icons[n.kind];
  const phase=d.stage?.phase??"unknown";
  const detail=d.groupSize ? t("Развернуть", "Expand") : d.media ? mediaLabel(d.media,t) :
    d.stage?.detail || (n.kind==="idea" && n.note ? t("Текст идеи","Brief text") : hint(n,t));
  const title=d.groupSize ? t("Группа","Group") : titles(t)[n.kind];
  return (
    <div className={"wf-tile" + (d.picked ? " picked" : "")} data-kind={n.kind} data-state={phase}>
      {(ports[n.kind][0] || d.groupSize > 0) && (
        <Handle type="target" position={d.input} isConnectable={!d.groupSize && !d.readOnly} />
      )}
      <div>
        <span className="wf-icon">
          <Icon size={18} />
        </span>
        <strong title={title}>{title}</strong>
        <small>{String(d.index + 1).padStart(2, "0")}</small>
      </div>
      {d.groupSize ? (
        <div className="wf-folded">
          <FolderOpen />
          {d.groupSize} {t("узл.", "steps")}
        </div>
      ) : d.media ? (
        <MediaPreview key={d.media.url} media={d.media} t={t}/>
      ) : (
        <section className="wf-excerpt">
          {n.note ? <span>{n.note}</span> : <>
            <Icon size={23} strokeWidth={1.5}/>
            {n.kind==="review" ? t("Проверка автора","Manual review") :
              n.kind==="assembly" ? "Daily" : n.kind==="finalize" ? "FFmpeg" :
              ["voice","asr"].includes(n.kind) ? t("Нет аудио","No audio") :
              n.kind==="idea" ? t("Идея ролика","Video brief") : n.kind==="script" ? t("Текст сценария","Script text") :
              t("Нет превью","No preview")}
          </>}
        </section>
      )}
      <StageLabel phase={phase} t={t} href={d.stage?.href} detail={d.stage?.detail}/>
      <p title={detail}>{detail || title}</p>
      {(ports[n.kind][1] || d.groupSize > 0) && (
        <Handle type="source" position={d.output} isConnectable={!d.groupSize && !d.readOnly} />
      )}
    </div>
  );
});
const nodeTypes = { step: Tile };
export type BoardProps = {
  frame?: Frame;
  readOnly?: boolean;
  economical?: boolean;
  attach?: (id:string,file:File)=>void;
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
    if(portrait){ void flow.setCenter(102,order.indexOf(node.kind)*190+80,{zoom:1.2});return; }
    select(id);
    void flow.setCenter(node.position.x + 102, node.position.y + 98, { zoom: 1 });
  };
  const bounds = useRef<HTMLDivElement>(null);
  const {frame,readOnly}=props;
  const [portrait,stack]=useState(()=>!!readOnly && window.innerWidth<646);
  const [effects,toggle]=useState(true);
  const [reduced,reduce]=useState(()=>matchMedia("(prefers-reduced-motion: reduce)").matches);
  useEffect(()=>{
    const query=matchMedia("(prefers-reduced-motion: reduce)");
    const change=()=>reduce(query.matches);
    query.addEventListener("change",change);
    return ()=>query.removeEventListener("change",change);
  },[]);
  const staticOnly=props.economical || reduced;
  const motion=!!frame && !frame.stale && !staticOnly && effects && zoom>=.45;
  useSignals(bounds,frame,motion);
  const fit = () => void flow.fitView({ padding: { x: 27, top: 82, bottom: 90 }, maxZoom: 1.1 });
  useEffect(() => {
    const box = bounds.current;
    if (!box) return;
    let timer = 0;
    const resize = new ResizeObserver(() => {
      stack(!!readOnly && box.clientWidth<620);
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
  }, [flow, folded, g.nodes.length, readOnly]);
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
  const indices=useMemo(()=>new Map(graph.nodes.map((step,i)=>[step.id,i])),[graph.nodes]);
  const order=portrait?["assembly","finalize","review"]:[];
  const visible = g.nodes.map((n, i) => {
    const index = indices.get(n.id)!;
    const reverse = Math.floor(index / (graph.nodes.length > 6 ? 4 : 3)) % 2 === 1;
    const turn = (index + 1) % (graph.nodes.length > 6 ? 4 : 3) === 0;
    const first = index > 0 && index % (graph.nodes.length > 6 ? 4 : 3) === 0;
    const groupSize = n.id === groupId ? graph.group.length : 0;
    return {
      id: n.id,
      type: "step" as const,
      position: portrait ? {x:0,y:order.indexOf(n.kind)*190} : moving[n.id] ?? n.position,
      draggable: readOnly || groupSize ? false : undefined,
      selected: n.id === selected && !groupSize,
      ariaLabel: i + 1 + " · " + (groupSize ? t("Развернуть группу", "Expand group") : titles(t)[n.kind]),
      data: {
        item: n,
        index,
        t,
        groupSize,
        stage:frame?.stages[n.id],
        readOnly,
        media: frame?.stages[n.id]?.media ?? props.previews[n.id],
        picked: !groupSize ? n.id === selected : graph.group.includes(selected),
        input: portrait || first ? Position.Top : reverse ? Position.Right : Position.Left,
        output: portrait || turn ? Position.Bottom : reverse ? Position.Left : Position.Right,
      },
    };
  });
  const wires = useMemo(()=>{
    return g.edges.map(e=>{
      const id=wireKey(e.source,e.target);
      const phase=frame?.wires[id]?.phase??"unknown";
      return {...e,id,type:"signal",data:{phase,observed:frame?.updated,moving:motion && phase==="running",
        selected:e.source===selected || e.target===selected}};
    });
  },[g.edges,frame,selected,motion]);
  const ok: IsValidConnection<Edge> = (c) => !folded && mayConnect(graph, c.source, c.target);
  const receive = (c: Connection) => props.connect(c.source, c.target);
  const filter = (k: Kind) => titles(t)[k].toLowerCase().includes(query.trim().toLowerCase());
  return (
    <div
      ref={bounds}
      className="wf-canvas"
      data-portrait={portrait}
      data-motion={motion}
      data-simple={zoom<.45}
      onPlayCapture={e=>onlyPlayer(e.target as HTMLMediaElement)}
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => {
        e.preventDefault();
        if(readOnly)return;
        const id=(e.target as Element).closest<HTMLElement>(".react-flow__node")?.dataset.id;
        const file=e.dataTransfer.files[0];
        if(id && file && id!==groupId){props.attach?.(id,file);return;}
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
        edgeTypes={edgeTypes}
        onlyRenderVisibleElements={g.nodes.length>36 && zoom>.45}
        minZoom={.04}
        nodesDraggable={navigation.nodesDraggable && !readOnly}
        onNodesChange={(batch) => changes(batch.toArray())}
        onNodeClick={(_, n) => choose(n.id)}
        onNodeDoubleClick={(_, n) => focus(n.id)}
        onConnect={receive}
        isValidConnection={ok}
        onMoveEnd={(_, v) => setZoom(v.zoom)}
        onInit={fit}
        maxZoom={1.8}
        deleteKeyCode={null}
        nodesConnectable={!folded && !readOnly}
        nodesFocusable
        edgesFocusable={false}
        fitView
        fitViewOptions={{ padding: { x: 27, top: 82, bottom: 90 }, maxZoom: 1.1 }}
        ariaLabelConfig={{
          "node.a11yDescription.default": readOnly ? t("Только просмотр","Read only") : t(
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
      {readOnly ? <div className="wf-floating">
        <button aria-pressed={effects && !staticOnly} disabled={staticOnly} onClick={()=>toggle(!effects)}>
          {staticOnly ? t("Без движения","Static") : t("Анимация","Animation")}
        </button>
      </div> : <div className="wf-floating">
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
      </div>}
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
