import { memo, useEffect, useImperativeHandle, useLayoutEffect, useMemo, useRef, useState, type Ref } from "react";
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
  Undo2,
  Redo2,
  CopyPlus,
  LayoutGrid,
  ChevronDown,
  ChevronRight,
  Clapperboard,
  FileVideo,
  Film,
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
  position,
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
  generate: WandSparkles,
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
  if (n.kind === "generate") return t("Выбор модели после проверки", "Choose model after validation");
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
const detailZoom = .45;
const fitOptions = { padding: { x: 27, top: 82, bottom: 90 }, maxZoom: 1.1 };
export type BoardProps = {
  navigateTo?: Ref<(id: string) => void>;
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
  add: (k: Kind, point?: Point, after?: string) => void;
  undo?: () => void;
  redo?: () => void;
  duplicate?: (ids: string[]) => void;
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
  const [continuation, suggest] = useState<{from:string; point:Point}>();
  const [multi, mark] = useState<string[]>([]);
  useEffect(() => { if (!props.library) suggest(undefined); }, [props.library]);
  useEffect(() => { mark([]); }, [folded]);
  const source = continuation && graph.nodes.find(n => n.id === continuation.from);
  const nextKinds = source ? kinds.filter(k => ports[source.kind][1] === ports[k][0]) : kinds;
  const [zoom, setZoom] = useState(1);
  const flow = useReactFlow<FlowNode, Edge>();
  const [moving, move] = useState<Record<string, Point>>({});
  const g = useMemo(() => surface(graph, folded), [graph, folded]);
  const groupId = folded ? graph.group[0] : undefined;
  const choose = (id: string) => {
    if (id === groupId) setFolded(false);
    select(id);
  };
  const afterExpand = useRef<(Point & { zoom: number }) | null>(null);
  const bounds = useRef<HTMLDivElement>(null);
  const manualView = useRef<{width: number; height: number} | null>(null);
  const takeCamera = () => {
    afterExpand.current = null;
    const box = bounds.current;
    if (box) manualView.current = {width: box.clientWidth, height: box.clientHeight};
  };
  const focus = (id: string, targetZoom = 1) => {
    const node = graph.nodes.find((n) => n.id === id);
    if (!node) return;
    takeCamera();
    if(portrait){ void flow.setCenter(102,order.indexOf(node.kind)*190+80,{zoom:1.2});return; }
    mark([]);
    select(id);
    const x = node.position.x + 102, y = node.position.y + 98;
    if (folded && graph.group.includes(id)) {
      // The next resize would otherwise refit the entire graph over the chosen node.
      afterExpand.current = { x, y, zoom: targetZoom };
      setFolded(false);
    } else {
      void flow.setCenter(x, y, { zoom: targetZoom });
    }
  };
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
  const overview = !readOnly && zoom < .1;
  const motion=!!frame && !frame.stale && !staticOnly && effects && zoom>=detailZoom;
  useSignals(bounds,frame,motion);
  const fit = () => void flow.fitView(fitOptions);
  useLayoutEffect(() => {
    const box = bounds.current;
    if (!box) return;
    // A structural change starts a new layout. Its first observer delivery can
    // arrive after a manual camera action, even when the box did not resize.
    manualView.current = null;
    let timer = 0;
    const resize = new ResizeObserver(() => {
      stack(!!readOnly && box.clientWidth<620);
      window.clearTimeout(timer);
      timer = window.setTimeout(() => {
        const view = manualView.current;
        if (view && view.width === box.clientWidth && view.height === box.clientHeight) return;
        manualView.current = null;
        const target = afterExpand.current;
        afterExpand.current = null;
        if (target) void flow.setCenter(target.x, target.y, { zoom: target.zoom });
        else void flow.fitView(fitOptions);
      }, 60);
    });
    resize.observe(box);
    return () => {
      resize.disconnect();
      window.clearTimeout(timer);
    };
  }, [flow, folded, g.nodes.length, readOnly]);
  function changes(list: NodeChange<FlowNode>[]) {
    if (readOnly) return;
    const next = { ...moving };
    const saved = new Map<string, Point>();
    for (const c of list) if (c.type === "select" && c.selected) {
      if (list.some(change => change.type === "select" && !change.selected)) mark([]);
      else if (selected !== c.id) mark(old => Array.from(new Set([...old,selected,c.id])));
      choose(c.id);
    }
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
  const selection = new Set([selected, ...multi]);
  const visible = g.nodes.map((n) => {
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
      selected: !readOnly && selection.has(n.id) && !groupSize,
      ariaLabel: index + 1 + " · " + (groupSize ? t("Развернуть группу", "Expand group") : titles(t)[n.kind]),
      data: {
        item: n,
        index,
        t,
        groupSize,
        stage:frame?.stages[n.id],
        readOnly,
        media: readOnly ? (frame?.stale ? undefined : frame?.stages[n.id]?.media) : props.previews[n.id],
        picked: !groupSize ? selection.has(n.id) : graph.group.includes(selected),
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
  const term = query.trim().toLowerCase();
  const names = titles(t);
  const filter = (k: Kind) => names[k].toLowerCase().includes(term);
  const number = /^[#№]?\s*(\d+)$/.exec(term)?.[1];
  const found = props.library && !source
    ? graph.nodes.filter((n, i) => number ? i + 1 === Number(number) : filter(n.kind))
    : [];
  const additions = nextKinds.filter(filter);
  const goTo = (id: string) => {
    const current = flow.getZoom();
    focus(id, current < detailZoom ? 1 : current);
    if (props.library) {
      props.setLibrary(false);
      search("");
      bounds.current?.querySelector<HTMLButtonElement>(".wf-add")?.focus({ preventScroll: true });
    }
  };
  // Follow inspector links through the same reveal and camera logic as node search.
  useImperativeHandle(props.navigateTo, () => goTo);
  return (
    <div
      ref={bounds}
      className="wf-canvas"
      data-portrait={portrait}
      data-motion={readOnly ? motion : undefined}
      data-simple={zoom<detailZoom}
      data-overview={overview}
      onPlayCapture={e=>onlyPlayer(e.target as HTMLMediaElement)}
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => {
        e.preventDefault();
        if(readOnly)return;
        const id=(e.target as Element).closest<HTMLElement>(".react-flow__node")?.dataset.id;
        const file=e.dataTransfer.files[0];
        if (file) {
          if (id && id !== groupId) props.attach?.(id, file);
          return;
        }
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
        onlyRenderVisibleElements={g.nodes.length>36 && zoom>detailZoom}
        // A 500-step column spans ~124,000px before the Fit view margins.
        minZoom={.001}
        nodesDraggable={navigation.nodesDraggable && !readOnly}
        onNodesChange={(batch) => changes(batch.toArray())}
        onNodeClick={(e, n) => {
          if (readOnly || (e.target instanceof Element && e.target.closest("audio,video,button,a"))) return;
          if ((e.shiftKey || e.ctrlKey || e.metaKey) && !folded) {
            mark(old => Array.from(new Set([...old,selected,n.id])));
          } else mark([]);
          choose(n.id);
        }}
        onPaneClick={() => mark([])}
        onNodeDoubleClick={(_, n) => focus(n.id)}
        onConnect={receive}
        onConnectEnd={(e, state) => {
          if (readOnly || !pro || folded || state.isValid || state.toNode || state.fromHandle?.type !== "source" ||
              !(e.target instanceof Element) || !e.target.classList.contains("react-flow__pane")) return;
          const from = state.fromNode?.id;
          const pointer = "changedTouches" in e ? e.changedTouches[0] : e;
          if (!pointer || !from || graph.edges.some(edge => edge.source === from)) return;
          suggest({from,point:flow.screenToFlowPosition({x:pointer.clientX,y:pointer.clientY})});
          search("");
          props.setLibrary(true);
        }}
        isValidConnection={ok}
        onMoveStart={(event) => { if (event) takeCamera(); }}
        onMoveEnd={(_, v) => setZoom(v.zoom)}
        onInit={fit}
        maxZoom={1.8}
        deleteKeyCode={null}
        nodesConnectable={!folded && !readOnly}
        nodesFocusable
        edgesFocusable={false}
        fitView
        fitViewOptions={fitOptions}
        ariaLabelConfig={{
          "node.a11yDescription.default": readOnly ? t("Только просмотр","Read only") : t(
            "Выберите узел клавишей Enter или Пробел. Стрелки перемещают его.",
            "Enter or Space selects the node. Arrow keys move it.",
          ),
        }}
        aria-label={t("Схема процесса", "Workflow canvas")}
      >
        {!overview && <Background gap={22} size={1.2} color="#414652" />}
        {pro && graph.nodes.length > 0 && (
          <MiniMap
            pannable
            zoomable
            ariaLabel={t("Мини-карта процесса", "Workflow minimap")}
            onClick={(_, point) => {
              takeCamera();
              void flow.setCenter(point.x, point.y, { zoom: flow.getZoom() });
            }}
            onNodeClick={(event, n) => {
              event.stopPropagation();
              goTo(n.id);
            }}
            position="bottom-right"
            nodeColor={(n) => (n.id === selected ? "#FF5800" : "#808ca6")}
            maskColor="#080b13aa"
            maskStrokeColor="#becbe5"
            maskStrokeWidth={1}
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
              placeholder={source ? t("Найти узел", "Search nodes") : t("Название или номер", "Name or number")}
              value={query}
              onChange={(e) => search(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && term && !e.nativeEvent.isComposing && found.length === 1) {
                  e.preventDefault();
                  goTo(found[0]!.id);
                }
              }}
            />
          </label>
          {found.length > 0 && (
            <>
              <small>{t("На доске", "On board")}</small>
              {found.map((n) => (
                <button key={n.id} onClick={() => goTo(n.id)}>
                  <span className="wf-step-number">{String(indices.get(n.id)! + 1).padStart(2, "0")}</span>
                  {names[n.kind]}
                  <ChevronRight />
                </button>
              ))}
            </>
          )}
          {additions.length > 0 && <small>{source ? t("Подключить следующий узел", "Connect next node") : t("Добавить или перетащить", "Add or drag")}</small>}
          {additions.map((k) => {
            const Icon = icons[k];
            return (
              <button
                key={k}
                draggable={!source}
                onDragStart={(e) => {
                  e.dataTransfer.setData("application/x-factory-node", k);
                  e.dataTransfer.effectAllowed = "copy";
                }}
                onClick={() => props.add(k,source && continuation?.point,source?.id)}
              >
                <Icon />
                {titles(t)[k]}
                <Plus />
              </button>
            );
          })}
          {!found.length && !additions.length && <p>{t("Ничего не найдено", "No matches")}</p>}
        </div>
      )}
      {pro && !readOnly && !props.library && <div className="wf-edit-tools">
        <button type="button" aria-label={t("Отменить правку","Undo edit")} disabled={!props.undo} onClick={props.undo}><Undo2/></button>
        <button type="button" aria-label={t("Вернуть правку","Redo edit")} disabled={!props.redo} onClick={props.redo}><Redo2/></button>
        <button type="button" disabled={!selected || folded} aria-label={t("Дублировать выделение","Duplicate selection")}
          onClick={() => { props.duplicate?.([...selection]); mark([]); }}><CopyPlus/></button>
        <button type="button" aria-label={t("Разложить узлы","Arrange nodes")} disabled={!graph.nodes.length} onClick={() => {
          props.update({...graph,nodes:graph.nodes.map((n,i) => ({...n,position:position(i,graph.nodes.length)}))});
          requestAnimationFrame(fit);
        }}><LayoutGrid/></button>
        {document.fullscreenEnabled && <button type="button" aria-label={t("Полный экран","Full screen")} onClick={() => {
          if (document.fullscreenElement) void document.exitFullscreen().catch(() => undefined);
          else void bounds.current?.requestFullscreen().catch(() => undefined);
        }}><Maximize/></button>}
      </div>}
      <div className="wf-camera" onClickCapture={takeCamera}>
        <button aria-label={t("Уменьшить", "Zoom out")} onClick={() => void flow.zoomOut()}>
          <Minus />
        </button>
        <button title="100%" onClick={() => void flow.zoomTo(1)}>
          {zoom < .01 ? "<1" : Math.round(zoom * 100)}%
        </button>
        <button aria-label={t("Увеличить", "Zoom in")} onClick={() => void flow.zoomIn()}>
          <Plus />
        </button>
        <button aria-label={t("Вместить схему", "Fit view")} onClick={fit}>
          <Maximize />
        </button>
      </div>
      {(!pro || props.library) && <span className="wf-caption">
        <Sparkles size={12} />
        {t("Двойной клик приближает узел", "Double-click a node to zoom")}
      </span>}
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
