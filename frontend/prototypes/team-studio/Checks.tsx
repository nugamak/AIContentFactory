import { useState } from "react";
import {
  ShieldCheck,
  ArrowUpRight,
  Scan,
  ChevronRight,
  Clapperboard,
  Film,
  Boxes,
  Plus,
  UsersRound,
  History,
} from "lucide-react";
import { crew, keys, inputs, portsValid, acyclic, gaps, getSetting, txt, type Id } from "./graph";
import { clipUrl, pathFor, masterUrl, statusLine } from "./data";
import { useStudio } from "./context";

export function Templates({ create, query = "" }: { create: () => void; query?: string }) {
  const { t, openExisting, failed } = useStudio();
  const shortcuts = [
    {
      k: "team",
      title: t("AI-команда для контента", "AI content team"),
      note: t("10 ролей · с проверкой автора", "10 roles · author review"),
      icon: UsersRound,
    },
    {
      k: "story",
      title: t("Создать видео", "Create video"),
      note: t("С идеи или короткого описания", "Start with an idea or a short brief"),
      icon: Clapperboard,
    },
    {
      k: "cut",
      title: t("Нарезать Shorts из разрешённой записи", "Make Shorts from licensed footage"),
      note: t("Сначала проверьте права на источник", "Verify your source rights first"),
      icon: Film,
    },
    {
      k: "blank",
      title: t("Свой Workflow", "Custom workflow"),
      note: t("Выберите первый узел с подсказкой", "Start with a guided first node"),
      icon: Plus,
    },
    {
      k: "saved",
      title: t("Другие процессы", "Other workflows"),
      note: t("Мои схемы · внешний рендер Blender", "My workflows · external Blender render"),
      icon: History,
    },
  ] as const;
  const list = shortcuts.filter((x) =>
    (x.title + " " + x.note + " " + x.k).toLowerCase().includes(query.trim().toLowerCase()),
  );
  if (!list.length) return null;
  return (
    <section className="shortcuts">
      <h3>{t("Быстрый старт", "Quick start")}</h3>
      {list.map(({ k, title, note, icon: Icon }) => (
        <button
          type="button"
          className="link"
          data-first={k === "team" && !query ? "" : undefined}
          data-template={k}
          key={k}
          disabled={failed}
          onClick={() => (k === "team" ? create() : openExisting(k))}
        >
          <Icon />
          <span>
            <b>{title}</b>
            <small>{note}</small>
          </span>
          <ChevronRight />
        </button>
      ))}
      {!query && (
        <small>
          <Boxes />{" "}
          {t(
            "Blender доступен в виде плана импорта готового MP4. Рендера внутри студии нет.",
            "Blender is a plan for importing an MP4 rendered elsewhere.",
          )}
        </small>
      )}
    </section>
  );
}

