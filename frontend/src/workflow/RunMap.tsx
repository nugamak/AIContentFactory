import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Workflow, X } from "lucide-react";
import { useWorkers } from "../api/hooks";
import { Button } from "../components/primitives";
import { Board } from "./Board";
import { accepts, type Frame } from "./executionFrame";
import { position, type Graph, type Text } from "./graph";
import "./studio.css";

const noop=()=>{};

export function RunMap({graph,title,t,frame,offline}:{
  graph:Graph;title:string;t:Text;frame:Frame;offline:boolean;
}) {
  // The validated export lane has a fixed dependency order. A persisted
  // document may serialize its nodes by ID, including in reverse order.
  // Lay out a view only. Keep the saved graph, its IDs and digest intact.
  const display = useMemo(() => {
    const order = ["assembly", "finalize", "review"];
    const nodes = [...graph.nodes].sort((a,b) => order.indexOf(a.kind) - order.indexOf(b.kind));
    return {...graph, nodes: nodes.map((node,i) => ({...node, position: position(i,nodes.length)}))};
  }, [graph]);
  const [open,show]=useState(false);
  const dialog=useRef<HTMLDialogElement>(null);
  const [expired,expire]=useState(false);
  const [last,remember]=useState(frame);
  const workers=useWorkers(open);
  const current=accepts(last,frame);
  const visible=current?frame:last;
  const live=Object.values(visible.stages).some(s=>["waiting","leased","running"].includes(s.phase));
  const stale=offline || !current || (expired && live);
  const gpu=workers.data;
  const economical=workers.isError || !gpu || (gpu.gpu_enabled &&
    !gpu.gpu_locks.some(l=>l.lock_name===gpu.gpu_lock_name && l.state==="AVAILABLE"));
  useEffect(()=>{
    // Store only observations from the current revision, never a draft mutation.
    if(current)remember(frame);
  },[current,frame]);
  useEffect(()=>{
    expire(false);
    if(!live || !open)return;
    const timeout=setTimeout(()=>expire(true),Math.max(0,visible.updated+15000-Date.now()));
    return ()=>clearTimeout(timeout);
  },[live,open,visible.updated]);
  useLayoutEffect(()=>{
    const el=dialog.current;
    if(!el || !open)return;
    el.showModal();
    return ()=>el.close();
  },[open]);
  return <>
    <Button icon={<Workflow/>} onClick={()=>show(true)}>{t("Схема запуска","Show run graph")}</Button>
    {open && createPortal(<dialog className="wf wf-run-map" ref={dialog} aria-label={title} onClose={()=>show(false)}>
      <header>
        <strong>{title}</strong>
        <span role="status">{stale ? t("Данные устарели","Stale data") : t("Только просмотр","Read only")}
          {" · "}{new Date(visible.updated).toLocaleTimeString()}</span>
        <button aria-label={t("Закрыть","Close")} onClick={()=>dialog.current?.close()}><X/></button>
      </header>
      <Board graph={display} frame={stale?{...visible,stale:true}:visible} economical={economical}
        readOnly pro previews={{}} selected="" t={t} select={noop} update={noop} connect={noop}
        library={false} setLibrary={noop} add={noop} group={noop} folded={false} setFolded={noop}/>
    </dialog>,document.body)}
  </>;
}
