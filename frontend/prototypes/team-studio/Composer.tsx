import {
  createContext,
  useContext,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  ArrowUp,
  FileText,
  Paperclip,
  SlidersHorizontal,
  Square,
  X,
  RotateCw,
  AudioLines,
  Film,
  Image as ImageIcon,
} from "lucide-react";
import { useStudio } from "./context";
import { get } from "./data";
import type { ProvidersResponse } from "../../src/api/types";
import { formats, inspect, modelList, gpuGuard } from "./compose";

type Mode = "quick" | "workflow" | "director" | "think" | "research";
function useDraft() {
  const { t } = useStudio();
  const [text, type] = useState(""),
    [mode, choose] = useState<Mode>("quick"),
    [model, prefer] = useState("");
  const [files, retain] = useState<File[]>([]);
  const confirmChange = () =>
    !(text || files.length) ||
    window.confirm(
      t(
        "При смене контекста текст и вложения Copilot будут убраны. Продолжить?",
        "Switching clears Copilot text and attachments. Continue?",
      ),
    );
  return { text, type, mode, choose, model, prefer, files, retain, confirmChange };
}
const DraftInput = createContext<ReturnType<typeof useDraft> | null>(null);
export const useInput = () => useContext(DraftInput)!;
export function ComposerScope({ children }: { children: ReactNode }) {
  const value = useDraft();
  return <DraftInput.Provider value={value}>{children}</DraftInput.Provider>;
}

function LocalView({ file }: { file: File }) {
  const { t } = useStudio();
  const [url, set] = useState(""),
    [bad, fail] = useState(false);
  const pdf = file.type === "application/pdf";
  useEffect(() => {
    if (pdf) return;
    const source = URL.createObjectURL(file);
    set(source);
    return () => URL.revokeObjectURL(source);
  }, [file, pdf]);
  if (pdf)
    return (
      <small>
        {t(
          "PDF · только сведения о файле. Содержимое не открывается.",
          "PDF · file details only. Contents are not opened.",
        )}
      </small>
    );
  if (!url) return null;
  if (bad)
    return <small role="alert">{t("Браузер не открыл этот файл.", "Unable to preview this file.")}</small>;
  const shared = { src: url, onError: () => fail(true) };
  if (file.type.startsWith("image")) return <img alt={file.name} {...shared} />;
  return file.type.startsWith("video") ? (
    <video controls playsInline preload="metadata" {...shared} />
  ) : (
    <audio controls preload="metadata" {...shared} />
  );
}

