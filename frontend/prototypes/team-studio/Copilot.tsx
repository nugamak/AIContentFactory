import { useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  ArrowUpRight,
  Check,
  ChevronRight,
  ClipboardCheck,
  ShieldCheck,
  Sparkles,
  Undo2,
} from "lucide-react";
import { Composer, useInput } from "./Composer";
import { propose, preview, gpuInUse, type Response } from "./assistant";
import { crew, visible } from "./graph";
import { jobUrl, pathFor } from "./data";
import { useStudio } from "./context";
import { DirectorStudy } from "./DirectorStudy";
import { Clapperboard } from "lucide-react";

export function Copilot() {
  const { t, flow, a, accounts, seed, show, failed, landing, apply, online, f, checkpoint, files } =
    useStudio();
  const other = accounts.find((x) => x.id !== a.id);
  const { text: input, type, mode, files: attachments, retain, prefer } = useInput();
  // Model availability can be inspected, but this reducer runs locally.
  const engine = "DEMO";
  const [response, set] = useState<Response | null>(null),
    [question, sent] = useState("");
  const [checked, check] = useState(false),
    [error, fail] = useState("");
  const ref = useRef<HTMLDivElement>(null);
  const d = flow.draft;
  const suggestions = [
    t("Собери Workflow для ежедневных Shorts про автомобили", "Build a workflow for daily Shorts about cars"),
    t(
      "Qwen для сценария, Gemini для кадров, Wan для видео и Piper для озвучки",
      "Qwen for script, Gemini for frames, Wan for video and Piper for voice",
    ),
    d.blender
      ? t("Убери Blender", "Remove Blender")
      : t("Добавь Blender после раскадровки", "Add Blender after storyboard"),
    t("Почему второй узел завершился с ошибкой?", "Why did the second node fail?"),
    t("Какие модели доступны?", "List available models"),
    ...(other
      ? [
          t("Скопируй этот процесс на ", "Copy this workflow to ") +
            other.name +
            " " +
            other.language.toUpperCase() +
            t(" и измени язык", " and change language"),
        ]
      : []),
    t("Как проверить мастер в Review?", "How do I check the master in Review?"),
  ];
  const [direct, openDirector] = useState<string | null>(null);
  function send(value: string) {
    const cue = /^\s*(?:AI Director|ИИ[- ]режисс[её]р|режисс[её]р)\s*[:.,—-]?\s*/i;
    if (cue.test(value)) {
      openDirector(value.replace(cue, ""));
      return;
    }
    const res = propose(value, flow, a, accounts, t, engine, !!seed && seed === value);
    set(res);
    check(false);
    fail("");
    sent(res.kind === "blocked" ? "" : value);
  }
  useEffect(() => {
    if (seed) send(seed);
  }, [seed]);
  useEffect(() => {
    const el = ref.current?.closest(".body");
    if (el) el.scrollTop = 0;
    if (response) ref.current?.querySelector<HTMLElement>(".proposalFocus")?.focus({ preventScroll: true });
    else ref.current?.querySelector<HTMLTextAreaElement>("textarea")?.focus({ preventScroll: true });
  }, [response]);
  const plan = response?.kind === "plan" ? response.proposal : null;
  let data: ReturnType<typeof preview> | undefined,
    invalid = "";
  if (plan)
    try {
      data = preview(plan, flow, a, accounts, t);
    } catch (e) {
      invalid = e instanceof Error ? e.message : "Invalid";
    }
  const summary = crew(t),
    busy = gpuInUse(f);
  const last = flow.versions.at(-1),
    prior = flow.versions.at(-2);
  const canUndo =
    last?.origin === "copilot" &&
    prior &&
    JSON.stringify({ ...d, stamp: 0 }) === JSON.stringify({ ...last.draft, stamp: 0 });
  const reset = () => {
    set(null);
    if (question && question !== input) type(question.replace(/^(AI Director|Workflow): /i, ""));
    fail("");
    check(false);
  };
  if (direct !== null)
    return (
      <DirectorStudy
        initial={direct}
        back={() => {
          openDirector(null);
          set(null);
          requestAnimationFrame(() =>
            ref.current?.querySelector<HTMLButtonElement>("[data-director]")?.focus(),
          );
        }}
      />
    );
  return (
    <div className="conversation" ref={ref}>
      <div className="aiContext">
        <span>
          {a.name} · {(d.language ?? a.language).toUpperCase()} / {d.name}
        </span>
        <b>DEMO</b>
      </div>
      <small>
        {t("Локальная симуляция. Без ИИ-запросов и расходов.", "Local simulation. No AI calls or charges.")}
      </small>
      {!response && (
        <>
          <h3>
            <Sparkles />
            {t("Как помочь с выпуском?", "How can I help?")}
          </h3>
          <p>
            {t(
              "Объясню этапы, проверю данные очереди или предложу правку схемы. Решение за вами.",
              "I can explain a step, inspect queue data or propose an edit. You decide what to keep.",
            )}
          </p>
          {canUndo && (
            <button className="link" data-undo onClick={() => checkpoint("save", prior.draft)}>
              <Undo2 />
              {t("Отменить последнее предложение", "Undo last proposal")}
            </button>
          )}
          <Composer send={send} />
          {mode === "director" && (
            <small>
              {t(
                "Соберите основу для раскадровки. Подробный редактор сцен доступен в версии с AI Director.",
                "Start a storyboard outline. Detailed shot editing requires the AI Director extension.",
              )}
            </small>
          )}
          <button
            type="button"
            className="directorEntry"
            data-director
            onClick={() => openDirector(input.trim())}
          >
            <Clapperboard />
            <span>
              <b>AI Director</b>
              <small>
                {d.direction
                  ? t("Открыть сохранённый план", "Open saved direction")
                  : t("От идеи к раскадровке · 3 × 5 с", "Idea to storyboard · 3 × 5 s")}
              </small>
            </span>
            <ArrowRight />
          </button>
          <h4>{t("Примеры запросов", "Try a request")}</h4>
          <section className="examples">
            {suggestions.map((s, i) => (
              <button key={i} data-example={i} onClick={() => send(s)}>
                {s}
                <ChevronRight />
              </button>
            ))}
          </section>
        </>
      )}
      {response && (
        <>
          <div tabIndex={-1} className="proposalFocus" role="status">
            {question ? (
              <p className="bubble">{question.replace(/^(AI Director|Workflow): /i, "")}</p>
            ) : (
              t("Проверьте запрос", "Check request")
            )}
          </div>
          {attachments.length > 0 && (
            <small>
              {t(
                "Вложения остались на устройстве. Предложение составлено только по тексту.",
                "Attachments stay on this device. The proposal uses text only.",
              )}
            </small>
          )}
          {response.kind !== "plan" && (
            <p className="answer" role="status">
              {response.text}
            </p>
          )}
          {response.kind === "diagnose" && (
            <>
              <small>
                {t("Воркеры", "Workers")} · {f.status?.workers_live ?? "—"} / GPU ·{" "}
                {busy ? t("занят", "busy") : t("проверить в Factory", "verify in Factory")}
              </small>
              {f.jobs
                ?.filter((j) => j.error_class || ["FAILED", "RETRYING", "DEAD_LETTER"].includes(j.state))
                .map((j) => (
                  <a
                    key={j.id}
                    className="ext"
                    href={jobUrl(j) + "&account=" + encodeURIComponent(a.slug)}
                    target="_blank"
                    rel="noreferrer"
                  >
                    {j.stage} · {j.state} · {j.error_class ?? j.id}
                    <ArrowUpRight />
                  </a>
                ))}
              <button className="link" onClick={() => show("runs")}>
                {t("Реальные задания аккаунта", "Account jobs")}
              </button>
              <button className="link" onClick={() => show("resources")}>
                {t("Ресурсы компьютера", "Computer resources")}
              </button>
            </>
          )}
          {response.kind === "models" && (
            <>
              <p>
                {t("Шлюз", "Gateway")} · {f.providers?.gateway.state ?? "UNAVAILABLE"}
                <br />
                Qwen ·{" "}
                {f.providers?.routing_mode.local_configured
                  ? t("нужна проверка", "verify locally")
                  : "NEEDS_SETUP"}
              </p>
              <button className="link" onClick={() => show("models")}>
                {t("Каталог моделей", "Model catalog")}
                <ChevronRight />
              </button>
            </>
          )}
          {response.kind === "settings" && online && (
            <a className="ext" href={pathFor(a, "daily")} target="_blank" rel="noreferrer">
              Daily
              <ArrowUpRight />
            </a>
          )}
          {invalid && <p role="alert">{invalid}</p>}
          {plan && data && (
            <>
              <h3>
                <ClipboardCheck />
                {t("Предложение", "Proposal")}
              </h3>
              {plan.change.recipe && (
                <p>
                  {landing
                    ? t(
                        "Создам отдельный процесс. Текущий останется в «Моих процессах».",
                        "A new workflow will be created. The current one stays in My workflows.",
                      )
                    : t(
                        "Новая схема заменит настройки и материалы этого черновика. Предыдущая версия сохранится.",
                        "The new plan resets draft settings and media. The previous version will remain available.",
                      )}
                </p>
              )}
              {plan.change.blender !== undefined && (
                <p>
                  {t(
                    "Раскладка обновится. Настройки заменяемых узлов останутся в предыдущей версии.",
                    "The layout will reset. Replaced nodes remain in the previous version.",
                  )}
                </p>
              )}
              <section className="diff">
                <div>
                  <b>{t("Сейчас", "Before")}</b>
                  <b>{t("После подтверждения", "After confirmation")}</b>
                </div>
                {data.diff.map((r, i) => (
                  <div key={i}>
                    <small>{r.label}</small>
                    <span>{r.before}</span>
                    <span>{r.after}</span>
                  </div>
                ))}
              </section>
              {data.target ? (
                <p>
                  {t(
                    "Создастся отдельная копия без текста, файлов, секретов, моделей, бюджетов, расписания и разрешений. Review потребуется заново.",
                    "A separate copy drops text, files, secrets, models, budgets, scheduling and permissions. Review is required again.",
                  )}
                </p>
              ) : (
                <p className="aiRoute">
                  {visible(data.next)
                    .map((k) => summary[k].node)
                    .join(" → ")}
                </p>
              )}

              {plan.change.blender && (
                <small>
                  {t(
                    "Рендер только во внешнем Blender. Расположение узлов будет обновлено.",
                    "Render externally in Blender. Node positions will be reset.",
                  )}
                </small>
              )}
              {!checked ? (
                <button data-validate className="action" disabled={failed} onClick={() => check(true)}>
                  <ShieldCheck />
                  {t("Проверить предложение", "Check proposal")}
                </button>
              ) : (
                <>
                  <section className="checkResult" role="status">
                    <b>
                      <Check />
                      {t("Структура проверена локально", "Structure checked locally")}
                    </b>
                    <small>
                      {t("Узлы", "Nodes")} · {visible(data.next).length} / {t("Связи", "Edges")} ·{" "}
                      {data.next.edges.length} · DAG
                    </small>
                    <small>
                      NEEDS_SETUP ·{" "}
                      {t(
                        "Серверная проверка не выполнялась. Исполнители и доступная память не подтверждены.",
                        "No server preflight. Runners and memory unverified.",
                      )}
                    </small>
                    <small>
                      {t("Шлюз", "Gateway")} · {f.providers?.gateway.state ?? "UNAVAILABLE"} · GPU{" "}
                      {busy ? t("занят", "busy") : t("не зарезервирован", "not reserved")}
                    </small>
                    <small>
                      {t(
                        "Необходимы файлы, права и Review. Проверка $0. Цена выпуска неизвестна.",
                        "Files, rights and Review required. Check $0. Run cost unknown.",
                      )}
                    </small>
                    {!data.target && !!data.missing.length && (
                      <small>
                        {t("Дозаполнить", "Complete")} · {data.missing.map((k) => summary[k].node).join(", ")}
                      </small>
                    )}
                    {data.next.screens?.some((s) => !files[s.digest]) && (
                      <small>{t("Прикрепите снимки заново", "Reattach screenshots")}</small>
                    )}
                  </section>
                  <button
                    className="action"
                    data-confirm
                    disabled={failed}
                    onClick={() => {
                      try {
                        apply(plan);
                        type("");
                        retain([]);
                        prefer("");
                      } catch (e) {
                        fail(String(e));
                        check(false);
                      }
                    }}
                  >
                    {data.target
                      ? t("Подтвердить копирование", "Confirm copy")
                      : t("Подтвердить черновик", "Confirm draft")}
                    <ArrowRight />
                  </button>
                </>
              )}
              <small>
                {t(
                  "Без запуска очереди, расписания или публикации.",
                  "No job, scheduling change or publishing.",
                )}
              </small>
            </>
          )}
          {error && <p role="alert">{error}</p>}
          <button className="secondary" data-revise onClick={reset}>
            {t("Изменить запрос", "Edit request")}
          </button>
          <button onClick={() => show(null)}>{t("Закрыть без изменений", "Close without changes")}</button>
        </>
      )}
    </div>
  );
}
