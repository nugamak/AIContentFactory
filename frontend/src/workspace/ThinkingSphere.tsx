import { useEffect, useId, useRef } from "react";

type Props = {
  state: "idle" | "library" | "library-error" | "reading" | "draft" | "saving" | "saved" | "error";
  label: string;
};

// Project a Fibonacci sphere once. Typing in the composer reuses these dots.
const dots = Array.from({ length: 136 }, (_, i) => {
  const y = 1 - (2 * i + 1) / 136;
  const radius = Math.sqrt(1 - y * y);
  const x = radius * Math.cos(i * 2.399963);
  const z = radius * Math.sin(i * 2.399963);
  return z > -.15 ? <circle key={i} cx={16 + 13.7*x} cy={16 + 13.7*y}
    r={.57 + .64*z} opacity={.42 + .58*z}/> : null;
});

export function ThinkingSphere({ state, label }: Props) {
  const id = useId();
  const host = useRef<HTMLSpanElement>(null);
  const light = useRef<SVGLinearGradientElement>(null);
  const globe = useRef<SVGGElement>(null);
  const pending = state === "library" || state === "reading" || state === "saving";
  const error = state === "error" || state === "library-error";

  useEffect(() => {
    const root = host.current, beam = light.current, group = globe.current;
    if (!pending || !root || !beam || !group || typeof IntersectionObserver === "undefined") return;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
    let visible = false, disposed = false, frame = 0, last = 0, phase = 0;
    const stop = () => {
      cancelAnimationFrame(frame);
      frame = last = 0;
      root.dataset.motion = "still";
      group.removeAttribute("transform");
      beam.removeAttribute("gradientTransform");
    };
    const tick = (time: number) => {
      frame = 0;
      if (disposed) return;
      // Edge may expose a changed preference before dispatching its change event.
      if (!visible || document.hidden || reduced.matches) return stop();
      if (!last || time - last >= 1000 / 30 - 1) {
        if (last) phase += Math.min(65, time - last) / 1000;
        last = time;
        group.setAttribute("transform", "rotate(" + (phase * 28 % 360).toFixed(2) + " 16 16)");
        beam.setAttribute("gradientTransform", "translate(0 " + (12 * Math.sin(phase * 3)).toFixed(2) + ")");
      }
      frame = requestAnimationFrame(tick);
    };
    const sync = () => {
      if (disposed) return;
      if (!visible || document.hidden || reduced.matches) return stop();
      if (!frame) {
        root.dataset.motion = "active";
        frame = requestAnimationFrame(tick);
      }
    };
    // The workspace keeps the form mounted under a hidden tab to preserve edits.
    const observer = new IntersectionObserver(entries => {
      const current = entries.at(-1);
      visible = !!current?.isIntersecting && current.intersectionRatio > 0;
      sync();
    }, { threshold: [0, .001] });
    observer.observe(root);
    document.addEventListener("visibilitychange", sync);
    reduced.addEventListener("change", sync);
    return () => {
      disposed = true;
      observer.disconnect();
      document.removeEventListener("visibilitychange", sync);
      reduced.removeEventListener("change", sync);
      stop();
    };
  }, [pending]);

  return <span ref={host} className="agent-progress" role="status" aria-atomic="true"
    data-kd-thinking={state} data-motion="still">
    <svg aria-hidden="true" focusable="false" viewBox="0 0 32 32">
      <defs>
        <linearGradient id={id} ref={light} gradientUnits="userSpaceOnUse" x1="13" y1="0" x2="19" y2="32">
          <stop stopColor="#ff5800"/>
          <stop offset=".35" stopColor="#ff863b"/>
          <stop offset=".52" stopColor="#ffdfbb"/>
          <stop offset=".70" stopColor="#ff7829"/>
          <stop offset="1" stopColor="#ff5800"/>
        </linearGradient>
      </defs>
      <circle cx="16" cy="16" r="15" fill="#11131b" stroke="#424451" strokeWidth=".7"/>
      {error || state === "saved" ?
        <path d={error ? "M16 9v8m0 5v.1" : "M9 16l5 5 9-10"} stroke={error ? "currentColor" : "#ff924f"}
          fill="none" strokeLinecap="round" strokeLinejoin="round" strokeWidth="2.6"/> :
        <g ref={globe} fill={"url(#"+id+")"}>{dots}</g>}
    </svg>
    <span>{label}</span>
  </span>;
}
