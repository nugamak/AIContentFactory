// Seconds, radians. One lane for one-shot gestures. No queue of missed beats.
export const length = {
  intro: 3.65, idle: 2.45, blink: .62, double: .88, wink: 1.32,
  look: 2.9, wave: 2.86, spin: 3.2, point: 1.38, press: .7,
  running: 1.4, done: 1.08, error: 1.4, track: .65,
};
const candidates = {
  wink: [20, 45, 3], look: [16, 36, 4], wave: [50, 100, 2], spin: [120, 240, 1],
};

export function idleClock(showcase, random = Math.random) {
  const keys = Object.keys(candidates).filter(k => showcase || k !== "spin");
  const gap = ([min, max]) => min + random() * (max - min);
  const due = Object.fromEntries(keys.map(k => [k, gap(candidates[k])]));
  let last, next = gap([3, 7]), free = 0;
  return {
    get next() { return next; },
    choose(t) {
      if (t < next) return;
      next = t + gap([3, 7]);
      const pool = keys.filter(k => k !== last && t >= due[k] && t >= free);
      if (!pool.length) return random() < .14 ? "double" : "blink";
      const weight = k => candidates[k][2];
      let pick = random() * pool.reduce((sum, k) => sum + weight(k), 0);
      last = pool.find(k => (pick -= weight(k)) < 0) ?? pool.at(-1);
      due[last] = t + gap(candidates[last]);
      free = t + 12;
      return last;
    },
  };
}

const tau = 2 * Math.PI;
const ease = t => t <= 0 ? 0 : t >= 1 ? 1 : t * t * (3 - 2 * t);
const ramp = (t, a, b) => ease((t - a) / (b - a));
const beat = (t, a, b, c, d) => ramp(t, a, b) - ramp(t, c, d);
export const clamp = x => Math.max(-1, Math.min(1, x));

// Absolute targets, not cumulative rotations. Eye shutters alone may change size.
export function pose(clip, t, x = 0, y = 0, side = 1) {
  const p = { x, y, tilt: 0, turn: 0, lift: 0, left: 1, right: 1,
    wave: 0, wrist: 0, point: 0, press: 0, nod: 0, side };
  const b = (a, c, d, e) => beat(t, a, c, d, e);
  if (clip === "intro" || clip === "wave") {
    const s = clip === "intro" ? t - .8 : t;
    if (clip === "intro") {
      p.lift = -.2 * (1 - ramp(t, 0, .66)) + .065 * b(.16, .6, .61, 1.2);
      p.turn = -.95 * (1 - ramp(t, .08, .95)) + .075 * b(.48, .93, .95, 1.32);
      p.left = p.right = .06 + .94 * ramp(t, .32, .62);
    }
    p.wave = beat(s, .16, .87, 2.02, 2.7);
    p.wrist = beat(s, .77, 1.04, 1.88, 2.21) * Math.sin((s - .78) * tau * 1.9);
    p.tilt = -.072 * p.wave;
    p.x = -.35 * p.wave;
  } else if (clip === "spin") {
    p.x = -.6 * b(0, .2, .28, .5) + .75 * b(.29, .55, 1.94, 2.36);
    p.turn = -.21 * b(0, .36, .37, .88) + tau * ramp(t, .4, 2.65) + .09 * b(2.2, 2.65, 2.7, 3);
    p.lift = .084 * b(.35, 1.35, 1.64, 2.64);
  } else if (clip === "wink") {
    p.left = 1 - .955 * b(.24, .38, .6, .82);
    p.tilt = -.13 * b(.06, .4, .58, 1.06);
  } else if (clip === "look") {
    p.x = -.94 * b(.05, .26, .94, 1.26) + .88 * b(1.05, 1.31, 2, 2.38);
    p.y = -.54 * b(.14, .54, .91, 1.27);
    p.tilt = .064 * p.x;
  } else if (clip === "point" || clip === "press") {
    const press = clip === "press";
    p.point = press ? b(0, .14, .23, .55) : b(.06, .47, .77, 1.16);
    p.press = press ? b(.07, .19, .23, .36) : 0;
    p.x = side * p.point;
  } else if (clip === "done") {
    p.nod = .26 * b(.1, .32, .36, .62) - .08 * b(.42, .62, .66, .91);
    p.left = p.right = 1 - .5 * b(.16, .3, .32, .49);
  } else if (clip === "error" || clip === "running") {
    p.tilt = (clip === "error" ? -.06 : .04) * b(0, .32, .8, 1.17);
    p.y = .54 * b(0, .27, .7, 1.2);
  } else if (clip === "blink" || clip === "double") {
    p.lift = .012 * b(0, .23, .27, .61);
    const close = s => beat(s, .06, .158, .206, .344);
    p.left = p.right = 1 - .96 * (close(t) + (clip === "double" ? close(t - .326) : 0));
  } else if (clip === "idle") {
    p.lift = .037 * b(0, 1.03, 1.14, 2.24);
    p.x = .18 * b(.75, 1.08, 1.42, 1.86);
  }
  return p;
}

// Follow the nearest orientation even when a task interrupts a turn at the rear.
export function follow(angle, target, dt, response) {
  const delta = target - angle;
  return angle + Math.atan2(Math.sin(delta), Math.cos(delta)) * (1 - Math.exp(-response * dt));
}
