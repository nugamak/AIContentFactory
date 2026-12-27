import { createModel } from "./model.mjs";
import { clamp, idleClock, length, pose } from "./motion.mjs";

let greeted = false;
function firstVisit() {
  if (greeted) return false;
  greeted = true;
  try {
    if (sessionStorage.getItem("kd.guide.seen")) return false;
    sessionStorage.setItem("kd.guide.seen", "1");
  } catch { /* Storage is optional. */ }
  return true;
}

// The DOM supplies only the existing button and its four local Orbit controls.
// No simulated clicks, job IDs, network, or global pointer tracking.
export function direct(button, canvas, showcase, demo, failed) {
  const orbit = button.closest(".orbit");
  const ctrl = new AbortController();
  const on = (el, name, fn, capture = false) =>
    el.addEventListener(name, fn, {signal: ctrl.signal, capture});
  let model, released = false;
  const resize = new ResizeObserver(() => {
    if (!model || released) return;
    model.resize(button.clientWidth);
    if (paused || angle) model.paint(pose("track", 1), 1, angle);
    else paint(performance.now());
  });
  const now = () => performance.now() / 1000;
  let clock, since, start, last, clip, timeout, raf, angle = 0;
  let x = 0, y = 0, side = 1, focused = false, running = false, paused = false;
  const idle = () => {
    clock = idleClock(showcase);
    since = now();
  };
  function cancel() {
    clearTimeout(timeout);
    cancelAnimationFrame(raf);
    timeout = raf = 0;
  }
  function release() {
    if (released) return;
    released = true;
    cancel();
    ctrl.abort();
    resize.disconnect();
    model?.release();
    model = null;
  }
  function lose() {
    release();
    failed();
  }
  function later() {
    if (focused || running || paused || released || angle || document.hidden) return;
    const due = since + clock.next;
    timeout = setTimeout(() => {
      const t = now();
      const next = clock.choose(t - since);
      if (!next) return later();
      play(next);
    }, Math.max(1, (due - now()) * 1000));
  }
  function paint(ms) {
    if (!model || released || document.hidden) return;
    const t = ms / 1000;
    const elapsed = Math.max(0, t - start);
    const finished = elapsed >= length[clip];
    const dt = last === undefined || finished ? 1 : Math.min(.09, Math.max(0, t - last));
    const state = pose(clip, elapsed, x, y, side);
    try {
      model.paint(state, dt, angle);
    } catch { lose(); return; }
    last = t;
    canvas.dataset.gesture = finished ? "rest" : clip;
    if (finished) {
      cancel();
      later();
    } else if (!raf) raf = requestAnimationFrame(tick);
  }
  function tick(ms) {
    raf = 0;
    if (document.hidden || released) return;
    if (ms / 1000 - last < 1 / 30 - .0005) raf = requestAnimationFrame(tick);
    else paint(ms);
  }
  function play(name, interactive = false) {
    if (!model || released || document.hidden || paused) return;
    if (interactive) idle();
    if (name === "spin" && !showcase) return;
    cancel();
    clip = name;
    start = now();
    if (last == null || start - last >= 1 / 30) paint(performance.now());
    else raf = requestAnimationFrame(tick);
  }
  function task(event) {
    const active = event === "running";
    if (active === running && event === "idle") return;
    running = active;
    x = y = 0;
    play(event === "idle" ? "track" : event, true);
  }
  function neutral() {
    focused = false;
    x = y = 0;
    play("track", true);
  }
  function pause(value) {
    if (paused === value) return;
    paused = value;
    if (!value) return neutral();
    cancel();
    x = y = 0;
    focused = false;
    if (model) model.paint(pose("track", 1), 1, 0);
    canvas.dataset.gesture = "rest";
  }
  function inspect(degrees) {
    if (!demo || !model || paused) return;
    angle = degrees * Math.PI / 180;
    cancel();
    x = y = 0;
    model.paint(pose("track", 1), 1, angle);
    canvas.dataset.gesture = "rest";
    idle();
    later();
  }
  function aim(e) {
    if (angle || running || paused || e.pointerType === "touch" || e.buttons) return;
    const control = e.target.closest("button");
    if (!control || !orbit.contains(control)) return;
    const rect = button.getBoundingClientRect();
    const px = clamp(2 * (e.clientX - rect.left) / rect.width - 1);
    const py = clamp(2 * (e.clientY - rect.top) / rect.height - 1);
    const change = !focused || Math.abs(px - x) + Math.abs(py - y) > .035;
    focused = true;
    x = px; y = py;
    if (control !== button) {
      side = Math.sign(px) || 1;
      if (e.type === "pointerover") play("point", true);
    } else if (change) play("track", true);
  }
  on(orbit, "pointerover", aim);
  on(orbit, "pointermove", aim);
  on(orbit, "pointerleave", () => { if (focused) neutral(); });
  on(orbit, "pointercancel", neutral);
  on(orbit, "focusout", neutral);
  on(orbit, "focusin", e => {
    if (!e.target.matches("button:focus-visible") || angle || running) return;
    focused = true;
    side = e.target.getBoundingClientRect().left < button.getBoundingClientRect().left ? -1 : 1;
    play(e.target === button ? "track" : "point", true);
  });
  on(orbit, "pointerdown", e => {
    if (!e.target.closest("button")) return;
    side = e.clientX < button.getBoundingClientRect().left ? -1 : 1;
    play("press", true);
  });
  on(canvas, "webglcontextlost", lose);
  function mount() {
    if (released) return;
    try {
      model = createModel(canvas, mark, showcase);
      model.resize(button.clientWidth);
      resize.observe(button);
      idle();
      if (paused) model.paint(pose("track", 1), 1, 0);
      else if (running) play("running");
      else play(firstVisit() ? "intro" : "idle");
    } catch { lose(); }
  }
  const mark = button.querySelector(".kd-mark");
  if (mark.complete && mark.naturalWidth) mount();
  else if (mark.complete) lose();
  else {
    on(mark, "load", mount);
    on(mark, "error", lose);
  }
  return {
    release, task, pause, inspect,
    replay(name) {
      if (!demo || !Object.hasOwn(length, name)) return;
      angle = x = y = 0;
      side = 1;
      play(name, true);
    },
  };
}

export function watchWork(button, host, pause) {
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