export function Composer({ send, home = false }: { send: (q: string) => void; home?: boolean }) {
  const { t, a, s, flow, f, online, failed, store, switchTo, accounts, board, modal } = useStudio();
  const { text, type, mode, choose, model, prefer, files, retain, confirmChange } = useInput();
  const [settings, expand] = useState(false),
    [selected, select] = useState<File>(),
    [error, warn] = useState("");
  const [busy, wait] = useState(false);
  const [catalog, update] = useState<ProvidersResponse | null>();
  const area = useRef<HTMLTextAreaElement>(null),
    fileInput = useRef<HTMLInputElement>(null),
    op = useRef<AbortController | null>(null);
  const active = !home || !modal;
  const list = modelList(catalog === null ? undefined : (catalog ?? f.providers), gpuGuard(f, Date.now()));
  const candidate = list.find((x) => x.key === model);
  const modes = {
    quick: t("Быстро", "Quick"),
    workflow: "Workflow",
    director: "AI Director",
    think: t("Анализ", "Think"),
    research: t("Поиск", "Research"),
  };
  const label = t(
    "Файлы остаются на устройстве. В DEMO используется только текст.",
    "Local preview only. The demo uses text alone.",
  );
  const disabled = failed || busy || !active;
  useLayoutEffect(() => {
    const el = area.current;
    if (el) {
      el.style.height = "auto";
      el.style.height = Math.min(168, el.scrollHeight + 2) + "px";
    }
  }, [text, active]);
  useEffect(
    () => () => {
      op.current?.abort();
    },
    [],
  );
  useEffect(() => {
    update(undefined);
  }, [f.providers]);
  useEffect(() => {
    if (!active) {
      op.current?.abort();
      op.current = null;
      wait(false);
      select(undefined);
    }
  }, [active]);
  function stop() {
    op.current?.abort();
    op.current = null;
    wait(false);
    warn(t("Остановлено. Текст сохранён в этом окне.", "Stopped. Your text remains in this window."));
    area.current?.focus();
  }
  async function run(task: (s: AbortSignal) => Promise<void>) {
    if (op.current || disabled) return;
    const c = new AbortController();
    op.current = c;
    wait(true);
    warn("");
    try {
      await task(c.signal);
    } catch (err) {
      if (!c.signal.aborted)
        warn(err instanceof Error ? err.message : t("Не удалось выполнить проверку.", "Check failed."));
    } finally {
      if (op.current === c) {
        op.current = null;
        wait(false);
        if (document.activeElement?.hasAttribute("data-abort")) area.current?.focus();
      }
    }
  }
  function add(batch: File[]) {
    if (!batch.length) return;
    void run(async (signal) => {
      await inspect(batch, files.length, t, signal);
      if (!signal.aborted) {
        retain([...files, ...batch]);
        select(batch[0]);
      }
    });
  }
  function readModels(thenSend?: () => void) {
    void run(async (signal) => {
      const p = await get<ProvidersResponse>("providers", signal);
      if (signal.aborted) return;
      if (!p?.roles?.models) {
        update(null);
        throw Error(
          t(
            "Нет ответа от Провайдеров. Проверьте подключение или выберите DEMO.",
            "Providers unavailable. Check your connection or select DEMO.",
          ),
        );
      }
      update(p);
      if (thenSend) {
        const check = modelList(p, gpuGuard(f, Date.now())).find((m) => m.key === model);
        if (!check || check.reason)
          throw Error(t("Выбранная модель недоступна. Выберите DEMO.", "Model unavailable. Choose DEMO."));
        thenSend();
      } else warn(t("Каталог обновлён. Модели не запускались.", "Catalog refreshed. No models ran."));
    });
  }
  const submit = () => {
    const q = text.trim();
    if (
      disabled ||
      !q ||
      (mode === "director" && text.length > 100) ||
      mode === "think" ||
      mode === "research"
    )
      return;
    const forward = () =>
      send(mode === "director" ? "AI Director: " + q : mode === "workflow" ? "Workflow: " + q : q);
    if (model) readModels(forward);
    else forward();
  };

  const edit = t("Настройки запроса", "Request settings");
  return (
    <section
      className="composer"
      aria-label="Factory AI"
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => {
        e.preventDefault();
        add(Array.from(e.dataTransfer.files));
      }}
      onKeyDown={(e) => {
        if (e.key !== "Escape") return;
        if (busy || selected || settings) {
          e.preventDefault();
          e.stopPropagation();
          if (busy) stop();
          else if (selected) select(undefined);
          else expand(false);
          area.current?.focus();
        }
      }}
    >
      <textarea
        ref={area}
        data-first={!home || undefined}
        aria-label={home ? t("Задача для Copilot", "Brief for Copilot") : t("Запрос", "Request")}
        value={text}
        readOnly={disabled}
        rows={2}
        maxLength={mode === "director" ? 100 : 700}
        onChange={(e) => {
          warn("");
          type(e.currentTarget.value);
        }}
        onPaste={(e) => {
          if (e.clipboardData.files.length) {
            e.preventDefault();
            add(Array.from(e.clipboardData.files));
          }
        }}
        placeholder={
          mode === "director"
            ? t("Кто в кадре и что происходит?", "Who's on screen and what happens?")
            : home
              ? t("Например, ежедневные Shorts про автомобили", "Try daily Shorts about cars")
              : t("Опишите задачу без ключей и паролей", "Describe the task without credentials")
        }
        onKeyDown={(e) => {
          if (
            e.key === "Enter" &&
            !e.shiftKey &&
            !e.nativeEvent.isComposing &&
            !matchMedia("(pointer:coarse)").matches
          ) {
            e.preventDefault();
            submit();
          }
        }}
      />
      {files.length > 0 && (
        <div className="localFiles">
          {files.map((file, i) => {
            const Icon = file.type.startsWith("image")
              ? ImageIcon
              : file.type.startsWith("video")
                ? Film
                : file.type.startsWith("audio")
                  ? AudioLines
                  : FileText;
            return (
              <div key={i}>
                <button
                  aria-expanded={file === selected}
                  onClick={() => select(file === selected ? undefined : file)}
                >
                  <Icon />
                  <span>{file.name}</span> <small>{Math.ceil(file.size / 1024)} KB</small>
                </button>
                <button
                  disabled={disabled}
                  aria-label={t("Убрать ", "Remove ") + file.name}
                  onClick={() => {
                    retain(files.filter((x) => x !== file));
                    if (file === selected) select(undefined);
                    area.current?.focus();
                  }}
                >
                  <X />
                </button>
              </div>
            );
          })}
          {selected && active && <LocalView key={files.indexOf(selected)} file={selected} />}
          <small>{label}</small>
        </div>
      )}
      <div className="composeTools">
        <input
          hidden
          ref={fileInput}
          type="file"
          accept={formats.join(",")}
          multiple
          disabled={disabled}
          onChange={(e) => {
            const batch = Array.from(e.target.files ?? []);
            e.target.value = "";
            add(batch);
          }}
        />
        <button
          className="attach"
          title={t("Свои файлы · до 8 МБ", "Owned files · up to 8 MB")}
          aria-label={t("Прикрепить локальный файл", "Attach local file")}
          disabled={disabled || files.length >= 3}
          onClick={() => fileInput.current?.click()}
        >
          <Paperclip />
        </button>
        <select
          aria-label={t("Режим запроса", "Request mode")}
          disabled={disabled}
          value={mode}
          onChange={(e) => {
            choose(e.target.value as Mode);
            warn("");
          }}
        >
          {Object.entries(modes).map(([v, name]) => (
            <option key={v} value={v} disabled={v === "think" || v === "research"}>
              {name}
              {v === "think" || v === "research" ? t(" · нет инструмента", " · unavailable") : ""}
            </option>
          ))}
        </select>
        <button
          className="options"
          aria-expanded={settings}
          title={edit}
          aria-label={edit}
          onClick={() => expand(!settings)}
        >
          <SlidersHorizontal />
        </button>
        {busy ? (
          <button
            key="abort"
            autoFocus
            className="action"
            data-abort
            onClick={stop}
            aria-label={t("Остановить", "Stop")}
          >
            <Square />
          </button>
        ) : (
          <button
            key="submit"
            className="action"
            data-send
            onClick={submit}
            disabled={disabled || !text.trim() || (mode === "director" && text.length > 100)}
            aria-label={t("Предложить", "Propose")}
          >
            <span>{t("Предложить", "Propose")}</span>
            <ArrowUp />
          </button>
        )}
      </div>
      {mode === "director" && (
        <small>
          {t(
            "Режиссёрский план · 3 × 5 с. Идея до 100 знаков.",
            "Director brief · 3 × 5 s. Idea up to 100 characters.",
          )}
        </small>
      )}
      {settings && (
        <div className="composePrefs">
          <label>
            {t("Контент-аккаунт", "Content account")}
            <select
              data-owner
              value={a.slug}
              disabled={disabled}
              onChange={(e) => {
                const dest = accounts.find((x) => x.slug === e.target.value);
                if (dest && confirmChange()) switchTo(dest.slug);
              }}
            >
              {accounts.map((x) => (
                <option key={x.id} value={x.slug}>
                  {x.name} · {x.language.toUpperCase()}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t("Проект", "Project")}
            <select
              data-project
              value={s.current}
              disabled={disabled}
              onChange={(e) => {
                const item = s.items.find((x) => !x.draft.archived && x.draft.uid === e.target.value);
                if (item && item !== flow && confirmChange() && store({ ...s, current: item.draft.uid }))
                  board();
              }}
            >
              {s.items
                .filter((x) => !x.draft.archived)
                .map((x) => (
                  <option value={x.draft.uid} key={x.draft.uid}>
                    {x.draft.name}
                  </option>
                ))}
            </select>
          </label>
          <label>
            {t("Модель · проверка доступности", "Model · availability check")}
            <select
              data-model
              value={model}
              disabled={disabled}
              onChange={(e) => {
                prefer(e.target.value);
                warn("");
              }}
            >
              <option value="">{t("DEMO · без модели", "DEMO · no model")}</option>
              {model && !candidate && (
                <option value={model} disabled>
                  UNAVAILABLE
                </option>
              )}
              {list.map((x) => (
                <option key={x.key} value={x.key} disabled={!!x.reason}>
                  {x.provider} · {x.label}
                  {x.reason ? " · " + x.reason : ""}
                </option>
              ))}
            </select>
          </label>
          {online && (
            <button
              className="syncCatalog"
              disabled={disabled}
              onClick={() => readModels()}
              aria-label={t("Обновить модели", "Refresh models")}
            >
              <RotateCw />
            </button>
          )}
          <small>
            {online
              ? t(
                  "Только каталог Factory. Чат работает в DEMO. Платные модели и непроверенные исполнители отключены.",
                  "Factory catalog only. Chat runs in DEMO. Paid and unverified tools are disabled.",
                )
              : t(
                  "Нет связи с Providers. Доступен только текстовый DEMO.",
                  "Providers offline. Only the text demo is available.",
                )}
          </small>
          <small>
            {t(
              "До трёх своих файлов по 8 МБ. Только просмотр на этом устройстве.",
              "Up to three owned files of 8 MB each. Preview on this device only.",
            )}
          </small>
        </div>
      )}
      {model && !settings && (
        <small>
          {candidate?.label ?? "UNAVAILABLE"} · {t("только проверка", "check only")}
        </small>
      )}
      {error && <small role="status">{error}</small>}
    </section>
  );
}
