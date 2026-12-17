import { AlertCircle, ArrowRight, ListOrdered, RotateCcw } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type { JobState } from "../api/types";
import { Badge, ButtonLink, JobStateBadge, SkeletonRows } from "../components/primitives";
import { EmptyState, ErrorState } from "../components/states";
import { useI18n } from "../i18n";
import { accountPath } from "../layout/AccountContext";
import { useLocalCopy } from "./socialTools";

type Episode = {
  job_id: string;
  continuity?: string;
  topic?: string;
  appearance?: { version: string; description: string };
  state: JobState;
  reason?: string | null;
  scenes?: Record<string, JobState | null>;
  progress?: { phase?: string; review?: { run_id: string; item_id: string }; master?: string };
};

const FAILURES: readonly JobState[] = ["FAILED", "DEAD_LETTER"];

function useEpisodeGuidance() {
  const t = useLocalCopy();
  return {
    EPISODE_DIALOGUE_TOO_LONG: t("Реплика длиннее 5 секунд даже в обычном темпе. Генерация видео не началась. Сократите реплику для ручной сборки.", "A line exceeds five seconds even at normal speed. No video was generated. Shorten it for manual assembly."),
    EPISODE_DIALOGUE_CHANGED: t("Запись не соответствует сохранённой сцене. Проверьте версию плана и озвучку.", "A recording no longer matches the saved shot. Check the storyboard revision and voice."),
    EPISODE_INTERPOLATION_UNAVAILABLE: t("FFmpeg не поддерживает плавное движение. Для следующего выпуска выберите профиль «Движение и дикция».", "FFmpeg lacks motion interpolation. Select Motion and diction for the next episode."),
    EPISODE_SOURCE_CHANGED: t("Исходный дубль изменился или его права отозваны. Проверьте материалы выпуска.", "An earlier take changed or lost its permission. Check the episode inputs."),
    EPISODE_PROFILE_PAUSED: t("Профиль приостановлен. Включите и сохраните тот же профиль, чтобы продолжить.", "The profile is paused. Enable and save the same profile to continue."),
    EPISODE_LOCAL_GPU_REQUIRED: t("Ожидание GPU. Проверьте GPU-воркер и доступность локального ComfyUI. Задание продолжит попытки из очереди.", "Waiting for a GPU. Check the GPU worker and local ComfyUI. The queued job will retry."),
    EPISODE_PINNED_PIPER_REQUIRED: t("Для этой версии персонажа нужен настроенный голос Piper. Проверьте голос в творческой библиотеке.", "The pinned character revision needs a configured Piper voice. Check the voice in Creative Library."),
    EPISODE_UNSUPPORTED_TEMPLATE: t("Нужна русскоязычная вертикальная раскадровка с одним вымышленным персонажем и тремя сценами по 5 секунд.", "Choose a Russian-language vertical storyboard with one fictional character and three five-second shots."),
    EPISODE_POLICY_CHANGED: t("Настройки изменились после запуска. Проверьте сохранённое задание и доступные дубли в очереди перед продолжением.", "The profile changed after the run started. Inspect the saved job and available takes before continuing."),
    EPISODE_MASTER_FAILED: t("Мастер не прошёл техническую проверку. Откройте очередь, чтобы посмотреть результат сборки и причину.", "The master did not pass technical checks. Open Queue to inspect the assembly result and the reason."),
  };
}

