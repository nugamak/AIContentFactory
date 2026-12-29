import { ModelShowcase, roleStatus } from "./ModelShowcase";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Laptop } from "lucide-react";
import { api } from "../api/client";
import type { ProvidersResponse } from "../api/types";
import { useI18n } from "../i18n";
import { money } from "../lib/format";
import { Badge, Button, Card } from "./primitives";

type LocalTask = "voice" | "script" | "video" | "edit";
type Probe = { state?: string; free_mb_required?: number; voices?: Record<string, string> };
type Copy = (ru: string, en: string) => string;

export function LocalCheck({ task, copy }: { task: LocalTask; copy: Copy }) {
  const request = useMutation({
    retry: false,
    mutationFn: () => api<Probe>(`/api/providers/daily-check/${task}`, "POST", undefined,
      { signal: AbortSignal.timeout(18_000) }),
  });
  const result = request.data;
  const requirements = {
    voice: copy("Piper на CPU. Нужны программа, голос ONNX и его JSON. Выберите голос в карточке персонажа.",
      "Piper runs on CPU. It needs the executable, an ONNX voice and its JSON file. Select the voice on the character card."),
    video: copy("Локальный ComfyUI с Wan GGUF и GPU-воркером. Профиль Daily создаёт видеопробу 144 × 256 или 288 × 512 из текста.",
      "Local ComfyUI with Wan GGUF and a GPU worker. Daily creates a 144 × 256 or 288 × 512 preview from text."),
    script: copy("Нужны GPU-воркер, Qwen3 8B Q4 и llama.cpp для Windows с CUDA 12 и AVX2. Проверяются размер и наличие файлов.",
      "Requires a GPU worker, Qwen3 8B Q4 and llama.cpp for Windows with CUDA 12 and AVX2. Checks file presence and size."),
    edit: copy("Локальная сборка на CPU. Нужны FFmpeg, ffprobe и шрифт Inter из комплекта Factory.",
      "Local CPU assembly requires FFmpeg, ffprobe and the Inter font supplied with Factory."),
  };
  const stateText: Record<string, string> = {
    FILES_FOUND: copy("Файлы найдены. Запуск ещё не проверен.", "Files found. Execution is still unverified."),
    GPU_DISABLED: copy("GPU-воркер выключен. Для этого режима нужен профиль с GPU. Вручную можно использовать готовые материалы.",
      "GPU worker disabled. Use a GPU profile for this mode, or import prepared material manually."),
    PORT_REQUIRED: copy("Укажите порт выделенного ComfyUI в локальном профиле.", "Set the dedicated ComfyUI port in the local profile."),
    UNREACHABLE: copy("Очередь ComfyUI недоступна. Проверьте запуск и порт сервиса.", "Could not read the ComfyUI queue. Check the service and its port."),
    LOCAL_ON_DEMAND: copy("Файлы Wan найдены. Factory сверит контрольные суммы и запустит ComfyUI, когда очередь выделит GPU.",
      "Wan files found. Factory will verify the checksums and start ComfyUI when the queue grants GPU access."),
    QUEUE_REACHABLE: copy("Очередь ComfyUI доступна. Модель и узлы ещё не проверены.", "ComfyUI queue reachable. The model and nodes remain unverified."),
    MODEL_REQUIRED: copy("Не найден файл Qwen3 нужного размера. Проверьте версию GGUF.", "Qwen3 is missing or has the wrong size. Check the GGUF version."),
    RUNTIME_REQUIRED: copy("Проверьте локальный путь и сборку llama.cpp.", "Check the local llama.cpp path and build."),
    MISSING_TOOLS: copy("Проверьте наличие FFmpeg и ffprobe в одной папке.", "Check that FFmpeg and ffprobe are in the same folder."),
    FONT_CHANGED: copy("Восстановите Inter из этой версии Factory.", "Restore Inter from this build of Factory."),
    UNREADABLE: copy("Проверьте доступ к локальным файлам.", "Check access to the local files."),
    VERIFIED: copy("SHA-256 совпадает", "SHA-256 verified"),
    CHANGED: copy("Файлы изменились. Восстановите проверенные версии.", "Files changed. Restore the verified versions."),
    MISSING: copy("Проверьте пути к Piper и файлам голоса.", "Check the Piper and voice file paths."),
  };
  const unknown = copy("Не удалось проверить. Повторите проверку.", "Check unavailable. Try again.");
  return <div className="stack-sm">
    <p>{requirements[task]}</p>
    <div className="row wrap">
      <Button size="sm" disabled={request.isPending} onClick={() => request.mutate()}>
        {copy("Проверить без генерации", "Check without generation")}
      </Button>
      <span className="muted">{copy("Без оплаты API", "No API charge")}</span>
    </div>
    <div role="status" aria-atomic="true" className="stack-sm">
      {request.isPending ? copy("Проверяю…", "Checking…") : request.isError ? unknown : result &&
        (task === "voice" && result.voices ? <>
          {Object.entries(result.voices).map(([id, state]) => <div key={id} className="row wrap">
            <Badge tone={state === "VERIFIED" ? "ok" : "warn"}>{id === "piper-denis-ru/1" ? copy("Денис · RU", "Denis · RU")
              : id === "piper-joe-en-us/1" ? copy("Джо · EN", "Joe · EN") : id}</Badge>
            <span>{stateText[state] ?? unknown}</span>
          </div>)}
          <small className="muted">{copy("Сверены файлы программы и голосов. Синтез речи запускается отдельно.",
            "Runtime and voice files checked. Synthesis is a separate action.")}</small>
        </> : <>
          <span>{stateText[result.state ?? ""] ?? unknown}</span>
          {result.free_mb_required != null && <small className="muted">
            {copy("Порог свободной видеопамяти с запасом", "Free VRAM threshold including margin")} · {result.free_mb_required} MiB
          </small>}
        </>)}
    </div>
  </div>;
}

