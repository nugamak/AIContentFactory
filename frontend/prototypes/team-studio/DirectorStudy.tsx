import { useLayoutEffect, useRef, useState } from "react";
import { ArrowLeft, ArrowRight, Check, Clapperboard, Film, ShieldCheck } from "lucide-react";
import { useStudio } from "./context";
import { preview, type Proposal } from "./assistant";
import {
  cameras,
  cameraName,
  example,
  isDirection,
  storyboard,
  suggest,
  visual,
  type Brief,
  type Direction,
  type Scene,
} from "./director";
import "./director.css";

type Page = "brief" | "edit" | "proposal" | "check";
const startTimes = ["00–05", "05–10", "10–15"] as const;

export function DirectorStudy({ initial, back }: { initial: string; back: () => void }) {
  const { t, flow, a, accounts, failed, apply } = useStudio();
  const prior = flow.draft;
  const saved = !initial ? prior.direction : undefined;
  const language = prior.language ?? (a.language === "en" ? "en" : "ru");
  const [brief, write] = useState<Brief>(
    () =>
      saved?.brief ?? {
        idea: initial || prior.brief,
        goal: "",
        language,
        source: "",
        approach: suggest(initial || prior.brief),
      },
  );
  const [plan, put] = useState<Direction | null>(saved ?? null);
  const [sharedOpen, setSharedOpen] = useState(false);
  const changed =
    plan &&
    (["idea", "source", "language", "approach", "goal"] as const).some((k) => plan.brief[k] !== brief[k]);
  const [step, go] = useState<Page>(saved ? "edit" : "brief");
  const [i, select] = useState(0);
  const [problem, report] = useState("");
  const title = useRef<HTMLHeadingElement>(null);
  const [base] = useState(() => ({
    account: a.id,
    uid: prior.uid,
    stamp: prior.stamp,
    count: flow.versions.length,
  }));
  const [candidate, freeze] = useState<Proposal | null>(null);
  const [checked, verify] = useState<ReturnType<typeof preview> | null>(null);
  useLayoutEffect(() => {
    const el = title.current;
    el?.focus({ preventScroll: true });
    const box = el?.closest(".body");
    if (box) box.scrollTop = 0;
  }, [step]);
  const stages = [t("Идея", "Idea"), t("Раскадровка", "Storyboard"), "Workflow", t("Проверка", "Checks")];
  const page = ["brief", "edit", "proposal", "check"].indexOf(step);
  const names = [t("Завязка", "Opening"), t("Действие", "Action"), t("Результат", "Result")];
  const choices = [t("История", "Story"), t("Демонстрация", "Demonstration")];
  const angle = brief.approach === "show" ? choices[1] : choices[0];
  function start() {
    // Explicitly rebuild only after returning to the brief. Source stays intact.
    if (!brief.goal.trim() || !brief.idea.trim()) return;
    if (!plan || changed) {
      const scenes = storyboard(brief);
      put(scenes);
      setSharedOpen(!scenes.actor);
    }
    report("");
    select(0);
    go("edit");
  }
  function showProposal() {
    if (!plan || !isDirection(plan)) return;
    freeze({
      ...base,
      change: { recipe: "story", brief: plan.brief.idea, direction: structuredClone(plan) },
    });
    verify(null);
    report("");
    go("proposal");
  }
  function review() {
    if (!candidate) return;
    try {
      verify(preview(candidate, flow, a, accounts, t));
      go("check");
    } catch (e) {
      report(String(e));
    }
  }
  function confirm() {
    if (!candidate || !checked || failed) return;
    try {
      apply(candidate);
    } catch (e) {
      verify(null);
      report(String(e));
    }
  }
  const cur = plan?.shots[i];
  const sample = example(brief.language);
  const missing =
    plan?.shots.findIndex(
      (x) =>
        !x.action.trim() || !x.end.trim() || !x.dialogue.trim() || x.dialogue.trim().split(/\s+/).length > 12,
    ) ?? -1;
  function edit(delta: Partial<Scene>) {
    if (!plan) return;
    const next = structuredClone(plan);
    Object.assign(next.shots[i]!, delta);
    put(next);
  }
  const sceneFields = (
    key: "action" | "frame" | "motion" | "end" | "dialogue" | "sound" | "cut" | "pronunciation",
    label: string,
    large = false,
  ) => {
    const attrs = { value: cur?.[key] ?? "", maxLength: 100, "data-field": key };
    return (
      <label>
        {label}
        {large ? (
          <textarea
            {...attrs}
            rows={2}
            onChange={(e) => edit({ [key]: e.target.value.replace(/[\r\n]+/g, " ") })}
          />
        ) : (
          <input {...attrs} onChange={(e) => edit({ [key]: e.target.value })} />
        )}
      </label>
    );
  };
  const nav = (
    <div className="dirStrip">
      {stages.map((s, n) => (
        <span key={s} aria-current={page === n ? "step" : undefined} className={page > n ? "done" : ""}>
          {page > n ? <Check size={14} /> : n + 1} {s}
        </span>
      ))}
    </div>
  );
  const advance = (text: string, action: () => void, blocked = false) => (
    <button type="button" className="action" disabled={failed || blocked} onClick={action} data-next={step}>
      {text}
      <ArrowRight size={17} />
    </button>
  );
  return (
    <div className="directorFlow">
      <div className="dirMeta">
        <button
          className="bare"
          onClick={() => {
            if (step === "brief") back();
            else {
              report("");
              verify(null);
              go(step === "edit" ? "brief" : "edit");
            }
          }}
        >
          <ArrowLeft size={16} />
          {step === "brief" ? "Copilot" : step === "edit" ? stages[0] : t("Изменить план", "Edit plan")}
        </button>
        <span>
          {a.name} · {brief.language.toUpperCase()}
        </span>
        <strong>DEMO</strong>
      </div>
      <h3 ref={title} tabIndex={-1}>
        <Clapperboard /> AI Director
      </h3>
      {nav}
      <small>
        {t(
          "Локальный макет · без вызовов моделей. Изменения сохранятся после подтверждения.",
          "Local study · no model calls. Changes are saved on confirmation.",
        )}
      </small>
      {step === "brief" && (
        <>
          <div className="dirLine">
            <b>{t("Что увидит зритель?", "What will the viewer see?")}</b>
            <button className="link" data-mira onClick={() => write(sample)}>
              {t("Пример с Мирой", "Mira example")}
            </button>
          </div>
          <label>
            {t("Описание идеи", "Idea")}
            <textarea
              data-first
              rows={2}
              maxLength={100}
              data-idea
              value={brief.idea}
              onChange={(e) => {
                const idea = e.target.value.replace(/[\r\n]+/g, " ");
                write({ ...brief, idea, approach: suggest(idea) });
              }}
            />
          </label>
          <label>
            {t("Цель ролика", "Goal")}
            <textarea
              data-goal
              rows={2}
              maxLength={100}
              value={brief.goal}
              onChange={(e) => write({ ...brief, goal: e.target.value.replace(/[\r\n]+/g, " ") })}
            />
          </label>
          <div className="dirPair">
            <label>
              {t("Режиссёрский подход", "Approach")}
              <select
                value={brief.approach}
                onChange={(e) => write({ ...brief, approach: e.target.value as Brief["approach"] })}
              >
                <option value="story">{choices[0]}</option>
                <option value="show">{choices[1]}</option>
              </select>
            </label>
            <div className="dirFormat">
              <small>Beta19</small>
              <b>9:16 · 3 × 5 {t("с", "s")}</b>
            </div>
          </div>
          <p>
            {brief.approach === "show"
              ? t(
                  "Предмет → видимое действие → результат крупно. Подходит для показа приёма.",
                  "Object → visible action → detail. Best for showing a technique.",
                )
              : t(
                  "Знакомство → поступок → реакция. Подходит для истории героя.",
                  "Introduction → action → reaction. Best for a character story.",
                )}
          </p>
          <label>
            {t("Исходный сценарий или три строки речи", "Original script or three lines of speech")}
            <textarea
              data-source
              rows={3}
              maxLength={1200}
              value={brief.source}
              onChange={(e) => write({ ...brief, source: e.target.value })}
            />
          </label>
          <small>
            {t(
              "Три строки подставятся как реплики. Другой текст останется справкой. Без секретов и ссылок.",
              "Three lines seed the dialogue. Other text stays as reference. No credentials or links.",
            )}
          </small>
          {changed && (
            <p role="status">
              {t(
                "Новое задание пересоберёт три кадра и заменит несохранённые правки.",
                "Changing the brief rebuilds all shots and replaces unsaved edits.",
              )}
            </p>
          )}
          {advance(
            t("Открыть раскадровку", "Open storyboard"),
            start,
            !brief.idea.trim() || !brief.goal.trim() || brief.idea.length > 100,
          )}
        </>
      )}
      {step === "edit" && plan && cur && (
        <>
          <div className="dirLine">
            <b>{brief.idea}</b>
            <small>{angle} · 9:16</small>
          </div>
          <details
            className="dirNotes"
            open={sharedOpen}
            onToggle={(e) => setSharedOpen(e.currentTarget.open)}
          >
            <summary>{t("Общее для трёх кадров", "Shared across all shots")}</summary>
            <div className="dirPair">
              {(["actor", "object", "anchor", "light"] as const).map((k, n) => (
                <label key={k}>
                  {
                    [
                      t("Персонаж и одежда", "Character and outfit"),
                      t("Предмет", "Object"),
                      t("Ориентир", "Landmark"),
                      t("Источник света слева", "Key light on the left"),
                    ][n]
                  }
                  <input
                    maxLength={100}
                    data-shared={k}
                    value={plan[k]}
                    onChange={(e) => put({ ...plan, [k]: e.target.value })}
                  />
                </label>
              ))}
              <label>
                {t("Место действия", "Location")}
                <input
                  maxLength={100}
                  value={cur.scene}
                  onChange={(e) => {
                    const next = structuredClone(plan);
                    for (const x of next.shots) x.scene = e.target.value;
                    put(next);
                  }}
                />
              </label>
              <div className="dirFormat">
                <small>{t("Ось действия", "Action axis")}</small>
                <b>{t("Слева · без смены", "Keep left")}</b>
              </div>
            </div>
            <p>
              {t(
                "Эти признаки помогают сохранить героя и окружение. Проверьте совпадение по готовым дублям.",
                "These cues guide continuity. Check the actual takes for mismatches.",
              )}
            </p>
          </details>
          {sample.idea === brief.idea && (
            <small>{t("Схема света для примера · без рендера", "Sample lighting diagram · no render")}</small>
          )}
          <div className="dirTimeline" role="group" aria-label={t("Три сцены", "Three shots")}>
            {plan.shots.map((x, j) => (
              <button key={x.id} aria-pressed={i === j} data-shot={j} onClick={() => select(j)}>
                {sample.idea === brief.idea && <LightStudy frame={j} />}
                <small>
                  0{j + 1} / {startTimes[j]} {t("с", "s")}
                </small>
                <b>{names[j]}</b>
              </button>
            ))}
          </div>
          <div className="dirScene" key={cur.id}>
            <div className="dirLine">
              <b>
                <Film size={16} /> {cur.scene}
              </b>
              <small>
                {startTimes[i]} {t("с", "s")}
              </small>
            </div>
            {i > 0 && (
              <p className="dirCarry">
                {t("Из прошлого кадра", "From previous shot")} · {plan.shots[i - 1]!.end || "—"}
              </p>
            )}
            {sceneFields("action", t("Действие", "Action"), true)}
            <div className="dirPair">
              {sceneFields("frame", t("Композиция и фокус", "Framing and focus"))}
              <label>
                {t("Камера", "Camera")}
                <select
                  data-camera
                  value={cur.camera}
                  onChange={(e) => edit({ camera: e.target.value as Scene["camera"] })}
                >
                  {cameras.map((k) => (
                    <option key={k} value={k}>
                      {cameraName(k, t)}
                    </option>
                  ))}
                </select>
              </label>
              {sceneFields("motion", t("Движение", "Motion"))}
              {sceneFields(
                "end",
                i === 2
                  ? t("Финальная поза", "Final pose")
                  : t("Переход в следующий кадр", "Hand off to next shot"),
              )}
            </div>
            {sceneFields("dialogue", t("Реплика · до 12 слов", "Dialogue · up to 12 words"))}
            <details className="dirAudio">
              <summary>{t("Звук, монтаж и произношение", "Sound, edit and pronunciation")}</summary>
              {sceneFields("sound", t("Звуковой акцент", "Sound cue"))}
              {sceneFields("cut", t("Монтаж", "Cut"))}
              {sceneFields(
                "pronunciation",
                t("Заметка для диктора · только в плане", "Pronunciation note · plan only"),
              )}
              <small>
                {t(
                  "Подсказка не попадёт в титры, сценарий или запрос для видео.",
                  "Kept out of captions, the script and the video brief.",
                )}
              </small>
            </details>
            <details className="dirPrompt">
              <summary>
                {t("Визуальное задание", "Visual brief")} · 0{i + 1}
              </summary>
              <p>{visual(plan, i)}</p>
              <small>
                structured_previs ·{" "}
                {t("Доступность моделей не проверялась.", "Model availability unverified.")}{" "}
                {t(
                  "Только описание кадра. Промпт для модели собирает Creative Library после выбора доступного профиля.",
                  "Visual intent only. Creative Library compiles model instructions after profile selection.",
                )}
              </small>
            </details>
          </div>
          <details className="dirOriginal">
            <summary>{t("Исходный текст", "Source script")}</summary>
            <p>{brief.source || "—"}</p>
          </details>
          {!isDirection(plan) && (
            <p role="alert">
              {missing >= 0
                ? t(
                    "Проверьте действие, финал и длину реплики в кадре ",
                    "Check the action, end state and dialogue length in shot ",
                  ) +
                  (missing + 1)
                : t(
                    "Проверьте общие признаки и поля кадров. Без ссылок и секретов. До 100 знаков на поле.",
                    "Check shared details and shots. No links or secrets. Up to 100 characters per field.",
                  )}
            </p>
          )}
          {advance(t("Предложить Workflow", "Propose workflow"), showProposal, !isDirection(plan))}
        </>
      )}
      {(step === "proposal" || step === "check") && plan && candidate && (
        <>
          <div className="dirSummary">
            <small>
              {t("Новый черновик", "New draft")} · {a.name}
            </small>
            <h4>{brief.idea}</h4>
            <p>{brief.goal}</p>
            <small>
              {angle} · 9:16 · 15 {t("с", "s")} ·{" "}
              {t("общий свет и ось слева", "shared light and axis on the left")}
            </small>
          </div>
          <p>
            {t(
              "Текущий процесс останется без изменений. Создам отдельный план с тремя действиями для Agent.",
              "Your current workflow stays unchanged. A new draft will include three actions for Agent.",
            )}
          </p>
          <ol className="dirSteps">
            {plan.shots.map((x, j) => (
              <li key={x.id}>
                <span>
                  {startTimes[j]} {t("с", "s")}
                </span>
                <div>
                  <b>{x.action}</b>
                  <p>«{x.dialogue}»</p>
                </div>
              </li>
            ))}
          </ol>
          <div className="dirRoute">
            {t(
              "Идея → сценарий → раскадровка → видео + голос → монтаж → очередь → права → Review",
              "Idea → script → storyboard → video + voice → edit → queue → rights → Review",
            )}
          </div>
          {step === "proposal" && advance(t("Проверить предложение", "Check proposal"), review)}
          {step === "check" && checked && (
            <>
              <section className="dirCheck" role="status">
                <b>
                  <ShieldCheck size={18} />
                  {t("Локальная проверка пройдена", "Local checks passed")}
                </b>
                <p>
                  {t(
                    "3 кадра по 5 с, одна локация, входы и связи графа.",
                    "Three 5 s shots, one location, valid graph wiring.",
                  )}
                </p>
                <strong>NEEDS_SETUP · {t("исполнение", "execution")}</strong>
                <p>
                  {t(
                    "Выберите версию героя, подтвердите права в Creative Library. В Daily проверьте голос, модели, VRAM и стоимость. Цена неизвестна.",
                    "Select a character revision and verify rights in Creative Library. In Daily verify voice, models, VRAM and cost. Price unknown.",
                  )}
                </p>
                <small>
                  {t(
                    "Qwen и Wan не вызывались. Проверьте речь и непрерывность дублей в Review.",
                    "No Qwen or Wan calls. Check speech and continuity in Review.",
                  )}
                </small>
              </section>
              {advance(t("Подтвердить локальный черновик", "Confirm local draft"), confirm)}
              <small>
                {t(
                  "Без генерации и публикации. Вернуться к плану можно через AI Director в Copilot.",
                  "No rendering or publishing. Reopen this plan through AI Director in Copilot.",
                )}
              </small>
            </>
          )}
        </>
      )}
      {(problem || failed) && (
        <p role="alert">
          {problem || t("Черновик изменился. Обновите страницу.", "Draft changed. Reload this page.")}
        </p>
      )}
    </div>
  );
}