export function DailyEpisodes({ root, slug, automatic, launchBlocked }: {
  root: string; slug: string; automatic: boolean; launchBlocked: boolean;
}) {
  const t = useLocalCopy();
  const { t: messages } = useI18n();
  const guidance = useEpisodeGuidance();
  const jobs = useQuery({
    queryKey: ["daily-episodes", root], retry: false, refetchInterval: 4000,
    queryFn: ({ signal }) => api<{ episodes: Episode[] }>(root + "/episodes", "GET", undefined, { signal }),
  });
  const phases = [
    ["SCRIPT", t("Сценарий", "Script")],
    ["SCENES", t("Генерация сцен", "Scene generation")],
    ["DIALOGUE", t("Озвучивание", "Dialogue")],
    ["ASSEMBLY", t("Сборка", "Assembly")],
    ["MASTER", t("Проверка мастера", "Master QA")],
    ["READY", t("Готово к ручной проверке", "Ready for human review")],
  ];
  const title = t("Автоматические выпуски", "Automatic episodes");
  if (!automatic && !jobs.data?.episodes.length) return null;

  return <section aria-label={title} className="daily-episodes stack-sm">
    <h3>{title}</h3>
    {jobs.isPending && <SkeletonRows rows={2} />}
    {jobs.isError && <ErrorState compact error={jobs.error} onRetry={() => void jobs.refetch()} />}
    {jobs.data?.episodes.length === 0 && <EmptyState compact title={t("Выпусков пока нет", "No episodes yet")}>
      {!launchBlocked && t("Выберите дату и создайте первый выпуск или дождитесь времени по расписанию.", "Choose a date and create the first episode, or wait for its scheduled time.")}
    </EmptyState>}
    {jobs.data?.episodes.map(job => {
      const progress = job.progress;
      const phase = phases.find((item) => item[0] === progress?.phase);
      const scenes = Object.values(job.scenes ?? {});
      const completed = scenes.filter(state => state === "COMPLETED").length;
      const failed = FAILURES.includes(job.state);
      const reason = job.reason && Object.hasOwn(guidance, job.reason)
        ? guidance[job.reason as keyof typeof guidance] : null;
      const review = progress?.review && progress.master
        ? accountPath(slug, "review") + "?" + new URLSearchParams({ run: progress.review.run_id, clip: progress.review.item_id }) : null;
      return <article key={job.job_id} className="daily-episode stack-sm">
        <div className="daily-episode__heading" role="status" aria-atomic="true">
          <strong>{phase?.[1] ?? t("Подготовка выпуска", "Preparing episode")}</strong>
          <JobStateBadge state={job.state} />
        </div>
        {job.continuity && <p>{t("Связанные сцены", "Connected shots")} · {job.topic}</p>}
        {job.appearance && <p>{t("Внешность", "Appearance")} · {job.appearance.description}</p>}
        {!!scenes.length && <div className="daily-episode__progress">
          <label>
            <span>{t("Технически проверено сцен", "Technically verified shots")} {completed} / 3</span>
            <progress value={completed} max={3} />
          </label>
          <ul className="daily-episode__shots">
            {scenes.map((state, index) => <li key={index}>
              <span>{t("Сцена", "Shot")} {index + 1}</span>
              {state ? <JobStateBadge state={state} /> : <Badge>{messages.enums.jobState.QUEUED}</Badge>}
            </li>)}
          </ul>
        </div>}
        {(reason || failed) && <p className="daily-episode__reason">
          {failed ? <AlertCircle aria-hidden /> : <RotateCcw aria-hidden />}
          <span>{reason ?? t("Выпуск остановился. Проверьте этап и сохранённые результаты в очереди.", "The episode stopped. Check the stage and retained results in Queue.")}</span>
        </p>}
        {failed && job.reason && <details>
          <summary>{t("Код ошибки", "Error code")}</summary><code translate="no">{job.reason}</code>
        </details>}
        <div className="btn-row">
          {review && <ButtonLink to={review} variant="primary" icon={<ArrowRight aria-hidden />}>
            {t("Открыть выпуск в Review", "Open episode in Review")}
          </ButtonLink>}
          <ButtonLink to={"/queue?" + new URLSearchParams({ account: slug })} variant={review ? "ghost" : "default"} icon={<ListOrdered aria-hidden />}>
            {t("Открыть очередь заданий", "Open job queue")}
          </ButtonLink>
        </div>
      </article>;
    })}
  </section>;
}
