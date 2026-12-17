import { useId } from "react";
import type { Template } from "./graph";

// Local, illustrative key art for the three recipes. Never an output of a run.
const steps = (n: number) => Array.from({ length: n }, (_, i) => i);
const noise = (i: number) => Math.abs(Math.sin(i * 17.178 + 1) * 812.887) % 1;
function ridge(y: number, h: number, seed: number) {
  return (
    "M-2 245 " +
    steps(121)
      .map((i) => {
        const distance = Math.abs(i / 120 - 0.54);
        const line =
          y -
          h *
            (1.9 * distance +
              0.1 * Math.sin(i / 4 + seed) +
              0.16 * Math.sin(i / 9 + seed) +
              noise(i + seed) * 0.1);
        return "L" + i * 4 + " " + Math.round(line);
      })
      .join("") +
    "V245Z"
  );
}
export function Poster({ kind }: { kind: Template }) {
  const id = useId().replaceAll(":", "_");
  const url = (key: string) => "url(#" + id + key + ")";
  return (
    <svg className="wf-poster" viewBox="0 0 480 240" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      <defs>
        <radialGradient id={id + "sky"} cx=".57" cy=".58" r=".7">
          {(kind === "story"
            ? ["#ffdf95", "#ff7928", "#9f3620", "#2d1f32", "#101622"]
            : kind === "cut"
              ? ["#d4fffe", "#43afbb", "#146587", "#0f294f", "#0b1325"]
              : ["#fdc4bf", "#bc77eb", "#6037a0", "#2e245b", "#141426"]
          ).map((c, i) => (
            <stop key={i} offset={i * 0.25} stopColor={c} />
          ))}
        </radialGradient>
        <linearGradient id={id + "metal"} x1="0" x2=".95" y1=".1" y2=".6">
          {[
            "#251758",
            "#9e68ed",
            "#ffd4d1",
            "#6f42be",
            "#231b55",
            "#7446d9",
            "#fff6ff",
            "#aa63ec",
            "#2b2160",
          ].map((c, i) => (
            <stop key={i} offset={i / 8} stopColor={c} />
          ))}
        </linearGradient>
        <linearGradient id={id + "tape"} x1=".1" x2=".7" y1="0" y2="1">
          <stop stopColor="#0d2942" />
          <stop offset=".45" stopColor="#142336" />
          <stop offset="1" stopColor="#040e1a" />
        </linearGradient>
      </defs>
      <rect width="480" height="240" fill={url("sky")} />
      {steps(85).map((i) => (
        <circle
          key={i}
          cx={noise(i) * 480}
          cy={noise(85 + i) * 222}
          r={noise(8 + i) * 0.94}
          fill="white"
          opacity={noise(i + 3) * 0.65}
        />
      ))}
      {kind === "story" ? (
        <>
          <circle cx="270" cy="112" r="67" fill="#ffb745" opacity=".47" />
          <circle cx="270" cy="112" r="56" fill="#ffe59e" />
          <circle cx="270" cy="112" r="98" stroke="#ffdb9a" strokeOpacity=".35" fill="none" />
          {steps(18).map((i) => (
            <path
              key={i}
              d={"M0 " + (72 + noise(i) * 60) + "l" + (100 + noise(i + 6) * 270) + " -2 -385 -2"}
              fill="#ffba6c"
              opacity=".27"
            />
          ))}
          {["#d95d2e", "#a83f23", "#76302b", "#3e2430", "#191c2b"].map((c, i) => (
            <path key={c} d={ridge(144 + i * 17, 95 + i * 2, i * 11)} fill={c} />
          ))}
          <path d="M253 165q-17 1 4 5t-19 8l-29 5 61 4-36 11 15-2 51-9-67-5 41-9-24-5z" fill="#ffb865" />
          {steps(77).map((i) => {
            const x = i < 40 ? noise(i) * 152 : 345 + noise(i) * 136;
            const y = 236 - Math.abs(x - 240) * 0.35 + noise(41 + i) * 38;
            return (
              <path
                key={i}
                transform={
                  "translate(" +
                  x +
                  " " +
                  y +
                  ") scale(" +
                  ((0.3 + noise(i + 140)) * Math.abs(x - 245)) / 211 +
                  ")"
                }
                d="M0 -63L-6 -38H-4L-11 -24H-6L-14 -7H-2V4H2V-7H14L6 -24H11L4 -38H6Z"
                fill="#101621"
              />
            );
          })}
          <path
            d="M0 211L90 205 106 209 162 198 201 201 223 194 255 196 265 207 243 213 270 222 480 219V240H0Z"
            fill="#10131d"
          />
          <path d="M201 200L223 194 253 196" stroke="#ff9a54" strokeWidth="2" fill="none" />
          <g transform="translate(231 156)" fill="#111522">
            <ellipse cx="0" cy="3" rx="4" ry="5" />
            <path d="M-5 9L0 6 6 8 9 23 7 24 4 15 5 27 7 40H3L0 28 -3 40H-7L-4 23 -6 15 -7 25 -10 24Z" />
            <path fill="#f35b25" d="M5 9L-4 7 -9 11 -23 10 -37 18 -17 13 -7 14Z" />
          </g>
          {[0, 1, 2].map((i) => (
            <path
              key={i}
              transform={"translate(" + (299 + i * 17) + " " + (75 - noise(i) * 23) + ")"}
              stroke="#361d20"
              fill="none"
              strokeWidth="1.5"
              d="M-6 -2Q-1 -2 0 1Q3 -3 7 -4"
            />
          ))}
        </>
      ) : kind === "cut" ? (
        <>
          <g transform="rotate(-13 240 120)">
            {steps(3).map((i) => (
              <g key={i} transform={"translate(" + (i * 181 - 20) + " 43)"}>
                <rect x="-7" y="-19" width="182" height="190" fill="#091727" />
                {steps(10).map((j) => (
                  <g key={j} fill="#65cacc">
                    <rect x={j * 18} y="-13" width="11" height="8" rx="2" />
                    <rect x={j * 18} y="157" width="11" height="8" rx="2" />
                  </g>
                ))}
                <svg width="167" height="151" viewBox="0 0 167 151">
                  <rect width="167" height="151" fill={url("sky")} />
                  <circle cx={66 + i * 20} cy={58 + i * 15} r="37" fill="#99eeec" opacity=".82" />
                  {steps(24).map((k) => (
                    <rect
                      key={k}
                      x={k * 8}
                      width="10"
                      y={38 + noise(k + 36 * i) * 89}
                      height="150"
                      fill={k % 2 ? "#155071" : "#123a5e"}
                    />
                  ))}
                  {steps(14).map((k) => (
                    <rect
                      key={k}
                      x={k * 13}
                      width="16"
                      y={62 + noise(k + 19 * i) * 68}
                      height="150"
                      fill={url("tape")}
                    />
                  ))}
                  {steps(34).map((k) => (
                    <rect
                      key={k}
                      x={noise(k + i) * 167}
                      width="2.6"
                      y={95 + noise(k + 53) * 54}
                      height="2"
                      fill={k % 3 ? "#ff946a" : "#84f1ff"}
                    />
                  ))}
                  <path d="M-20 142Q60 120 200 126" stroke="#a9ffff" fill="none" strokeWidth="2" />
                  <path d="M-20 140Q90 148 200 103" stroke="#ff6738" fill="none" strokeWidth="2" />
                </svg>
              </g>
            ))}
          </g>
          <circle cx="240" cy="120" r="37" fill="#081930bb" stroke="#bafcff" strokeWidth="2" />
          <path d="M233 104 V136 L257 120Z" fill="white" />
        </>
      ) : (
        <>
          {steps(4).map((i) => (
            <circle
              key={i}
              cx="242"
              cy="115"
              r={86 + i * 28}
              fill="none"
              stroke="#bea7ff"
              strokeOpacity=".21"
            />
          ))}
          <g transform="rotate(-26 240 120)">
            {steps(88).map((i) => (
              <ellipse
                key={i}
                cx={240 + 77 * Math.cos((i / 88) * 6.28)}
                cy={120 + 49 * Math.sin((i / 88) * 6.28)}
                rx="51"
                ry="57"
                transform={
                  "rotate(" +
                  i * 4.09 +
                  " " +
                  (240 + 77 * Math.cos((i / 88) * 6.28)) +
                  " " +
                  (120 + 49 * Math.sin((i / 88) * 6.28)) +
                  ")"
                }
                fill={url("metal")}
                stroke="#f4dcff"
                strokeOpacity=".48"
                strokeWidth=".75"
              />
            ))}
          </g>
          {[
            [80, 61, 13],
            [383, 169, 22],
            [381, 45, 7],
            [79, 188, 5],
          ].map(([x, y, r], i) => (
            <circle key={i} cx={x} cy={y} r={r} fill={url("metal")} />
          ))}
        </>
      )}
    </svg>
  );
}
