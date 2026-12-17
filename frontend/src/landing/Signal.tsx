import { memo, useEffect, useRef, useState, type PointerEvent } from "react";
import { ScanLine } from "lucide-react";
import type { Copy } from "./copy";

// Static vector scenery for the empty hero slot. Only the local reveal follows the pointer.
function sequence(seed: number) {
  return () => {
    seed = (1664525 * seed + 1013904223) >>> 0;
    return seed / 4294967296;
  };
}

function ridge(index: number) {
  const rand = sequence(221 + index);
  let y = 0;
  let outline = "";
  let facets = "";
  let edge = "";
  for (let x = -6; x <= 1286; x += 2) {
    const distance = Math.abs(x - 656);
    const slope = Math.min(1, distance / 430);
    const hills = Math.sin(.026 * x + index * 6.62) * 35 + Math.sin(.051 * x + index * 2.45) * 20;
    const jag = Math.sin(.155 * x + index) * 6 + Math.sin(.58 * x) * 3 + rand() * 9;
    const h = Math.round(526 + index * 56 - slope * (180 + index * 8) + (hills + jag) * (.22 + slope));
    outline += `${x},${h} `;
    if (x > 0 && (h - y) * (650 - x) > 0 && rand() > .22) {
      const dir = x < 650 ? 1 : -1;
      const length = Math.round((10 + rand() * 100) * (slope + .25));
      facets += `M${x} ${y}l${dir * Math.round(length * .39)} ${length}l${-dir * Math.round(length * .32)} -${Math.round(length * .58)}Z`;
      edge += `M${x - 3} ${y}L${x} ${h}`;
    }
    y = h;
  }
  return { outline, facets, edge };
}

const ridges = [0, 1, 2, 3].map(ridge);
const strands = Array.from({ length: 44 }, (_, i) => {
  const z = i / 43;
  return `M-60 ${700 + z * 340} C240 ${940 - z * 540} 420 ${530 + z * 390} 656 ${683 + z * 32} S1020 ${660 - z * 520} 1380 ${100 + z * 240}`;
});

function dust() {
  const random = sequence(731);
  return [1, 1.8, 3].map((size, k) => {
    let path = "";
    for (let i = 0; i < 520 / size ** 2; i++) {
      const x = Math.round(1280 * random());
      const y = Math.round(980 * random());
      path += `M${x} ${y}l${size} -${k}`;
    }
    return <path key={size} d={path} stroke={k ? "#ff955b" : "#f7decd"} strokeWidth={size * .72} opacity={.45 + k * .16} />;
  });
}

const sky = dust();
const marks = Array.from({ length: 81 }, (_, i) => `M864 ${155 + i * 8}h${i % 10 === 0 ? 13 : 4}`).join("");
const shot = { x: 461, y: 138, width: 378, height: 672, rx: 12 };

