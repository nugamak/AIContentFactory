import { Badge } from "./primitives";

type Verdict = "FIT" | "LIMITED" | "NO_FIT" | "UNKNOWN";
type Profile = {
  id: string; verdict: Verdict; reason: string; threshold_mib: number | null;
  quantization?: string; context_tokens?: number; weights_bytes?: number; kv_estimate_bytes?: number; reference_commit_mib?: number;
  width?: number; height?: number;
};
export type Advice = {
  sample: {
    checked_at: string; gpu: string | null; total_mib: number | null; free_mib: number | null;
    margin_mib: number; room_mib: number | null; ram_available_mib: number | null; occupancy: string;
    windows_commit_available_mib?: number | null;
  };
  profiles: Profile[];
};

export function LocalAdvice({ advice, ru }: { advice: Advice; ru: boolean }) {
  const { sample: s, profiles } = advice;
  const t = (a: string, b: string) => ru ? a : b;
  const unknown = t("нет данных", "unknown");
  const mib = (n: number | null) => n == null ? unknown : n + " MiB";
  const labels: Record<Verdict, string> = {
    FIT: t("Порог VRAM пройден", "Meets VRAM threshold"),
    LIMITED: t("Ограничено", "Limited"),
    NO_FIT: t("Не подходит сейчас", "Unavailable now"),
    UNKNOWN: t("Недостаточно данных", "Insufficient data"),
  };
  const reasons: Record<string, string> = {
    GPU_DISABLED: t("Откройте Factory с локальной GPU или используйте готовые материалы.",
      "Start Factory with local GPU enabled or use prepared material."),
    PROFILE: t("Сверьте файлы и профиль. Доступность модели не подтверждена.",
      "Check the profile and files. Model availability is unverified."),
    OCCUPIED: t("Дождитесь очереди или используйте готовые материалы.",
      "Wait for the queue or use prepared material."),
    TELEMETRY: t("Не удалось подтвердить свободную память или состояние очереди. Повторите проверку.",
      "Could not verify available memory or queue state. Check again."),
    WORKSPACE: t("Размер буферов llama.cpp пока неизвестен. Можно использовать сохранённый сценарий.",
      "llama.cpp buffer use is unknown. A saved script is an alternative."),
    CAPACITY: t("Порог выше объёма GPU с учётом запаса. Выберите более лёгкий профиль или готовый дубль.",
      "The threshold exceeds GPU capacity after the reserve. Choose a smaller profile or an existing take."),
    FREE_VRAM: t("Сейчас мало свободной VRAM. Дождитесь завершения задач или выберите готовый дубль.",
      "Low free VRAM. Wait for other jobs or use an existing take."),
    THRESHOLD_ONLY: t("Оценка по порогу профиля. Скорость и пиковая память не измерены.",
      "Profile threshold only. Speed and peak memory are unmeasured."),
  };
  const occupied = s.occupancy === "BUSY" || s.occupancy === "RECOVERING";
  return <div className="stack-sm" style={{ overflowWrap: "anywhere" }}>
    <small>{s.gpu ?? t("GPU 0 не определена", "GPU 0 unknown")} · <time dateTime={s.checked_at}>
      {new Date(s.checked_at).toLocaleString(ru ? "ru-RU" : "en-GB")}</time></small>
    <small>{t("Свободно", "Free")} · VRAM {mib(s.free_mib)} / {mib(s.total_mib)} · RAM {mib(s.ram_available_mib)}
      <br/>{t("Запас", "Reserve")} {mib(s.margin_mib)} · {t("После запаса", "After reserve")} {mib(s.room_mib)}</small>
    {s.windows_commit_available_mib !== undefined && <small>
      {t("До лимита Windows (commit)", "Windows commit headroom")} · {mib(s.windows_commit_available_mib)}.
      {" "}{t("Это отдельный лимит выделения памяти.", "This is separate from free physical RAM.")}
    </small>}
    {occupied && <small>{t("GPU занята или восстанавливается.", "GPU busy or recovering.")}</small>}
    {profiles.map(p => {
      const weights = p.weights_bytes;
      const kv = p.kv_estimate_bytes;
      const script = weights != null && kv != null;
      return <div key={p.id} className="stack-sm">
        <div className="row wrap">
          <strong>{script ? "Qwen3 8B · " + p.quantization : `Wan · ${p.width} × ${p.height}`}</strong>
          <Badge tone={p.verdict === "FIT" ? "ok" : "warn"}>{labels[p.verdict]}</Badge>
        </div>
        {script ? <small>
          {t("Профиль для русского сценария в JSON", "Russian script in JSON")} · {p.context_tokens} {t("токенов", "tokens")}.
          {" "}{t("По оценке", "Estimated")} · GGUF {(weights / 2**20).toFixed(1)} + KV (FP16) {kv / 2**20} ≈ {((weights + kv) / 2**20).toFixed(1)} MiB.
          {" "}{s.room_mib !== null && (weights + kv) / 2**20 > s.room_mib && t("Уже выше остатка после запаса. ", "Already above the remaining budget. ")}
          {t("Это не замер VRAM. Скорость и вызов инструментов не проверены.",
            "Actual VRAM, speed and tool calling are unverified.")}
        </small> : <small>{t("Порог профиля", "Profile threshold")} · {mib(p.threshold_mib)}</small>}
        {script && p.reference_commit_mib != null && s.windows_commit_available_mib !== undefined && <small>
          {t("Пик commit процесса Qwen в тесте на RTX 3060 Laptop", "Qwen process peak commit in an RTX 3060 Laptop test")}
          {" · "}{mib(p.reference_commit_mib)}.{" "}
          {s.windows_commit_available_mib != null && s.windows_commit_available_mib < p.reference_commit_mib
            ? t("Сейчас запас ниже этого пика. Освободите память и проверьте снова.",
              "Headroom is below that peak. Free some memory and check again.")
            : t("Расход на вашем задании может отличаться.", "Your job may use a different amount.")}
        </small>}
        <span>{reasons[p.reason] ?? unknown}</span>
      </div>;
    })}
    <small className="muted">{t("Занятая память, включая Ollama, не прибавляется. Перед запуском очередь проверит GPU заново.",
      "Memory in use, including Ollama, stays reserved. The worker rechecks the GPU before launch.")}</small>
  </div>;
}