function RoleCheck({ p, role, copy }: { p: ProvidersResponse; role: ProvidersResponse["roles"]["roles"][number]; copy: Copy }) {
  const { t } = useI18n();
  const { provider, model, paid, enabled, compatible, mock, issue, match, key, billing } = roleStatus(p, role, copy);
  const tariff = model?.tariff;
  const { policy } = p.paid_ai;
  const unit = (value: number, currency: string) => money([{ amount_micros: value, currency }]);
  return <div className="stack-sm">
    <div className="row wrap kd-model-status">
      <strong style={{overflowWrap:"anywhere"}}>{provider?.label ?? role.provider} · {model?.label ?? role.model}</strong>
      {issue && <Badge tone={mock && provider?.available ? "demo" : "warn"}>{key ?? issue}</Badge>}
      {billing && <Badge tone="warn">{billing}</Badge>}
      <Badge tone={compatible ? "neutral" : "warn"}>{match}</Badge>
    </div>
    <p>{t.enums.roleText[role.role]} · {copy("Нужна возможность", "Required capability")} · {t.enums.capability[role.required_capability]}</p>
    {!mock && <>
      <p>{tariff ? copy(`За 1 млн токенов по настройкам · вход ${unit(tariff.input, tariff.currency)}, выход ${unit(tariff.output, tariff.currency)}`,
        `Configured per 1M tokens · input ${unit(tariff.input, tariff.currency)}, output ${unit(tariff.output, tariff.currency)}`)
        : paid && !model?.priced
          ? copy("Тариф неизвестен. Без тарифа в USD платный вызов этой модели невозможен.",
            "Rate unknown. Paid calls to this model require a USD rate.")
          : copy("Тариф неизвестен. Стоимость не рассчитана.", "Rate unknown. No available estimate.")}</p>
      {paid && <small>{enabled && copy("Платные запросы включены · ", "Paid calls enabled · ")}
        {copy("Лимит за день", "Daily cap")} {money([policy.daily_cap])} · {copy("за месяц", "monthly")} {money([policy.monthly_cap])}</small>}
      <p className="muted">{paid && !enabled
        ? copy("Без оплаты API можно проверить инструменты Daily на этом ПК. Выберите локальную задачу выше.",
          "To check Daily tools without API charges, select a task under On this PC above.")
        : copy("Совместимость по настройкам не подтверждает доступ к API. Чтение каталога не запускает модель.",
          "Catalog compatibility does not prove API access. Reading the catalog does not run the model.")}</p>
    </>}
    <div className="row wrap">
      <a className="btn" href={`#role-${role.role}`}>{copy("Выбрать модель", "Choose model")}</a>
      {role.provider === p.gateway.id && <a className="btn" href="#provider-gateway">{copy("К проверке шлюза", "Go to gateway check")}</a>}
    </div>
  </div>;
}

export function TaskSetup({ p }: { p: ProvidersResponse }) {
  const { lang, t } = useI18n();
  const copy: Copy = (ru, en) => lang === "ru" ? ru : en;
  const [task, select] = useState("voice");
  const role = p.roles.roles.find(item => item.role === task);
  return <Card title={copy("Подбор по задаче", "Choose by task")} icon={<Laptop />}>
    <div className="stack-sm">
      <ModelShowcase p={p} value={task} choose={select}/>
      <label className="field">{copy("Что вы хотите сделать?", "What would you like to do?")}
        <select className="select" value={task} onChange={event => select(event.target.value)} style={{width:"100%", minWidth:0}}>
          <optgroup label={copy("На этом ПК · Daily", "On this PC · Daily")}>
            <option value="voice">{copy("Озвучить реплики", "Voice dialogue")}</option>
            <option value="script">{copy("Предложить сценарий", "Suggest a script")}</option>
            <option value="video">{copy("Создать видеодубль", "Generate a take")}</option>
            <option value="edit">{copy("Собрать видео", "Assemble video")}</option>
          </optgroup>
          <optgroup label={copy("Роли ИИ · внешние модели и тесты", "AI roles · external models and tests")}>
            {p.roles.roles.map(r => <option value={r.role} key={r.role}>{t.enums.role[r.role]}</option>)}
          </optgroup>
        </select>
      </label>
      {role ? <RoleCheck p={p} role={role} copy={copy} /> : <LocalCheck key={task} task={task as LocalTask} copy={copy} />}
    </div>
  </Card>;
}