const Scenery = memo(function Scenery() {
  return <svg className="ms-scene" viewBox="0 0 1280 1000" fill="none" aria-hidden="true">
    <defs>
      <radialGradient id="ms-air" cx="52%" cy="53%" r="52%">
        <stop stopColor="#ffba6c" /><stop offset=".23" stopColor="#fb5610" />
        <stop offset=".44" stopColor="#853016" /><stop offset=".75" stopColor="#2b1d21" />
        <stop offset="1" stopColor="#11131b" stopOpacity="0" />
      </radialGradient>
      <radialGradient id="ms-orbit" cx="50%" cy="56%">
        <stop offset=".26" stopColor="#16161a" /><stop offset=".82" stopColor="#141317" />
        <stop offset=".942" stopColor="#241618" /><stop offset=".99" stopColor="#97300e" />
        <stop offset="1" stopColor="#ff812c" />
      </radialGradient>
      <radialGradient id="ms-halo">
        <stop offset=".48" stopColor="#ff9a37" /><stop offset=".5" stopColor="#ff6906" />
        <stop offset=".56" stopColor="#ff4400" stopOpacity=".84" />
        <stop offset=".71" stopColor="#fa4d00" stopOpacity=".27" />
        <stop offset="1" stopColor="#e63400" stopOpacity="0" />
      </radialGradient>
      <radialGradient id="ms-flare">
        <stop stopColor="#fff5c3" /><stop offset=".2" stopColor="#ffbd58" />
        <stop offset="1" stopColor="#ff5800" stopOpacity="0" />
      </radialGradient>
      <linearGradient id="ms-rim" x1="0" y1="0" x2="1" y2="1">
        <stop stopColor="#ffc298" /><stop offset=".21" stopColor="#ff5c06" /><stop offset=".47" stopColor="#f87936" stopOpacity=".24" />
        <stop offset=".79" stopColor="#ff5700" /><stop offset="1" stopColor="#fff2c4" />
      </linearGradient>
      <linearGradient id="ms-thread">
        <stop stopColor="#ff5800" stopOpacity="0" /><stop offset=".2" stopColor="#ff5800" />
        <stop offset=".49" stopColor="#ffbb70" /><stop offset=".62" stopColor="#ff5800" />
        <stop offset=".8" stopColor="#ff7814" /><stop offset="1" stopColor="#ff4100" stopOpacity=".12" />
      </linearGradient>
      <linearGradient id="ms-night" x1="0" y1="0" x2="0" y2="1">
        <stop stopColor="#0d0e17" stopOpacity="0" /><stop offset="1" stopColor="#0d0e17" />
      </linearGradient>
      <linearGradient id="ms-sheen" x1="0" y1="0" x2="1" y2=".2">
        <stop stopColor="#ffe3c3" stopOpacity=".12" /><stop offset=".18" stopColor="#ffc582" stopOpacity="0" />
        <stop offset=".91" stopColor="#ff6700" stopOpacity="0" /><stop offset="1" stopColor="#ff6700" stopOpacity=".12" />
      </linearGradient>
      <clipPath id="ms-gate"><rect {...shot} /></clipPath>
      <pattern id="ms-grid" width="36" height="36" patternUnits="userSpaceOnUse">
        <path stroke="#ff9d67" opacity=".17" d="M36 0H0V36" />
      </pattern>
      <g id="ms-land">
        <ellipse cx="650" cy="480" rx="632" ry="426" fill="url(#ms-air)" />
        <circle cx="650" cy="407" r="284" fill="url(#ms-halo)" />
        <circle cx="650" cy="407" r="142" fill="url(#ms-orbit)" stroke="#ffdda0" strokeWidth="2" />
        <path d="M536 323A142 142 0 0 1 775 341" stroke="#fff4d1" strokeWidth="3" />
        <ellipse cx="650" cy="514" rx="167" ry="66" fill="url(#ms-flare)" />
        <ellipse cx="773" cy="337" rx="48" ry="40" fill="url(#ms-flare)" />
        <path d="M490 338H971M60 537H1280" stroke="url(#ms-thread)" opacity=".55" />
        {ridges.map(({ outline, facets, edge }, i) => <g key={i}>
          <polygon points={outline + "1286,1000 -6,1000"} fill={["#a93c16", "#62251a", "#311d20", "#19171d"][i]} />
          <path d={facets} fill="#ff8236" opacity={.28 - i * .06} />
          <path d={edge} stroke="#ffad6e" opacity=".52" />
          <rect y={495 + i * 62} width="1280" height="260" fill="url(#ms-night)" />
        </g>)}
      </g>
    </defs>
    <use href="#ms-land" opacity=".63" />
    <g stroke="#ffaf73" opacity=".23">
      <circle cx="650" cy="407" r="283" strokeDasharray="1 9" />
      <circle cx="650" cy="407" r="298" strokeDasharray="262 105 36 114" />
      <path d="M650 49V944M229 407H1124" strokeDasharray="2 7" />
      <path d="M393 210L454 175V775L393 739ZM907 210L846 175V775L907 739Z" />
    </g>
    <g clipPath="url(#ms-gate)">
      <rect {...shot} fill="#101219" />
      <use href="#ms-land" />
      <rect {...shot} fill="url(#ms-sheen)" />
      <g className="ms-plan">
        <rect {...shot} fill="#171922" />
        <rect {...shot} fill="url(#ms-grid)" />
        <circle cx="650" cy="407" r="142" stroke="#ff974d" strokeWidth="2" />
        <path d="M461 407H839M650 138V810" stroke="#ffc49b" strokeDasharray="5 6" />
        {ridges.map(({outline}, i) => <polyline key={i} points={outline} stroke="#ff854c" />)}
      </g>
    </g>
    <rect {...shot} stroke="url(#ms-rim)" strokeWidth="1.5" />
    <path d="M450 164V128h36m328 0h36v36m0 620v36h-36m-328 0h-36v-36" stroke="#ffb57d" strokeWidth="2" />
    <path d={marks} stroke="#ffb583" opacity=".47" />
    <path d="M478 200h18m-9 -9v18m310 -9h18m-9 -9v18M640 157h20" stroke="#f8d7bd" />
    <g stroke="url(#ms-thread)">
      {strands.map((d, i) => <path key={i} d={d} strokeWidth={i % 11 ? .9 : 2.25}
        opacity={i % 11 ? .22 + (i % 7) * .06 : .91} />)}
      {strands.filter((_, i) => i % 11 === 0).map(d => <path key={d} d={d} strokeWidth="15" opacity=".07" />)}
    </g>
    <ellipse cx="655" cy="701" rx="116" ry="33" fill="url(#ms-flare)" opacity=".74" />
    <g>{sky}</g>
  </svg>;
});

export function Signal({ text }: { text: Copy["hero"] }) {
  const [lines, setLines] = useState(false);
  const frame = useRef(0);
  const point = useRef({ x: 0, y: 0 });
  useEffect(() => () => cancelAnimationFrame(frame.current), []);
  function trace(event: PointerEvent<HTMLButtonElement>) {
    if (event.pointerType === "touch" || lines || document.hidden || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const node = event.currentTarget;
    point.current = { x: event.clientX, y: event.clientY };
    if (frame.current) return;
    frame.current = requestAnimationFrame(() => {
      frame.current = 0;
      const box = node.getBoundingClientRect();
      if (!box.width || !box.height) return;
      const x = shot.x + (point.current.x - box.left) * shot.width / box.width;
      const y = shot.y + (point.current.y - box.top) * shot.height / box.height;
      node.parentElement?.querySelector<SVGGElement>(".ms-plan")?.style.setProperty("--lens", `${x}px ${y}px`);
    });
  }
  return <div className="ms-art">
    <button type="button" className="ms-expose" aria-pressed={lines} onPointerMove={trace}
      onClick={() => setLines(!lines)}>
      <span><ScanLine aria-hidden size={16} />{lines ? text.full : text.outline}</span>
    </button>
    <Scenery />
  </div>;
}
