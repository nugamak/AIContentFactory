import { Clapperboard } from "lucide-react";
import { ButtonLink, Card } from "../components/primitives";
import { ErrorState } from "../components/states";
import { useI18n } from "../i18n";
import { accountPath, useCurrentAccount } from "../layout/AccountContext";
import { useReviewInbox } from "./hooks";
import { reviewCopy } from "./messages";

export function ReviewLibraryBridge() {
  const { slug } = useCurrentAccount();
  const { lang } = useI18n();
  const c = reviewCopy(lang);
  const inbox = useReviewInbox(slug);
  if (inbox.isError) return <ErrorState error={inbox.error} compact onRetry={() => void inbox.refetch()} />;
  const items = inbox.data?.runs.flatMap(run => run.items);
  return <Card title={c.reviewCandidates} icon={<Clapperboard />} actions={slug ? <ButtonLink to={accountPath(slug, "review")}>{c.openReview}</ButtonLink> : undefined}>
    <p>{c.libraryScope}</p>
    <dl className="review-library-counts" aria-label={c.reviewCandidates}>
      <div><dt>{c.candidates}</dt><dd>{items?.length ?? "…"}</dd></div>
      <div><dt>{c.pendingReview}</dt><dd>{items?.filter(i => i.reviewable && i.review_state === "NEW").length ?? "…"}</dd></div>
      <div><dt>{c.approvedClips}</dt><dd>{items?.filter(i => i.review_state === "APPROVED").length ?? "…"}</dd></div>
      <div><dt>{c.readyMasters}</dt><dd>{items?.filter(i => i.approval_render.state === "READY").length ?? "…"}</dd></div>
    </dl>
    <p className="review-muted">{c.libraryRights}</p>
  </Card>;
}