export function Readiness() {
  const { t, f, a, flow, online, test } = useStudio(),
    d = flow.draft;
  const tool = d.nodes.video?.tool ?? 0;
  const alerts = gaps(d);
  const dag = acyclic(keys, d.edges),
    valid = portsValid(d.edges) && d.edges.length === 12;
  const tel = f.tel,
    free = tel?.gpu.available ? tel.gpu.total_mb - tel.gpu.used_mb : null;
  const local = f.providers?.routing_mode.local_configured,
    unknown = t("Неизвестно", "Unknown");
  const limits =
    online && a.budgets
      ? [a.budgets.per_job_usd, a.budgets.daily_usd, a.budgets.monthly_usd].map((x) => "$" + x).join(" / ")
      : unknown;
  const choice = crew(t).video.tools[tool];
  const own = tool === 2 || d.nodes.voice?.tool === 1 || d.nodes.art?.tool === 1;
  return (
    <section className="readiness">
      <h3>
        {t("Проверка без запуска", "Dry run")} <small>{online ? "NEEDS_SETUP" : "DEMO"}</small>
      </h3>
      <div>
        <span>{t("Схема и порты", "DAG & ports")}</span>
        <b>
          {dag && valid ? "READY" : "NEEDS_SETUP"} · {d.edges.length} / 12
        </b>
      </div>
      <div>
        <span>{t("План", "Plan")}</span>
        <b>
          {crew(t).art.formats[d.nodes.art?.format ?? 0]} · {t("3 сцены · 15 с", "3 scenes · 15 s")}
        </b>
      </div>
      <div>
        <span>{t("Видео", "Video")}</span>
        <b>{choice}</b>
      </div>
      <div>
        <span>{t("Исполнение", "Execution")}</span>
        <b>{statusLine("video", tool, f, t) || t("Нужен файл", "File needed")}</b>
      </div>
      <div>
        <span>{t("Локальная модель", "Local model")}</span>
        <b>
          {local === undefined
            ? unknown
            : local
              ? t("Нужна проверка", "Requires probe")
              : t("Нет настройки", "Not configured")}
        </b>
      </div>
      <div>
        <span>{t("Шлюз", "Gateway")}</span>
        <b>{f.providers?.gateway.state ?? "UNAVAILABLE"}</b>
      </div>
      <div>
        <span>{t("Свободно VRAM / диск", "Free VRAM / disk")}</span>
        <b>
          {free === null ? "—" : free + " MB"} /{" "}
          {tel?.disk.available ? tel.disk.free_gb.toFixed(1) + " GB" : "—"}
        </b>
      </div>
      <div>
        <span>{t("Лимиты · задача / день / месяц", "Limits · job / day / month")}</span>
        <b>{limits}</b>
      </div>
      <div>
        <span>{t("Проверка / выпуск", "Check / full run")}</span>
        <b>$0 / {t("цена неизвестна", "cost unknown")}</b>
      </div>
      <small>
        {own
          ? t(
              "Исходные файлы не приложены. Выберите их в Factory.",
              "Source files are missing. Select them in Factory.",
            )
          : t(
              "Готовых дублей в графе нет. Наличие весов, голоса и достаточность памяти не подтверждены.",
              "No takes in graph. Weights, voice and sufficient memory are unverified.",
            )}{" "}
        {t("Расходы и публикация отключены.", "Spending and publishing disabled.")}
      </small>
      <small>
        {alerts.includes("rights")
          ? t("Нет основания прав.", "Rights basis missing.")
          : t(
              "Основание записано. Права проверяются в Factory.",
              "Evidence noted. Verify rights in Factory.",
            )}{" "}
        {t(
          "Перед выпуском обязательны проверка речи, связности кадров и точного мастера в Review.",
          "Check speech, scene continuity and the exact master in Review before release.",
        )}
      </small>
      <button className="secondary" onClick={() => test("review")}>
        <Scan />
        {t("Локальный тест мастер-файла", "Local master test")}
      </button>
    </section>
  );
}

export function Gates() {
  const { t } = useStudio();
  return (
    <fieldset className="gates">
      <legend>{t("Проверяет автор", "Author checklist")}</legend>
      {[
        t("Реплики не обрываются на стыках", "No speech cut off between shots"),
        t("Герой, действие и свет согласованы", "Character, action and light are consistent"),
        t("Исходники разрешены", "Rights for every source"),
        t("Просмотрена точная версия мастера", "Exact master version watched"),
      ].map((s) => (
        <label key={s}>
          <input type="checkbox" />
          {s}
        </label>
      ))}
      <small>
        {t(
          "Заметки до закрытия. Одобрить можно только в Review.",
          "Temporary notes. Only Review can grant approval.",
        )}
      </small>
    </fieldset>
  );
}

