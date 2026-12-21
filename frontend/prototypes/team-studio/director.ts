// UI study. No model transport, job, credentials or side effects.
import { shot, type Shot, type Plan, type Pointer, type Language } from "../../src/creative/types.ts";
import type { Text } from "./graph.ts";

// This is the complete text output accepted by QwenProposal. Keep all other
// controls on the Factory side. An original script is never a prompt buffer.
export type Lines = Pick<Shot, "scene" | "action" | "dialogue">;
export type Three<T> = [T, T, T];
export type Approach = "story" | "show";
export const cameras = ["camera.static", "camera.dolly_in", "camera.slider_right"] as const;
export type Scene = Lines & {
  id: string;
  frame: string;
  camera: (typeof cameras)[number];
  motion: string;
  end: string;
  sound: string;
  cut: string;
  pronunciation: string;
};
export type Brief = { idea: string; source: string; goal: string; language: Language; approach: Approach };
export type Direction = {
  schema: "director-study/1";
  brief: Brief;
  actor: string;
  object: string;
  anchor: string;
  light: string;
  shots: Three<Scene>;
};
const uuid = /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
const sensitive =
  /(api[-_ ]?key|sk-[a-zA-Z0-9]{10}|password\s*[=:]|секретный ключ|https?:\/\/|[\u0000-\u0008])/i;
function exact(value: unknown, keys: string[]): boolean {
  return (
    !!value &&
    typeof value === "object" &&
    !Array.isArray(value) &&
    Object.keys(value).length === keys.length &&
    keys.every((k) => Object.hasOwn(value, k))
  );
}
const short = (v: unknown) =>
  typeof v === "string" && !!v.trim() && v.length <= 100 && !/[\r\n]/.test(v) && !sensitive.test(v);
const fields = ["scene", "action", "dialogue", "frame", "motion", "end", "sound", "cut"] as const;
export function isDirection(input: unknown): input is Direction {
  const p = input as Direction;
  if (
    !exact(p, ["schema", "brief", "actor", "object", "anchor", "light", "shots"]) ||
    p.schema !== "director-study/1" ||
    !exact(p.brief, ["idea", "goal", "source", "language", "approach"])
  )
    return false;
  const b = p.brief;
  return (
    [p.actor, p.object, p.anchor, p.light, b.goal, b.idea].every(short) &&
    ["ru", "en"].includes(b.language) &&
    ["story", "show"].includes(b.approach) &&
    typeof b.source === "string" &&
    b.source.length <= 1200 &&
    !sensitive.test(b.source) &&
    Array.isArray(p.shots) &&
    p.shots.length === 3 &&
    p.shots.every(
      (x) =>
        exact(x, ["id", "camera", "pronunciation", ...fields]) &&
        typeof x.id === "string" &&
        uuid.test(x.id) &&
        cameras.includes(x.camera) &&
        fields.every((k) => short(x[k])) &&
        x.dialogue.trim().split(/\s+/).length <= 12 &&
        typeof x.pronunciation === "string" &&
        (x.pronunciation === "" || short(x.pronunciation)) &&
        x.scene === p.shots[0]?.scene,
    ) &&
    new Set(p.shots.map((v) => v.id)).size === 3
  );
}

export const example = (lang: Language): Brief =>
  lang === "ru"
    ? {
        idea: "Мира освещает верстак и находит крошечную шестерёнку",
        goal: "Показать, как меняется видимость детали при повороте лампы",
        source: "В полумраке ничего не видно.\nНаправлю свет на верстак.\nВот она, моя шестерёнка!",
        language: lang,
        approach: "show",
      }
    : {
        idea: "Mira lights her workbench and finds a tiny gear",
        goal: "Show how angling a lamp reveals a missing part",
        source: "It's too dark to see.\nI'll point the light at the bench.\nThere's my missing gear!",
        language: lang,
        approach: "show",
      };

