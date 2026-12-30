import type { Account, Job, ProvidersResponse } from "../api/types";
import type { ReviewRun } from "../review/types";
import type { Hub } from "../pages/socialTypes";
import type { Kind, Text } from "./graph";

export type Profile = Pick<Account, "name" | "id" | "slug" | "language" | "timezone" | "status" | "budgets">;
export type Feed = {
  account: Profile;
  accounts: Profile[];
  live: boolean;
  counts?: Record<string, number>;
  jobs?: Job[];
  runs?: ReviewRun[];
  providers?: ProvidersResponse;
  hub?: Hub;
  session?: {
    daily: { enabled: boolean; automatic: boolean; time: string; timezone: string } | null;
    session: { workers: string[]; paused: boolean; cycle: boolean };
  };
};
export function library(t: Text) {
  return [
    {
      name: t("Творческие инструменты", "Creative tools"),
      items: [
        ["workspace", "Factory Agent"],
        ["workspace?tab=skills", t("Сценарии", "Skills")],
        ["workspace?tab=models", t("Модели", "Models")],
        ["workspace?tab=projects", t("Проекты", "Projects")],
        ["creative-library", t("Творческая библиотека", "Creative library")],
        ["daily", t("Ежедневные выпуски", "Daily production")],
        ["autopilot", t("Автопилот", "Autopilot")],
        ["discovery", t("Поиск контента", "Discovery")],
        ["avatar", t("Студия аватаров", "Avatar studio")],
        ["review", t("Студия клипов", "Clips & Editor") + " · Review"],
        ["content", t("Библиотека видео", "Content library")],
        ["branding", t("Фирменный стиль", "Branding")],
      ],
    },
    {
      name: t("Аккаунт и публикации", "Account and publishing"),
      items: [
        ["/accounts", t("Все аккаунты", "All accounts")],
        ["overview", t("Обзор и загрузка видео", "Overview and import")],
        ["platforms", t("Площадки", "Platforms")],
        ["schedule", t("Расписание", "Schedule")],
        ["budget", t("Бюджет", "Budget")],
        ["settings", t("Параметры аккаунта", "Account settings")],
        ["social", t("Публикации", "Social Hub")],
        ["/connections", t("Подключения", "Connections")],
        ["/connections/batch", t("Групповая настройка", "Batch setup")],
      ],
    },
    {
      name: t("Система", "System"),
      items: [
        ["/", t("Обзор фабрики", "Factory dashboard")],
        ["/queue", t("Очередь", "Queue")],
        ["/providers", t("Провайдеры", "Providers")],
        ["/workers", t("Воркеры и GPU", "Workers & GPU")],
        ["/costs", t("Расходы", "Costs")],
        ["/logs", t("Журнал", "Logs")],
        ["/security", t("Безопасность", "Security")],
        ["/settings", t("Настройки Factory", "Factory settings")],
        ["/access", t("Личный кабинет · демо", "My plan · demo")],
      ],
    },
  ] as { name: string; items: [string, string][] }[];
}
export function route(feed: Feed, path: string) {
  if (!feed.live) return undefined;
  return path.startsWith("/") ? path : "/a/" + encodeURIComponent(feed.account.slug) + "/" + path;
}
export const tools: Record<Kind, string> = {
  assembly: "daily",
  finalize: "daily",
  idea: "workspace",
  generate: "/providers",
  script: "creative-library",
  frames: "creative-library",
  video: "daily",
  voice: "daily",
  edit: "daily",
  source: "overview",
  asr: "overview",
  shorts: "review",
  captions: "review",
  scene: "overview",
  animate: "overview",
  render: "overview",
  ffmpeg: "review",
  review: "review",
};
export function readiness(kind: Kind, f: Feed, t: Text) {
  switch (kind) {
    case "generate":
      return t("После проверки схемы выберите подключённую модель для имитации. Внешних запросов нет.",
        "Validate the graph to choose a connected model for the offline test. No external requests.");
    case "assembly":
      return t("После проверки выберите готовую сборку этого аккаунта.", "Choose a completed edit for this account after validation.");
    case "finalize":
      return t("Локальный звук AAC. Видеоряд сохраняется.", "Local AAC audio. The video stream is preserved.");
    case "scene":
    case "animate":
    case "render":
      return t(
        "Адаптера Blender нет. Создайте MP4 вне Factory и импортируйте с правами.",
        "No Blender adapter. Render an MP4 externally and import it with rights.",
      );
    case "source":
    case "asr":
    case "shorts":
      return t(
        "Права, язык ASR и доступность модели проверяются при импорте в Factory.",
        "Confirm rights, ASR language and model availability during Factory import.",
      );
    case "video":
    case "frames":
      return !f.session
        ? t("Состояние локального сеанса неизвестно.", "Local session status unknown.")
        : f.session.session.paused
          ? t("Сеанс приостановлен.", "Session paused.")
          : !f.session.session.workers.includes("GPU")
            ? t("GPU-воркер не активен в этом сеансе.", "No GPU worker active in this session.")
            : t(
                "GPU-воркер включён. Модель и память проверит Daily.",
                "GPU worker enabled. Daily checks weights and memory.",
              );
    case "voice":
      return t(
        "Голос Piper проверяется в Daily. Можно добавить свой WAV.",
        "Daily checks Piper. A supplied WAV is also supported.",
      );
    case "script":
      return (
        t("Маршрутизация текста", "Text routing") +
        " · " +
        (f.providers?.routing_mode.mode ?? "—") +
        t(". Доступ к модели требует проверки.", ". Model access requires verification.")
      );
    case "review":
      return t(
        "Решение принимает человек в Review после просмотра точного master.",
        "A person decides in Review after watching the exact master.",
      );
    case "idea":
      return t(
        "Тема и до трёх действий, по 100 знаков на строку. Черновик хранится в этом браузере.",
        "One topic and up to three actions, 100 characters per line. Drafts are local to this browser.",
      );
    default:
      return t(
        "Параметры черновика проверит штатный редактор Factory.",
        "Confirm these draft settings in the existing Factory editor.",
      );
  }
}
