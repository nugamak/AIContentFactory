import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useStudio } from "../context";
import { direct } from "./director.mjs";
import "./living.css";

export const living = true;
const actions = [
  ["intro","Появление","Entrance"], ["idle","Парение","Hover"],
  ["blink","Моргание","Blink"], ["double","Двойное моргание","Double blink"],
  ["wink","Подмигнуть","Wink"], ["look","Осмотреться","Look around"],
  ["wave","Помахать","Wave"], ["spin","Оборот 360°","Full turn"],
  ["point","Указать","Point"], ["press","Нажать","Press"],
  ["running","Работа","Working"], ["done","Готово","Success"], ["error","Ошибка","Error"],
];

function watchWork(button, host, pause) {
  const controller = new AbortController();
  const on = (el, event, fn) => el.addEventListener(event, fn, {capture:true, signal:controller.signal});
  let dragging = false;
  function refresh() {
    const field = document.activeElement;
    const editing = field && !host?.contains(field) &&
      field.matches("textarea,input,select,[contenteditable=true],[role=textbox]");
    const playing = Array.from(document.querySelectorAll("video,audio")).some(v => !v.paused && !v.ended);
    pause(Boolean(dragging || editing || playing || document.querySelector(
      'dialog[open],[aria-modal=true],[role=alert]:not(:empty),.react-flow__node.dragging'
    )));
  }
  on(document, "pointerdown", e => {
    dragging = !button.closest(".orbit").contains(e.target) && !host?.contains(e.target);
    refresh();
  });
  const end = () => { dragging = false; refresh(); };
  for (const event of ["pointerup","pointercancel","dragend"]) on(window, event, end);
  // A control losing focus during pointerdown must not end the drag.
  window.addEventListener("blur", end, {signal: controller.signal});
  for (const event of ["focusin","focusout","play","pause","ended","emptied"]) on(document, event, refresh);
  const changes = new MutationObserver(refresh);
  changes.observe(document.getElementById("root"), {childList:true, subtree:true, attributes:true,
    attributeFilter:["open","aria-modal","role"]});
  refresh();
  return () => { changes.disconnect(); controller.abort(); };
}

export function Living({ target, demo, quiet, event }) {
  const { t } = useStudio();
  const [mode, choose] = useState("auto");
  const [view, turn] = useState(0);
  const [failure, fail] = useState(false);
  const [busy, simulate] = useState(false);
  const [large, expand] = useState(false);
  const [host, setHost] = useState(null);
  const [clip, setClip] = useState("intro");
  const actor = useRef(null);
  const stage = useRef(null);
  const off = mode === "off";
  const active = (!demo || !!host) && !off && !quiet && !failure && !busy && (mode === "auto" || mode === "showcase");
  useEffect(() => {
    const button = target.current;
    button.dataset.large = String(large);
    return () => delete button.dataset.large;
  }, [large, target]);

  useEffect(() => {
    if (!demo) return;
    const panel = document.createElement("section");
    panel.className = "kd-lab";
    target.current.closest(".welcome").after(panel);
    setHost(panel);
    return () => panel.remove();
  }, [demo, target]);

  useEffect(() => {
    const button = target.current;
    button.dataset.guide = off ? "off" : active ? "live" : "svg";
    if (!active) {
      turn(0);
      return () => delete button.dataset.guide;
    }
    const a = direct(button, stage.current, mode === "showcase", demo, () => fail(true));
    actor.current = a;
    const stop = watchWork(button, host, a.pause);
    return () => {
      stop();
      a.release();
      actor.current = null;
      delete button.dataset.guide;
    };
  }, [active, target, mode, demo, host]);
  useEffect(() => { actor.current?.task(event); }, [event,active,mode,host]);
  useEffect(() => { if (view) actor.current?.inspect(view); }, [mode,view]);

  const status = off ? "Copilot" : failure ? t("WebGL недоступен · SVG","WebGL unavailable · SVG")
    : busy ? t("GPU занята · SVG","GPU busy · SVG") : active ? "3D" : "SVG";
  return <>
    {active && <canvas key={mode} ref={stage} className="kd-stage" aria-hidden="true"/>}
    {off && <span className="kd-off" aria-hidden="true">AI</span>}
    {/* React events from a portal would otherwise reach the Copilot button. */}
    {demo && host && createPortal(<div className="kd-switches" onClick={e=>e.stopPropagation()}>
      <strong>DEMO <span aria-live="polite">{status}</span></strong>
      <label>{t("Режим","Mode")}
        <select value={mode} onChange={e=>{
          choose(e.target.value);
          if (e.target.value !== "showcase" && clip === "spin") setClip("idle");
        }}>
          <option value="auto">Auto · Balanced</option>
          <option value="showcase">Showcase</option>
          <option value="economy">Economy · SVG</option>
          <option value="reduced">Reduced motion</option>
          <option value="off">Off</option>
        </select>
      </label>
      <label>{t("Жест","Gesture")}
        <select disabled={!active} value={clip} onChange={e=>setClip(e.target.value)}>
          {actions.map(([key,ru,en])=><option key={key} value={key}
            disabled={key==="spin" && mode!=="showcase"}>{t(ru,en)}{key==="spin"?" · Showcase":""}</option>)}
        </select>
      </label>
      <button type="button" disabled={!active} onClick={()=>{
        turn(0); actor.current?.replay(clip);
      }}>{t("Показать","Play")}</button>
      <label>{t("Ракурс","View")}
        <select disabled={!active} value={view} onChange={e=>{
          const degrees = Number(e.target.value);
          turn(degrees);
          if (!degrees) actor.current?.inspect(0);
        }}>
          <option value="0">{t("Спереди","Front")}</option>
          <option value="45">¾</option>
          <option value="90">{t("Сбоку","Side")}</option>
          <option value="180">{t("Сзади","Rear")}</option>
        </select>
      </label>
      <button type="button" aria-pressed={large}
        onClick={()=>expand(!large)}>{t("Крупно","Enlarge")}</button>
      <button type="button" aria-pressed={busy} onClick={()=>simulate(!busy)}>
        {t("Тест занятости GPU","Simulate busy GPU")}
      </button>
    </div>,host)}
  </>;
}