export function suggest(idea: string): Approach {
  return /покаж|показать|как |продукт|ламп|освещ|обзор|демонстр|demo|show|how |product|lights/i.test(idea)
    ? "show"
    : "story";
}
// Editor scaffolding only. Only an explicit sample fills in Mira's story.
export function storyboard(brief: Brief): Direction {
  const t: Text = (ru, en) => (brief.language === "ru" ? ru : en);
  const sample = brief.idea === example(brief.language).idea;
  const demo = brief.approach === "show";
  const place = sample ? t("Мастерская Миры", "Mira’s workshop") : t("Основная локация", "Main location");
  const source = brief.source
    .split(/\r?\n/)
    .map((x) => x.trim())
    .filter(Boolean);
  const lines = source.length === 3 ? source : [];
  function scene(
    index: number,
    frame: string,
    camera: Scene["camera"],
    action: string,
    motion: string,
    end: string,
    sound: string,
    cut: string,
  ): Scene {
    return {
      id: crypto.randomUUID(),
      scene: place,
      frame,
      camera,
      action,
      motion,
      end,
      sound,
      cut,
      pronunciation: "",
      dialogue: lines[index] ?? "",
    };
  }
  return {
    schema: "director-study/1",
    brief: { ...brief },
    actor: sample ? t("Мира · рыжая коса, синий фартук", "Mira · auburn braid, blue apron") : "",
    object: sample ? t("Латунная шестерёнка", "Brass gear") : "",
    anchor: sample ? t("Тиски у правого края верстака", "Vise on the right edge of the bench") : "",
    light: sample ? t("Настольная лампа", "Desk lamp") : "",
    shots: [
      scene(
        0,
        demo
          ? t("Средний план, предмет в тени", "Medium shot, object in shadow")
          : t("Общий план, герой слева", "Wide shot, subject on the left"),
        "camera.static",
        sample
          ? t("Мира ищет шестерёнку в полумраке верстака", "Mira searches for the gear on the dim bench")
          : "",
        t("Взгляд опускается к предмету", "Eyes move down to the object"),
        sample ? t("Рука Миры на выключателе лампы", "Mira’s hand on the lamp switch") : "",
        t("Тихий фон комнаты", "Room tone"),
        t("Склейка по движению руки", "Cut on the hand movement"),
      ),
      scene(
        1,
        demo
          ? t("Крупный план, рука и пятно света", "Close-up on hand and pool of light")
          : t("Средний план на уровне глаз", "Eye-level medium shot"),
        "camera.dolly_in",
        sample
          ? t(
              "Мира включает лампу и поворачивает плафон. Луч проходит по верстаку",
              "Mira switches on the lamp and turns the shade. Light sweeps the bench",
            )
          : "",
        sample
          ? t("Свет идёт слева направо", "Light moves from left to right")
          : t("Движение слева направо", "Motion from left to right"),
        sample ? t("Свет падает на шестерёнку у тисков", "The gear beside the vise is lit") : "",
        sample ? t("Щелчок выключателя", "Switch click") : t("Звук действия", "Action sound"),
        t("Склейка в точке остановки", "Cut when motion settles"),
      ),
      scene(
        2,
        demo
          ? t("Деталь в центре кадра", "Detail in the center")
          : t("Крупный план реакции", "Tight reaction shot"),
        "camera.static",
        sample
          ? t("Мира поднимает блестящую шестерёнку в луче лампы", "Mira lifts the gleaming gear in the light")
          : "",
        t("Остановить движение до последнего слова", "Settle before the last word"),
        sample ? t("Шестерёнка видна на ладони", "The gear is visible in her palm") : "",
        t("Голос на фоне тишины", "Voice over silence"),
        t("Оставить паузу после реплики", "Hold after the line"),
      ),
    ],
  };
}

export const cameraName = (id: Scene["camera"], t: Text) =>
  id === "camera.static"
    ? t("Статика", "Locked off")
    : id === "camera.dolly_in"
      ? t("Плавный наезд", "Dolly in")
      : t("Слайдер вправо", "Slide right");

// A visual preview for people. Only the existing compiler owns provider output.
export function visual(p: Direction, i: number) {
  const x = p.shots[i]!;
  const t: Text = (ru, en) => (p.brief.language === "ru" ? ru : en);
  return [
    x.scene,
    p.actor,
    p.object,
    x.frame,
    cameraName(x.camera, t),
    p.light,
    t("Свет слева", "Light from the left"),
    p.anchor,
    i ? p.shots[i - 1]!.end : null,
    x.action,
    x.motion,
    x.end,
    "9:16 · 5 s",
  ]
    .filter(Boolean)
    .join(" · ");
}

// Testable projection to Creative Library. Requires the real, separately
// resolved character version. No network request or implicit adapter choice.
export function project(p: Direction, character: Pointer): Plan {
  if (
    !isDirection(p) ||
    !uuid.test(character.id) ||
    !Number.isSafeInteger(character.version) ||
    character.version < 1
  )
    throw Error("Invalid director input");
  return {
    name: p.brief.idea,
    goal: p.brief.goal,
    language: p.brief.language,
    ratio: "9:16",
    resolution: "720p",
    character: { id: character.id, version: character.version },
    second_character: null,
    workflow: null,
    profile: "structured_previs",
    music: "unspecified",
    captions: "include",
    director: { enabled: true, strength: "standard", disabled: [] },
    shots: p.shots.map((x, i) => ({
      ...shot(x.scene, x.action),
      scene_id: x.id,
      duration: 5,
      dialogue: x.dialogue,
      camera: x.camera,
      light: "light.three_point",
      start_pose: p.shots[i - 1]?.end ?? "",
      end_state: x.end,
      target: p.object,
      preservation: [p.actor, p.object].join(" · "),
      spatial_position: x.frame,
      easing: x.motion,
      director: {
        continues_scene: i > 0,
        axis: "left",
        focal_subject: x.frame,
        light_source: p.light,
        light_side: "left",
        world_anchor: p.anchor,
        animate_performance: true,
        hold_after_line: i === 2,
      },
    })),
  };
}
