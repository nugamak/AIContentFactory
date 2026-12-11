import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api, errorMessage } from "../api/client";
import { accountPath } from "../layout/AccountContext";
import { useLocalCopy } from "./socialTools";

type Episode = {job_id: string; state: string; entry_id: string; reason?: string | null; scenes?: Record<string, string|null>;
  progress?: {phase: string; review?: {run_id: string; item_id: string}; master?: string}};

export function DailyEpisodes({root, slug}: {root: string; slug: string}) {
  const t = useLocalCopy();
  const jobs = useQuery({queryKey:["daily-episodes",root], retry:false, refetchInterval:4000,
    queryFn:({signal})=>api<{episodes:Episode[]}>(root+"/episodes","GET",undefined,{signal})});
  const phases:Record<string,string> = {
    SCRIPT:t("Сценарий","Script"), SCENES:t("Генерация сцен","Scene generation"),
    DIALOGUE:t("Озвучивание","Dialogue"), ASSEMBLY:t("Сборка","Assembly"), MASTER:t("Проверка master","Master QA"),
    READY:t("Готово к ручной проверке","Ready for human review"),
  };
  return <section aria-label={t("Автоматические выпуски","Automatic episodes")} className="stack-sm">
    {jobs.error && <p role="alert">{errorMessage(jobs.error)}</p>}
    {!!jobs.data?.episodes.length && <Link to="/queue">{t("Открыть очередь заданий","Open job queue")}</Link>}
    {jobs.data?.episodes.map(job => {
      const current = job.progress;
      const scenes = Object.values(job.scenes ?? {});
      return <div key={job.job_id} className="stack-sm">
        <p role="status">{phases[current?.phase ?? "SCRIPT"]} · {job.state}</p>
        {scenes.length > 0 && <p>{t("Технически проверено сцен","Technically verified shots")} {scenes.filter(s=>s==="COMPLETED").length} / 3</p>}
        {job.reason && <small>{job.reason}</small>}
        {current?.review && current.master && <Link to={accountPath(slug,"review")+"?"+new URLSearchParams({
          run:current.review.run_id, clip:current.review.item_id,
        })}>{t("Открыть выпуск в Review","Open episode in Review")}</Link>}
      </div>;
    })}
  </section>;
}