/** A static lighting diagram for the example, independent of user media. */
function LightStudy({ frame }: { frame: number }) {
  const lit = frame > 0,
    gear = frame === 2;
  return (
    <svg viewBox="0 0 170 66" aria-hidden="true" focusable="false" className="dirSketch">
      <defs>
        <linearGradient id={"light" + frame} x1="0%" y1="0%" x2="100%" y2="100%">
          <stop stopColor="#fffae5" />
          <stop offset="1" stopColor="#ff7421" stopOpacity=".08" />
        </linearGradient>
      </defs>
      <rect width="170" height="66" rx="8" fill="#12151f" />
      <g stroke="#313541" fill="none">
        <path d="M0 22H170 M0 44H170 M57 0V66 M113 0V66" />
        <path d="M12 16V9H21 M148 9H157V16 M12 50V57H21 M148 57H157V50" stroke="#828999" />
      </g>
      <path d="M21 52H149L142 58H28Z" fill={lit ? "#80503c" : "#363846"} />
      <g transform={gear ? "translate(-25 -6) scale(1.13)" : "translate(0 0)"}>
        <path
          d="M38 52H58M48 51L35 25L60 13L69 18"
          stroke="#9fa9bc"
          fill="none"
          strokeWidth="3"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <circle cx="35" cy="25" r="3" fill="#ff854c" />
        {lit && <path d="M66 28L79 16L142 52H80Z" fill={"url(#light" + frame + ")"} />}
        <path d="M61 23Q59 13 70 13L80 16L65 30Z" fill={lit ? "#ff7029" : "#9d5736"} />
        <path d="M65 30L80 16" stroke={lit ? "#fff1c8" : "#939ba9"} strokeWidth="2" />
        <g transform={gear ? "translate(112 31) scale(1.85)" : "translate(107 45)"}>
          <circle r="6.8" fill={lit ? "#fedb90" : "#485169"} />
          <circle
            r="6.7"
            fill="none"
            stroke={lit ? "#fedb90" : "#485169"}
            strokeWidth="3.7"
            strokeDasharray="2.7 2.56"
          />
          <circle r="3.2" fill="#362938" />
        </g>
      </g>
    </svg>
  );
}
