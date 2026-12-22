import { useMutation } from "@tanstack/react-query";
import { useRef } from "react";
import { api } from "../api/client";
import { useI18n } from "../i18n";
import { Button } from "./primitives";

type Catalog =
  | { state: "LISTED"; total: number; models: string[] }
  | { state: "KEY_REQUIRED" | "ACCESS_DENIED" | "UNSUPPORTED" | "UNAVAILABLE" | "INVALID_CATALOG" };

export function ModelCatalog({ provider }: { provider: "anymodel" | "ollama" }) {
  const { lang } = useI18n();
  const ru = lang === "ru";
  const local = provider === "ollama";
  const pending = useRef(false);
  const probe = useMutation({ retry: false, mutationFn: () =>
    api<Catalog>(`/api/providers/${provider}/model-catalog`, "POST", undefined,
      { signal: AbortSignal.timeout(10_000) }), onSettled: () => { pending.current = false; } });
  const errors = {
    KEY_REQUIRED: ru ? "Добавьте ключ шлюза через «Настроить»." : "Use Configure to add the gateway key.",
    ACCESS_DENIED: ru ? "Сервис отказал в доступе к каталогу." : "The service denied access to the catalog.",
    UNSUPPORTED: ru ? "У сервиса нет совместимого каталога моделей." : "The service does not expose a compatible model catalog.",
    UNAVAILABLE: local
      ? (ru ? "Сервер Ollama недоступен. Проверьте запуск на 127.0.0.1:11434." : "Ollama is unreachable. Check the server at 127.0.0.1:11434.")
      : (ru ? "Шлюз не ответил успешно. Проверьте адрес и соединение." : "The gateway did not respond successfully. Check its address and connection."),
    INVALID_CATALOG: ru ? "Не удалось проверить формат каталога." : "The catalog format could not be verified.",
  };
  const data = probe.data;
  return <div className="stack-sm">
    <Button size="sm" disabled={probe.isPending} onClick={() => {
      if (pending.current) return;
      pending.current = true;
      probe.mutate();
    }}>{local ? (ru ? "Проверить модели Ollama" : "Check Ollama models") :
      (ru ? "Проверить каталог шлюза" : "Check gateway catalog")}</Button>
    <small className="faint">{ru ? "Проверка читает список моделей. Генерация запускается отдельно." :
      "Reads the model list. Generation is a separate action."}</small>
    <div role="status" aria-atomic="true">{probe.isPending ? (ru ? "Проверяю каталог…" : "Checking catalog…") :
      probe.isError ? (ru ? "Не удалось получить ответ от Factory." : "No response from Factory.") :
      data?.state === "LISTED" ? (ru ? `Моделей в каталоге: ${data.total}.` : `Models in catalog: ${data.total}.`) :
      data && errors[data.state]}</div>
    {data?.state === "LISTED" && data.models.length > 0 && <details>
      <summary>{ru ? "Названия моделей" : "Model names"} ({data.models.length}/{data.total})</summary>
      {local && <small className="muted">{ru
        ? "По названию Ollama нельзя оценить память, русский язык, JSON или вызов инструментов. Для сценария проверьте профиль Qwen в подборе по задаче."
        : "An Ollama tag cannot establish memory use, Russian, JSON or tool support. Check the Qwen script profile in Choose by task."}</small>}
      <ul>{data.models.map((name, i) => <li key={i} style={{ overflowWrap: "anywhere" }}><code>{name}</code></li>)}</ul>
    </details>}
  </div>;
}