// Only a user-selected, current render of this account can be probed.
// No run ID or approval is ever attached to the local draft.
export function NodeTest() {
  const { t, node, flow, f, a, online, edit, test } = useStudio(),
    d = flow.draft;
  const all = crew(t),
    r = all[node],
    set = getSetting(d, node, all);
  const [checked, check] = useState(false),
    [selected, select] = useState("");
  const items = f.clips?.filter((c) => c.technical_check.state === "READY" && !!masterUrl(a, c)) ?? [];
  const key = (c: (typeof items)[number]) =>
    [c.run_id, c.id, c.current_edit_version_id, c.approval_render.artifact_id].join("/");
  const clip = items.find((c) => key(c) === selected);
  const url = clip && masterUrl(a, clip);
  const [result, report] = useState(""),
    [error, fail] = useState(false);
  const incoming = inputs[node].map((p) => d.edges.find((e) => e.target === node && e.port === p)?.source);
  const probe = node === "review" || node === "edit";
  const source = node === "script" ? txt(d) : set.output || (node === "research" && d.brief) || "";
  const possible = !gaps(d).includes(node) && !incoming.includes(undefined);
  function choose(s: string) {
    check(false);
    report("");
    fail(false);
    select(s);
  }
  return (
    <>
      <label>
        {t("Узел", "Node")}
        <select value={node} onChange={(e) => test(e.target.value as Id)}>
          {keys.map((k) => (
            <option key={k} value={k}>
              {all[k].node}
            </option>
          ))}
        </select>
      </label>
      {probe ? (
        <>
          <span className="note">
            <ShieldCheck />
            {t(
              "Повторное использование для проверки. Существующий мастер аккаунта не создан этим графом.",
              "Reuse for inspection only. This account master was not generated by this workflow.",
            )}
          </span>
          {!items.length ? (
            <p>
              UNAVAILABLE ·{" "}
              {t(
                "Нужен текущий технически готовый мастер с доступными правами.",
                "A current technically ready master with unblocked rights is required.",
              )}
            </p>
          ) : (
            <>
              <label>
                {t("Сохранённый артефакт", "Saved artifact")}
                <select data-probe value={clip ? selected : ""} onChange={(e) => choose(e.target.value)}>
                  <option value="">{t("Выберите мастер для теста", "Choose a master to test")}</option>
                  {items.map((c) => (
                    <option key={key(c)} value={key(c)}>
                      {c.label}
                    </option>
                  ))}
                </select>
              </label>
              {selected && !clip && (
                <p role="alert">
                  {t(
                    "Версия изменилась или недоступна. Выберите заново.",
                    "Version changed or unavailable. Choose again.",
                  )}
                </p>
              )}
              {url && clip && (
                <>
                  <small>
                    {a.name} · {clip.rights.class} · {clip.approval_render.state} · Review {clip.review_state}
                  </small>
                  <button
                    className="action"
                    disabled={checked && !error}
                    onClick={() => {
                      fail(false);
                      check(true);
                    }}
                  >
                    {t("Проверить декодирование MP4", "Test MP4 decoding")}
                  </button>
                  {checked && !error && (
                    <video
                      controls
                      playsInline
                      muted
                      key={url}
                      preload="auto"
                      src={url}
                      aria-label="MP4"
                      onLoadedData={(e) => {
                        const v = e.currentTarget;
                        if (v.videoWidth && v.videoHeight && Number.isFinite(v.duration) && v.duration > 0)
                          report(v.videoWidth + " × " + v.videoHeight + " · " + v.duration.toFixed(2) + " s");
                        else fail(true);
                      }}
                      onError={() => {
                        fail(true);
                        report("");
                      }}
                    />
                  )}
                  {error && (
                    <p role="alert">UNAVAILABLE · {t("Декодирование не удалось", "Unable to decode")}</p>
                  )}
                  {result && !error && (
                    <>
                      <b role="status">READY · {result}</b>
                      <small>
                        {t(
                          "Первый кадр прочитан. Звук и стыки проверяет автор.",
                          "First frame decoded. The author checks audio and cuts.",
                        )}
                      </small>
                      <a
                        className="ext exact"
                        href={pathFor(a, clipUrl(clip))}
                        target="_blank"
                        rel="noreferrer"
                      >
                        {t("Открыть в Review", "Open in Review")}
                        <ArrowUpRight />
                      </a>
                      <Gates key={key(clip)} />
                    </>
                  )}
                  <small className="provenance">
                    Run · {clip.run_id}
                    <br />
                    Clip · {clip.id}
                    <br />
                    Edit · {clip.current_edit_version_id}
                    <br />
                    MP4 · {clip.approval_render.artifact_id}
                  </small>
                </>
              )}
            </>
          )}
        </>
      ) : (
        <>
          <h3>
            {r.title} · {r.tools[set.tool]}
          </h3>
          <p>
            {t(
              "Проверка данных на устройстве. Модель не вызывается.",
              "Local data validation. No model call.",
            )}
          </p>
          <button className="action" onClick={() => check(true)}>
            {t("Проверить входы и выход", "Check inputs and output")}
          </button>
          {checked && (
            <section className="readiness">
              <b>
                {possible ? "READY" : "NEEDS_SETUP"} · {t("Структура входов", "Input wiring")}
              </b>
              {incoming.map((src, i) => (
                <div key={i}>
                  <span>{src ? all[src].node : "—"}</span>
                  <b>
                    {src
                      ? d.nodes[src]?.output ||
                        (src === "research" ? d.brief : null) ||
                        t("Нет результата", "No output")
                      : t("Разрыв", "Missing")}
                  </b>
                </div>
              ))}
              <small>
                {t("Текст автора", "Author text")} · {r.formats[set.format]}
              </small>
              {source ? <pre>{source}</pre> : <p>{t("Выходного материала нет.", "No output artifact.")}</p>}
              <p>
                UNAVAILABLE ·{" "}
                {t(
                  "Выполнение узла из графа не подключено.",
                  "Executing this node from a graph is unavailable.",
                )}
              </p>
            </section>
          )}
          <button className="link" onClick={() => edit(node)}>
            {t("Параметры узла", "Node settings")}
            <ChevronRight />
          </button>
          <button className="secondary" onClick={() => test("review")}>
            {t("Локальный тест мастер-файла", "Local master test")}
          </button>
        </>
      )}
      {online && (
        <a href={pathFor(a, "/queue")} className="ext" target="_blank" rel="noreferrer">
          {t("Диагностика в очереди", "Queue diagnostics")}
          <ArrowUpRight />
        </a>
      )}
    </>
  );
}
