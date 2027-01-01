import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import type { Job, JobState } from "../api/types";
import { Button, ButtonLink, JobStateBadge } from "../components/primitives";
import { useI18n } from "../i18n";
import { accountPath } from "../layout/AccountContext";
import { ResultLink } from "./ExportTarget";
import { ServerIdentity, validServer, type ServerProfile } from "./ServerProfile";

export const MUSE_STAGE = "creative.studio.muse_mock";
export const META_STAGE = "creative.studio.muse";
export const META_ESTIMATE = 1_200_000;
export const museRoot = (slug: string) => "/api/accounts/" + encodeURIComponent(slug) + "/studio/muse";
// Studio and saved workflow versions submit to the same account-scoped document.
export const museDocumentKey = (slug: string, accountId: string | undefined, doc: string | null) =>
  ["muse", slug, accountId, doc] as const;
export const museStudio = (slug: string, server = false) =>
  accountPath(slug, "workflow-studio") + "?view=muse" + (server ? "&server=1" : "");
export const validDoc = (value: string) => typeof value === "string" && /^[a-f0-9]{36}$/.test(value);
export const validDigest = (value: string) => typeof value === "string" && /^[a-f0-9]{64}$/.test(value);
export const validUlid = (value: string | null) => typeof value === "string" && /^[0-9A-HJKMNP-TV-Z]{26}$/.test(value);

export type MuseResult = {
  account_id: string; id: string; job_id: string | null; mode: "MOCK" | "META";
  scenario?: string; estimate_micros?: number; actual_micros?: number | null;
  server?: ServerProfile;
  phase?: string; state?: JobState;
  review?: { run_id: string; item_id: string; edit_version_id: string } | null;
  master?: { id: string; sha256: string } | null;
};

export function validMuseProvider(row: MuseResult) {
  if (row.mode === "MOCK") return row.server === undefined || validServer(row.server);
  return row.mode === "META" && row.server === undefined && row.scenario === "normal" &&
    validUlid(row.job_id) && row.estimate_micros === META_ESTIMATE && row.actual_micros === null;
}

export function verifiedMaster(row: MuseResult) {
  const { review, master } = row;
  return row.state === "COMPLETED" && row.phase === "READY" && review && master &&
    [review.run_id, review.item_id, review.edit_version_id, master.id].every(validUlid) &&
    validDigest(master.sha256) ? { review, master } : null;
}

export function MuseMaster({ slug, row }: { slug: string; row: MuseResult }) {
  const { lang } = useI18n();
  if (row.state !== "COMPLETED") return null;
  const verified = verifiedMaster(row);
  if (!verified) {
    return <span role="alert">{lang === "ru" ? "Мастер не подтверждён. Откройте сохранённую версию ещё раз." :
      "Master not verified. Reopen the saved version."}</span>;
  }
  const { review, master } = verified;
  const target = new URLSearchParams({
    run: review.run_id, clip: review.item_id, exportEdit: review.edit_version_id, exportMaster: master.id,
  });
  return <>
    <strong>{lang === "ru" ? "Мастер готов к проверке" : "Master ready for review"}</strong>
    <small>Review SHA-256 · {master.sha256}</small>
    <div className="row wrap">
      <ResultLink variant="primary" to={accountPath(slug, "review") + "?" + target}>
        {lang === "ru" ? "Открыть мастер в Review" : "Open master in Review"}</ResultLink>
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
  const external = job.stage === META_STAGE;
  const pinned = validDoc(doc) && params.get("account") === slug && params.get("job") === job.id;
  const read = useQuery({
    queryKey: ["muse-receipt", job.account_id, slug, job.id, job.stage, job.state, doc],
    enabled: pinned, retry: false, gcTime: 0, refetchOnMount: "always",
    queryFn: async ({ signal }) => {
      const row = await api<MuseResult>(museRoot(slug) + "/" + doc, "GET", undefined, { signal });
      if (row.mode !== (external ? "META" : "MOCK") || !validMuseProvider(row) ||
          row.account_id !== job.account_id || row.id !== doc || row.job_id !== job.id)
        throw new Error("MUSE_JOB_MISMATCH");
      return row;
    },
  });
  const row = pinned && read.isSuccess && read.isFetchedAfterMount ? read.data : null;
  const label = row?.server ? (ru ? "Мой сервер" : "My server") : row ? "Muse Video 2" : (ru ? "Видео" : "Video");
  return <div className="stack-sm">
    <div className="row wrap"><strong>{external ? "Meta · Muse Video 2" : label + " · MOCK"}</strong><JobStateBadge state={job.state} /></div>
    {row?.server && <ServerIdentity server={row.server} />}
    {pinned && read.isPending && <span role="status">{ru ? "Проверяем версию…" : "Checking version…"}</span>}
    {pinned && read.isError && <>
      <span role="alert">{ru ? "Не удалось подтвердить версию для этого задания." : "Could not verify the version for this job."}</span>
      <div><Button disabled={read.isFetching} onClick={() => void read.refetch()}>
        {ru ? "Обновить состояние" : "Refresh state"}</Button></div>
    </>}
    {row && job.state === "COMPLETED" && <MuseMaster slug={slug} row={row} />}
    {row ? <div><ResultLink to={museStudio(slug, !!row.server) + "&doc=" + doc}>
      {external ? (ru ? "Запрос в Meta" : "Meta request") : (ru ? "Сохранённый тест" : "Saved test")}</ResultLink></div> :
      (!pinned || read.isError) && <MuseAccountLinks slug={slug} external={external}/>}
  </div>;
}

export function MuseAccountLinks({ slug, external }: { slug: string; external: boolean }) {
  const ru = useI18n().lang === "ru";
  return <div className="row wrap">
    <ButtonLink to={museStudio(slug)}>{external ? (ru ? "Сохранённые версии" : "Saved versions") :
      (ru ? "Все тесты аккаунта" : "All account tests")}</ButtonLink>
    {!external && <ButtonLink to={museStudio(slug, true)}>{ru ? "Тесты сервера" : "Server tests"}</ButtonLink>}
  </div>;
}
