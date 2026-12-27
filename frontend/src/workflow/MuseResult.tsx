import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import type { Job, JobState } from "../api/types";
import { Button, ButtonLink, JobStateBadge } from "../components/primitives";
import { useI18n } from "../i18n";
import { accountPath } from "../layout/AccountContext";

export const MUSE_STAGE = "creative.studio.muse_mock";
export const museRoot = (slug: string) => "/api/accounts/" + encodeURIComponent(slug) + "/studio/muse";
export const museStudio = (slug: string) => accountPath(slug, "workflow-studio") + "?view=muse";
export const validDoc = (value: string) => /^[a-f0-9]{36}$/.test(value);

export type MuseResult = {
  account_id: string; id: string; job_id: string | null; mode: "MOCK";
  phase?: string; state?: JobState;
  review?: { run_id: string; item_id: string; edit_version_id: string } | null;
  master?: { id: string; sha256: string } | null;
};

const ulid = /^[0-9A-HJKMNP-TV-Z]{26}$/;
export function MuseMaster({ slug, row }: { slug: string; row: MuseResult }) {
  const { lang } = useI18n();
  const { review, master } = row;
  if (row.state !== "COMPLETED") return null;
  if (row.phase !== "READY" || !review || !master ||
      ![review.run_id, review.item_id, review.edit_version_id, master.id].every(id => ulid.test(id)) ||
      !/^[a-f0-9]{64}$/.test(master.sha256)) {
    return <span role="alert">{lang === "ru" ? "Мастер не подтверждён. Откройте сохранённый тест ещё раз." :
      "Master not verified. Reopen the saved test."}</span>;
  }
  const target = new URLSearchParams({
    run: review.run_id, clip: review.item_id, exportEdit: review.edit_version_id, exportMaster: master.id,
  });
  return <>
    <strong>{lang === "ru" ? "Мастер готов к проверке" : "Master ready for review"}</strong>
    <small>Review SHA-256 · {master.sha256}</small>
    <div className="row wrap">
      <ButtonLink variant="primary" to={accountPath(slug, "review") + "?" + target}>
        {lang === "ru" ? "Открыть мастер в Review" : "Open master in Review"}</ButtonLink>
      <a className="btn" download={master.id + ".mp4"}
        href={"/api/accounts/" + encodeURIComponent(slug) + "/content-items/" + review.item_id + "/approval-renders/" + master.id}>
        {lang === "ru" ? "Скачать MP4" : "Download MP4"}</a>
    </div>
  </>;
}

// Queue deliberately omits Muse receipts. A URL may point to a document but never identifies a master.
export function MuseJobResult({ job, slug }: { job: Job; slug: string }) {
  const { lang } = useI18n();
  const ru = lang === "ru";
  const [params] = useSearchParams();
  const doc = params.get("museDoc") ?? "";
  const pinned = validDoc(doc) && params.get("account") === slug && params.get("job") === job.id;
  const read = useQuery({
    queryKey: ["muse-receipt", job.account_id, slug, job.id, job.state, doc],
    enabled: pinned, retry: false, gcTime: 0, refetchOnMount: "always",
    queryFn: async ({ signal }) => {
      const row = await api<MuseResult>(museRoot(slug) + "/" + doc, "GET", undefined, { signal });
      if (row.mode !== "MOCK" || row.account_id !== job.account_id || row.id !== doc || row.job_id !== job.id)
        throw new Error("MUSE_JOB_MISMATCH");
      return row;
    },
  });
  const row = pinned && read.isSuccess && read.isFetchedAfterMount ? read.data : null;
  return <div className="stack-sm">
    <div className="row wrap"><strong>Muse Video 2 · MOCK</strong><JobStateBadge state={job.state} /></div>
    {pinned && read.isPending && <span role="status">{ru ? "Проверяем версию…" : "Checking version…"}</span>}
    {pinned && read.isError && <>
      <span role="alert">{ru ? "Не удалось подтвердить версию для этого задания." : "Could not verify the version for this job."}</span>
      <div><Button disabled={read.isFetching} onClick={() => void read.refetch()}>
        {ru ? "Обновить состояние" : "Refresh state"}</Button></div>
    </>}
    {row && job.state === "COMPLETED" && <MuseMaster slug={slug} row={row} />}
    {row ? <div><ButtonLink to={museStudio(slug) + "&doc=" + doc}>
      {ru ? "Сохранённый тест" : "Saved test"}</ButtonLink></div> :
      (!pinned || read.isError) && <div><ButtonLink to={museStudio(slug)}>
        {ru ? "Все тесты аккаунта" : "All account tests"}</ButtonLink></div>}
  </div>;
}
