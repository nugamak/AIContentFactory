import { Navigator } from "./Navigator";
import React, { useEffect, useRef, useState } from "react";
import {
  ReactFlow,
  ReactFlowProvider,
  Background,
  Handle,
  MiniMap,
  Position as P,
  useReactFlow,
  type Node,
  type NodeProps,
  type Edge,
  type NodeChange,
  MarkerType,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { useCanvasNavigation } from "../../src/workflow/useCanvasNavigation";
import { Focus, Minus, Plus, RotateCcw, Settings2, Link2Off } from "lucide-react";
import {
  allowed,
  attach,
  inputs,
  outputs,
  portNames,
  visible,
  resetPositions,
  portsFor,
  layout,
  getSetting,
  crew,
  type Draft,
  type Id,
  type Text,
  type Point,
  type Port,
  type Role,
} from "./graph";
import { statusLine, type Feed } from "./data";
type Args = {
  d: Draft;
  t: Text;
  f: Feed;
  update: (d: Partial<Draft>) => void;
  edit: (id: Id) => void;
  bad: () => void;
};
type Tile = Node<
  {
    mobile: boolean;
    pin: (p: Port, input: boolean) => P;
    key: Id;
    r: Role;
    label: string;
    note: string;
    num: number;
    lost: boolean;
    t: Text;
    edit: () => void;
  },
  "step"
>;
function socket(id: Id, port: Port, input: boolean, mobile: boolean) {
  if (mobile) {
    if (port === "script" || port === "legal") return input ? P.Right : P.Left;
    if (["research", "master", "post"].includes(port)) return input ? P.Left : P.Right;
    return input ? P.Top : P.Bottom;
  }
  if (port === "dialog") return input ? P.Top : P.Bottom;
  if (port === "video") return P.Bottom;
  if (port === "art" || port === "job") return input ? P.Top : P.Bottom;
  const back = layout[id as keyof typeof layout]?.[1] === 1;
  return back === input ? P.Right : P.Left;
}
function Step({ data: { key: id, r, note, num, t, lost, label, edit, pin } }: NodeProps<Tile>) {
  const Icon = r.icon;
  function offset(port: Port, input: boolean) {
    const side = pin(port, input);
    const shared = [
      ...inputs[id].map((p) => ({ p, input: true })),
      ...outputs[id].map((p) => ({ p, input: false })),
    ].filter((v) => pin(v.p, v.input) === side);
    if (shared.length < 2) return;
    const i = shared.findIndex((v) => v.p === port && v.input === input);
    const value = (i ? 75 : 25) + "%";
    return side === P.Top || side === P.Bottom ? { left: value } : { top: value };
  }
  const pins = (list: Port[], isIn: boolean) =>
    list.map((port) => (
      <Handle
        key={port}
        id={port}
        type={isIn ? "target" : "source"}
        position={pin(port, isIn)}
        style={offset(port, isIn)}
        title={(isIn ? t("Вход", "Input") : t("Выход", "Output")) + " · " + portNames(t)[port]}
      />
    ));
  return (
    <div
      data-node={id}
      className={"tile" + (lost ? " unrouted" : "")}
      style={{ "--tone": r.tone } as React.CSSProperties}
    >
      {pins(inputs[id], true)}
      <div className="tit">
        <Icon size={17} />
        <span title={r.title}>
          {String(num).padStart(2, "0")} ·{" "}
          {id === "manager" ? t("Менеджер", "Manager") : id === "rights" ? "Review" : id === "product" ? t("Продукт", "Product") : r.title}
        </span>
        <button
          className="bare nodrag nopan"
          aria-label={t("Изменить ", "Edit ") + r.title}
          onClick={(e) => {
            e.stopPropagation();
            edit();
          }}
        >
          <Settings2 size={15} />
        </button>
      </div>
      <strong>{r.node}</strong>
      <small>
        {lost ? (
          <>
            <Link2Off size={13} />
            {t("Разрыв связи", "Missing link")}
          </>
        ) : (
          note || label
        )}
      </small>
      {pins(outputs[id], false)}
    </div>
  );
}
const nodeTypes = { step: Step };
const regular = { padding: { x: 36, top: 32, bottom: 96 }, maxZoom: 1.12 };
const compact = { padding: { x: 14, top: 20, bottom: 76 }, maxZoom: 1.02 };
function Graph({ d, t, f, update, edit, bad, mobile }: Args & { mobile: boolean }) {
  const navigation = useCanvasNavigation(mobile);
  const options = mobile ? compact : regular;
  const base = resetPositions(d, mobile),
    members = visible(d),
    sockets = portsFor(d);
  const pos = mobile ? (d.phone ?? base) : d.positions;
  const positionKey = mobile ? "phone" : "positions";
  const ref = useRef<HTMLDivElement>(null),
    flow = useReactFlow<Tile, Edge>();
  const [chosen, pick] = useState<Id>("research"),
    [temp, setTemp] = useState<Partial<Record<Id, Point>>>({});
  const [zoom, setZoom] = useState(1),
    all = crew(t);
  const fit = () => void flow.fitView(options);
  useEffect(() => {
    let timer = 0;
    const box = ref.current!;
    const ob = new ResizeObserver(() => {
      clearTimeout(timer);
      timer = window.setTimeout(() => void flow.fitView(options), 70);
    });
    ob.observe(box);
    return () => {
      ob.disconnect();
      clearTimeout(timer);
    };
  }, [flow, d.uid]);
  const nodes: Tile[] = members.map((id, i) => {
    const r = all[id],
      s = getSetting(d, id, all);
    const lost = inputs[id].some((p) => !d.edges.some((e) => e.target === id && p === e.port));
    const note = lost ? "" : statusLine(id, s.tool, f, t) || (id === "research" ? d.brief : "") || s.output;
    return {
      id,
      type: "step",
      selected: id === chosen,
      position: temp[id] ?? pos[id],
      ariaLabel: r.title + " · " + r.node,
      data: {
        key: id,
        mobile,
        pin: (port, isIn) => {
          if ((!d.recipe || d.recipe === "team") && !d.blender) return socket(id, port, isIn, mobile);
          if (port === "dialog") return isIn ? P.Top : P.Bottom;
          const e = sockets.find((w) => w.port === port);
          if (!e) return isIn ? P.Left : P.Right;
          const a = base[id],
            b = base[isIn ? e.source : e.target];
          if (port === "video" && a.y === b.y && Math.abs(a.x - b.x) > 280) return P.Bottom;
          if (a.y !== b.y) return b.y > a.y ? P.Bottom : P.Top;
          return b.x > a.x ? P.Right : P.Left;
        },
        r,
        t,
        label: r.tools[s.tool] || r.node,
        note,
        num:
          (!d.recipe || d.recipe === "team") && !d.blender
            ? id === "rights"
              ? 8
              : id === "voice"
                ? 6
                : i + 1
            : i + 1,
        lost,
        edit: () => {
          pick(id);
          edit(id);
        },
      },
    };
  });
  const edges: Edge[] = d.edges.map((e) => {
    const color = "#8996ae";
    return {
      id: e.port,
      source: e.source,
      target: e.target,
      sourceHandle: e.port,
      targetHandle: e.port,
      type: "smoothstep",
      style: { stroke: color, strokeWidth: 2 },
      markerEnd: { type: MarkerType.ArrowClosed, color, width: 17, height: 17 },
    };
  });
  function changes(list: NodeChange<Tile>[]) {
    const moving = { ...temp },
      save = { ...pos };
    let persist = false,
      changed = false;
    for (const c of list) {
      if (c.type === "select" && c.selected) pick(c.id as Id);
      if (c.type !== "position" || !c.position) continue;
      changed = true;
      if (c.dragging) moving[c.id as Id] = c.position;
      else {
        delete moving[c.id as Id];
        save[c.id as Id] = c.position;
        persist = true;
      }
    }
    if (changed) setTemp(moving);
    if (persist) update({ [positionKey]: save });
  }
  return (
    <div className="kd-board"><div
      className="canvas"
      ref={ref}
      onKeyDownCapture={(e) => {
        if (
          e.key === "Enter" &&
          e.target instanceof HTMLElement &&
          e.target.classList.contains("react-flow__node")
        ) {
          const id = e.target.querySelector<HTMLElement>("[data-node]")?.dataset.node;
          if (id) {
            e.preventDefault();
            e.stopPropagation();
            pick(id as Id);
            edit(id as Id);
          }
        }
      }}
    >
      <ReactFlow<Tile, Edge>
        nodeTypes={nodeTypes}
        nodes={nodes}
        edges={edges}
        onNodeClick={(e, n) => {
          if ((e.target as Element).closest(".react-flow__handle")) return;
          pick(n.id as Id);
          edit(n.id as Id);
        }}
        onNodesChange={(batch) => changes(batch.toArray())}
        isValidConnection={(c) => allowed(c.source, c.target, c.sourceHandle ?? "", c.targetHandle ?? "")}
        onConnect={(c) => {
          if (allowed(c.source, c.target, c.sourceHandle ?? "", c.targetHandle ?? ""))
            update({ edges: attach(d.edges, c.source as Id, c.target as Id, c.sourceHandle as Port) });
        }}
        onConnectEnd={(_, st) => {
          if (!st.isValid) bad();
        }}
        {...navigation}
        maxZoom={1.75}
        fitView
        fitViewOptions={options}
        onInit={fit}
        onMoveEnd={(_, v) => setZoom(v.zoom)}
        edgesFocusable={false}
        deleteKeyCode={null}
        nodesFocusable
        aria-label={t("Схема выпуска", "Episode workflow")}
        ariaLabelConfig={{
          "node.a11yDescription.default": t(
            "Enter открывает настройки. Пробел выбирает узел, стрелки перемещают.",
            "Enter opens settings. Space selects and arrows move.",
          ),
        }}
      >
        <Background gap={20} size={1.05} color="#414856" />
        <MiniMap
          onClick={(_, p) => void flow.setCenter(p.x,p.y,{ zoom:flow.getZoom() })}
          onNodeClick={(_,node)=> {pick(node.id as Id); void flow.fitView({nodes:[node],maxZoom:1});}}
          nodeColor={(n) => (n.id === chosen ? "#ff5800" : "#748499")}
          maskColor="#10131b99"
          bgColor="#202533"
          pannable
          zoomable
          style={{ height: 62, width: 112, bottom: 12 }}
        />
      </ReactFlow>
      <div className="camera">
        <button aria-label={t("Уменьшить", "Zoom out")} onClick={() => void flow.zoomOut()}>
          <Minus />
        </button>
        <button onClick={() => void flow.zoomTo(1)} title="100%">
          {Math.round(zoom * 100)}%
        </button>
        <button aria-label={t("Увеличить", "Zoom in")} onClick={() => void flow.zoomIn()}>
          <Plus />
        </button>
        <button
          aria-label={t("Вместить", "Fit")}
          onClick={() => {
            if (mobile) ref.current?.scrollIntoView({ block: "nearest", inline: "nearest" });
            fit();
          }}
        >
          <Focus />
        </button>
        <button
          aria-label={t("Выровнять узлы", "Reset layout")}
          onClick={() => {
            update({ [positionKey]: resetPositions(d, mobile) });
            requestAnimationFrame(fit);
          }}
        >
          <RotateCcw />
        </button>
      </div>
    </div>
    <Navigator key={d.uid} d={d} t={t} chosen={chosen} jump={id=>{
      pick(id);
      void flow.fitView({nodes:[{id}],maxZoom:1});
    }}/>
    </div>
  );
}
export function Canvas(props: Args) {
  const [mobile, change] = useState(() => matchMedia("(max-width:760px)").matches);
  useEffect(() => {
    const media = matchMedia("(max-width:760px)"),
      apply = () => change(media.matches);
    media.addEventListener("change", apply);
    return () => media.removeEventListener("change", apply);
  }, []);
  return (
    <ReactFlowProvider key={String(mobile) + props.d.recipe + String(props.d.blender)}>
      <Graph {...props} mobile={mobile} />
    </ReactFlowProvider>
  );
}
