import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Check, CirclePlay, Film, History as HistoryIcon, RefreshCw, Save, Scissors, Undo2, X } from "lucide-react";
import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { useLocation, useNavigationType, useSearchParams } from "react-router-dom";
import { api, ApiError, downloadSrt, errorMessage } from "../api/client";
import { useRunAnnouncement } from "../components/RunAnnouncement";
import { PageHeader } from "../components/PageHeader";
import { Badge, Button, ButtonLink, Card, SkeletonRows } from "../components/primitives";
import { EmptyState, ErrorState } from "../components/states";
import { useI18n } from "../i18n";
import { useCurrentAccount } from "../layout/AccountContext";
import { Transcript } from "../review/Transcript";
import { OpenEditSettings } from "../review/OpenEditSettings";
import { SourceRights } from "../review/SourceRights";
import { OfferCheck } from "../review/OfferCheck";
import { MasterPlaybackCheck } from "../review/MasterPlaybackCheck";
import { ExportOrigin } from "../review/ExportOrigin";
import { PublicationReadiness } from "../review/PublicationReadiness";
import { approvalGuidance, masterApproval } from "../review/approvalGuidance";
import { useReviewInbox, useReviewMobile } from "../review/hooks";
import { reasonText, reviewCopy } from "../review/messages";
import { RunResult } from "../review/RunResult";
import type { ReviewRun } from "../review/types";
import { captionWords, draftOf, isCaptionDraft, isOpenEditDraft, sameOpenEdit, sameCaptionWords, validCaptionWord, REASONS, time, type Draft, type EditView, type History, type RenderStatus, type ReviewItem, type ReviewState, type Version } from "../review/types";
import "../styles/review.css";

type Copy = ReturnType<typeof reviewCopy>;
const tone = (state: string) => state === "APPROVED" || state === "READY" ? "ok" as const : state === "REJECTED" || state === "FAILED" ? "danger" as const : "neutral" as const;
const base = (slug: string) => `/api/accounts/${encodeURIComponent(slug)}`;
function decisionLabel(item: ReviewItem, approval: ReturnType<typeof masterApproval>, c: Copy) {
  if (approval === "previous") return c.previousMaster;
  if (approval === "unknown") return c.unverifiedMaster;
  return c[item.review_state];
}

function ClipDecision({ item, c, approval = masterApproval(item, item.approval_render, item.item_version, item.current_edit_version_id) }:
  { item: ReviewItem; c: Copy; approval?: ReturnType<typeof masterApproval> }) {
  return <Badge tone={approval === "unknown" || approval === "previous" ? "neutral" : tone(item.review_state)}>
    {decisionLabel(item, approval, c)}
  </Badge>;
}

const LONG_WORD_WARNING_US = 8_000_000;
const BOUNDARY_PREROLL_US = 500_000;

function boundaryWarning(c: Copy, first?: EditView["words"][number], last?: EditView["words"][number]) {
  const untimedStart = first && first.start_us === first.end_us;
  const untimedEnd = last && last.start_us === last.end_us;
  if (untimedStart && untimedEnd) return c.untimedBoth;
  if (untimedStart) return c.untimedStart;
  return untimedEnd ? c.untimedEnd : undefined;
}

export function Review() {
  const { slug } = useCurrentAccount();
  return <ReviewAccount key={slug} />;
}

function ReviewAccount() {
  const { slug, account } = useCurrentAccount();
  const { lang } = useI18n();
  const c = reviewCopy(lang);
  const [params, setParams] = useSearchParams();
  const [filter, setFilter] = useState<ReviewState | "ALL">("ALL");
  const [locked, setLocked] = useState<boolean | "rejection">(false);
  const lockMessage = locked === "rejection" ? c.finishRejection : c.saveFirst;
  const [notice, setNotice] = useState("");
  const inbox = useReviewInbox(slug);
  const [showClips, setShowClips] = useState(false);
  const clipToggle = useRef<HTMLButtonElement>(null);
  useEffect(() => { if (!locked) setNotice(""); }, [locked]);
  const runs = inbox.data?.runs ?? [];
  const run = params.has("run") ? runs.find(r => r.id === params.get("run")) : runs[0];
  const items = run?.items.filter(i => filter === "ALL" || i.review_state === filter) ?? [];
  const selected = params.has("clip") ? run?.items.find(i => i.id === params.get("clip")) : items[0];
  const missing = (params.has("run") && !run) || (params.has("clip") && !selected);
  const pinned = !!selected && params.has("exportEdit") && params.get("run") === run?.id &&
    params.get("clip") === selected.id;
  const zeroResult = run?.state === "COMPLETED" && run.counts.reviewable === 0;
  const resultAnnouncement = inbox.isPending || inbox.isError ? "" : missing ? c.missing : zeroResult && run
    ? `${run.title || run.id}. ${c.runCompleted} ${run.counts.items === 0 ? c.runNoClips : c.runNoReviewable}` : "";
  useRunAnnouncement(resultAnnouncement);
  function choose(runId: string, itemId?: string) {
    if (locked) { setNotice(lockMessage); return; }
    if (showClips && itemId && document.activeElement?.closest("#review-clip-list")) clipToggle.current?.focus();
    setNotice(""); setShowClips(false);
    // Re-selecting a clip must not discard the pinned edit, master or playback position.
    if (pinned && run?.id === runId && selected?.id === itemId) return;
    setParams({ run: runId, ...(itemId ? { clip: itemId } : {}) });
  }
  function chooseFilter(next: ReviewState | "ALL") {
    if (pinned && next === filter) return;
    if (locked) { setNotice(lockMessage); return; }
    setFilter(next);
    if (run) choose(run.id);
  }
  return <div className="review-page">
    <PageHeader title={c.title} description={c.subtitle} actions={<Button icon={<RefreshCw />} onClick={() => void inbox.refetch()}>{c.refresh}</Button>} />
    <div className="review-context"><span className="review-eyebrow">{account?.name} / {c.inbox}</span><ButtonLink size="sm" to={"/a/" + slug + "/content"}>{lang === "ru" ? "Библиотека" : "Library"}</ButtonLink></div>
    {inbox.isPending ? <Card><SkeletonRows rows={8} /></Card> : inbox.isError ? <ErrorState error={inbox.error} onRetry={() => void inbox.refetch()} /> :
      !runs.length && !missing ? <EmptyState icon={<Film />} title={c.empty}>{c.emptyText}</EmptyState> : <>
        {runs.length > 0 && <div className="review-toolbar">
          {!zeroResult && <label className="review-mobile-filter">{c.filter}<select aria-label={c.filter} value={filter} onChange={e => chooseFilter(e.target.value as typeof filter)}>{(["ALL", "NEW", "APPROVED", "REJECTED"] as const).map(f => <option key={f} value={f}>{f === "ALL" ? c.all : c[f]}</option>)}</select></label>}
          <label className="review-run">{c.run}<select aria-label={c.run} value={run?.id ?? ""} onChange={e => { if (locked) { setNotice(lockMessage); return; } setFilter("ALL"); choose(e.target.value); }}>
            {missing && !run && <option value="">—</option>}
            {runs.map(r => <option key={r.id} value={r.id}>{r.title || r.id} · {r.counts.items}</option>)}
          </select></label>
          {!zeroResult && <div className="review-filters" role="group" aria-label={c.clips}>
            {(["ALL", "NEW", "APPROVED", "REJECTED"] as const).map(f => <button key={f} aria-pressed={filter === f} onClick={() => chooseFilter(f)}>
              {f === "ALL" ? c.all : c[f]} <span>{f === "ALL" ? run?.items.length ?? 0 : run?.items.filter(i => i.review_state === f).length ?? 0}</span></button>)}
          </div>}
        </div>}
        {notice && locked && <p className="review-alert" role="status">{notice}</p>}
        {missing ? <EmptyState icon={<Film />} title={c.missing}>
          {params.has("run") && <p className="mono">{c.runId}: {params.get("run")}</p>}
          <ButtonLink to={"/a/" + encodeURIComponent(slug!) + "/review"}>{c.openReview}</ButtonLink>
        </EmptyState> : zeroResult && run && slug ? <RunResult run={run} slug={slug} c={c} /> :
        <div className="review-workspace">
          <div className="review-clip-picker" data-open={showClips}><Button ref={clipToggle} className="review-clips-toggle" aria-expanded={showClips} aria-controls="review-clip-list" onClick={() => setShowClips(v => !v)}>{showClips ? c.hideClips : c.showClips} · {items.length}</Button>
          <aside id="review-clip-list" className="review-clips" aria-label={c.clips}>
            <div className="review-clips__head"><Scissors size={15} /> {c.clips} <span className="mono">{items.length.toString().padStart(2, "0")}</span></div>
            {!items.length && <p className="review-muted">{c.noFilter}</p>}
            {items.map((item, index) => <button key={item.id} className={`review-clip ${selected?.id === item.id ? "is-selected" : ""}`} aria-pressed={selected?.id === item.id} onClick={() => run && choose(run.id, item.id)}>
              <span className="review-clip__number mono">{(index + 1).toString().padStart(2, "0")}</span>
              <span className="review-clip__content"><span className="review-clip__label">{item.label || `Clip ${item.rank}`}</span>
                <span className="review-clip__time mono">{time(item.edit.range.start_us)} — {time(item.edit.range.end_us)}</span>
                <ClipDecision item={item} c={c} />
              </span><CirclePlay size={18} /></button>)}
          </aside></div>
          {selected && slug ? <ReviewEditor key={JSON.stringify([slug,selected.id,params.get("exportEdit"),params.get("exportMaster")])} slug={slug} item={selected} c={c} onLock={setLocked} onMove={direction => {
            const index = items.findIndex(i => i.id === selected.id);
            const next = items[index + direction]; if (next && run) choose(run.id, next.id);
          }} canPrevious={items.findIndex(i => i.id === selected.id) > 0} canNext={items.findIndex(i => i.id === selected.id) < items.length - 1} /> :
          <EmptyState icon={<Film />} title={c.noFilter} />}
        </div>}
      </>}
  </div>;
}

function ReviewEditor({ slug, item, c, onLock, onMove, canPrevious, canNext }: {
  slug: string; item: ReviewItem; c: Copy; onLock: (locked: boolean | "rejection") => void;
  onMove: (direction: number) => void; canPrevious: boolean; canNext: boolean;
}) {
  const client = useQueryClient();
  const { lang, locale } = useI18n();
  const whole = item.kind === "WHOLE_COMPOSITION";
  const framingLabels = { FIT_BLUR: c.blur, CENTER: c.center, GENERAL_SHOT: c.generalShot };
  const mobile = useReviewMobile();
  const uiId = useId();
  const [view, setView] = useState<"preview" | "edit" | "history">("edit");
  const [seekNotice, setSeekNotice] = useState("");
  const viewRequested = useRef(false);
  useEffect(() => {
    if (mobile && viewRequested.current) { viewRequested.current = false; document.getElementById(uiId + (view === "history" ? "-history" : "-stage"))?.scrollIntoView({ block: "start" }); }
  }, [view, mobile, uiId]);
  const errorNode = useRef<HTMLDivElement>(null);
  const decisionNotice = useRef<HTMLParagraphElement>(null);
  const rejectForm = useRef<HTMLFormElement>(null);
  const rejectButton = useRef<HTMLButtonElement>(null);
  const returnDecisionFocus = useRef(false);
  const rail = useRef<HTMLDivElement>(null);
  const editorNode = useRef<HTMLElement>(null);
  const prefix = ["review", slug] as const;
  const path = `${base(slug)}/content-items/${item.id}`;
  const storageKey = `aicf.review-draft:${slug}:${item.id}`;
  // Studio pins one historical edit. A new master must never replace a deep link silently.
  const [selection] = useSearchParams();
  const pinEdit = selection.get("exportEdit"), pinMaster = selection.get("exportMaster");
  const arrival = useLocation();
  const navigation = useNavigationType();
  const focusMaster = useRef(navigation === "PUSH" && !!pinEdit && !!pinMaster &&
    arrival.state?.focusMaster === arrival.pathname + arrival.search);
  const viewingLabel = useRef<HTMLParagraphElement>(null);
  const masterDownload = useCallback((link: HTMLAnchorElement | null) => {
    // The existing download gate verifies the exact master. Never focus an
    // actionable link directly: Enter may still be held from the previous page.
    if (!link || !focusMaster.current) return;
    focusMaster.current = false;
    if (document.visibilityState === "visible" &&
        (document.activeElement === document.body || document.activeElement?.id === "main"))
      viewingLabel.current?.focus();
  }, []);
  // Back/Forward can remount a pinned editor with both reads still fresh in the cache.
  // Wait for this visit's checks, but keep the player mounted during later polling.
  const refetchOnMount = pinMaster ? "always" : true;
  const edit = useQuery({ refetchOnMount, queryKey: [...prefix, item.id, "edit"], queryFn: ({ signal }) => api<EditView>(`${path}/edit`, "GET", undefined, { signal }), refetchInterval: 3000, retry: false });
  const history = useQuery({ queryKey: [...prefix, item.id, "versions"], queryFn: ({ signal }) => api<History>(`${path}/edit/versions`, "GET", undefined, { signal }), refetchInterval: 3000, retry: false });
  const status = useQuery({ refetchOnMount, queryKey: [...prefix, item.id, "render"], queryFn: ({ signal }) => api<{ approval_render: RenderStatus; item_version: number }>(`${path}/approval-render`, "GET", undefined, { signal }), refetchInterval: 2000, retry: false });
  const awaitingEdit = !!pinMaster && !edit.isFetchedAfterMount;
  const awaitingPin = awaitingEdit || (!!pinMaster && !status.isFetchedAfterMount);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [busy, setBusy] = useState(false);
  const busyRef = useRef(false);
  const [error, setError] = useState("");
  const [feedback, setMessage] = useState<string | { master: string; version: number }>("");
  const messageVersion = useRef<string | null>(null);
  const [forceConflict, setForceConflict] = useState(false);
  const [unconfirmed, setUnconfirmed] = useState(false);
  const [videoMode, setVideoMode] = useState<"suggestion" | "master">(pinMaster ? "master" : "suggestion");
  const [selectedMaster, setSelectedMaster] = useState<string | null>(
    pinMaster && pinEdit ? JSON.stringify([pinEdit,pinMaster]) : null);
  const [failedSrc, setFailedSrc] = useState<string | null>(null);
  const retryButton = useRef<HTMLButtonElement>(null);
  const restorePlayerFocus = useRef(false);
  const [watched, setWatched] = useState<string | null>(null);
  const [selectedWord, setSelectedWord] = useState<number | null>(null);
  const [rightsCheck, setRightsCheck] = useState(0);
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState<typeof REASONS[number]>("NOT_INTERESTING");
  const [note, setNote] = useState("");
  const video = useRef<HTMLVideoElement>(null);
  const pendingBoundarySeek = useRef<number | null>(null);
  const unavailable = useRef<HTMLParagraphElement>(null);
  const restoreCheckFocus = useRef(false);
  const checkButton = useCallback((button: HTMLButtonElement | null) => {
    if (button) return () => { restoreCheckFocus.current = document.activeElement === button; };
  }, []);
  // Without cached data React Query clears the error while a read is in flight.
  // Keep the same control mounted through both manual and scheduled checks.
  const offline = !!pinMaster && status.error instanceof ApiError && status.error.offline;
  const [wasOffline, setWasOffline] = useState(false);
  useLayoutEffect(() => {
    if (!status.isPending) setWasOffline(offline);
  }, [offline, status.isPending]);
  const checkingMaster = offline || (status.isPending && wasOffline);
  useLayoutEffect(() => {
    if (!restoreCheckFocus.current) return;
    restoreCheckFocus.current = false;
    if (document.activeElement !== document.body) return;
    const historyTab = mobile && view === "history" ? document.getElementById(uiId + "-tab-history") : null;
    (unavailable.current ?? historyTab ?? video.current ?? retryButton.current)?.focus();
  });

  const saveAttempt = useRef<{ body: string; key: string } | null>(null);
  useEffect(() => {
    if (!edit.data || draft || awaitingEdit || (pinMaster && edit.isError)) return;
    let initial = draftOf(edit.data);
    try {
      // Whole compositions have no editable cut. Older builds persisted a stale
      // version counter as a draft when another tab approved the same master.
      const stored: unknown = whole ? null : JSON.parse(sessionStorage.getItem(storageKey) ?? "null");
      if (stored && typeof stored === "object") {
        const d = stored as Partial<Draft>;
        if (Number.isInteger(d.first) && Number.isInteger(d.last) && Number.isInteger(d.expected) &&
          (d.framing === "FIT_BLUR" || d.framing === "CENTER" || d.framing === "GENERAL_SHOT") && (d.based === null || typeof d.based === "string") &&
          (d.overrides === undefined || isCaptionDraft(d.overrides)) &&
          (d.openedit == null || isOpenEditDraft(d.openedit)) &&
          (d.shortenPauses === undefined || typeof d.shortenPauses === "boolean") &&
          (d.captions === undefined || typeof d.captions === "boolean")) initial = { ...initial, ...d, overrides: d.overrides ?? {} } as Draft;
      }
    } catch { /* Unavailable storage does not affect server state. */ }
    setDraft(initial);
  }, [edit.data, edit.isError, draft, storageKey, awaitingEdit, pinMaster, whole]);
  const changed = !whole && !!draft && !!edit.data && (draft.first !== edit.data.range.first_word || draft.last !== edit.data.range.last_word || draft.framing !== edit.data.framing || draft.captions !== edit.data.captions.enabled ||
    draft.shortenPauses !== !!edit.data.pause_cuts || !sameOpenEdit(draft.openedit, edit.data.version?.openedit) ||
    (draft.captions && !sameCaptionWords(draft.overrides, captionWords(edit.data.captions))));
  const conflict = forceConflict || ((!whole || !busy) && !!draft && !!edit.data && draft.expected !== edit.data.item_version);
  const pendingNote = rejecting && (reason !== "NOT_INTERESTING" || !!note.trim());
  useEffect(() => {
    onLock(pendingNote ? "rejection" : changed || busy || conflict);
  }, [pendingNote, changed, busy, conflict, onLock]);
  useEffect(() => () => onLock(false), [onLock]);
  useEffect(() => {
    if (!draft) return;
    try { if (!whole && (changed || conflict)) sessionStorage.setItem(storageKey, JSON.stringify(draft)); else sessionStorage.removeItem(storageKey); } catch { /* Optional draft recovery only. */ }
  }, [draft, changed, conflict, storageKey, whole]);
  useEffect(() => {
    if (!changed && !pendingNote) return;
    const handler = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [changed, pendingNote]);
  function resetRejection() {
    setRejecting(false);
    setReason("NOT_INTERESTING");
    setNote("");
  }
  function closeRejection() {
    returnDecisionFocus.current = !!rejectForm.current?.contains(document.activeElement);
    resetRejection();
  }
  useEffect(() => {
    if (rejecting || busy || !returnDecisionFocus.current) return;
    returnDecisionFocus.current = false;
    // Only restore focus lost by removing/disabling a decision control.
    // A user who moved elsewhere while the request was pending keeps focus.
    if (document.activeElement === document.body) rejectButton.current?.focus();
  }, [rejecting, busy]);
  const render = status.data?.approval_render;
  const currentId = edit.data?.version?.id ?? null;
  // A note belongs to one edit. An unsuccessful refresh is not a new edit.
  const previousEdit = useRef(currentId);
  useLayoutEffect(() => {
    if (!edit.isSuccess) return;
    if (previousEdit.current !== currentId) resetRejection();
    previousEdit.current = currentId;
  }, [edit.isSuccess, currentId]);
  const rendered = render?.state === "READY" && !!render.artifact_id && !!currentId && render.edit_version_id === currentId;
  const ready = rendered && status.data?.item_version === edit.data?.item_version;
  const sameEdit = !edit.isError && edit.data?.item_id === item.id && edit.data.version?.is_current;
  // The editor is keyed by account, item and both pins. Polls can report a
  // decision at different times. Retain only the already verified player
  // during that skew, never grant new access or enable actions from it.
  const matchingPin = whole && !awaitingPin && !!sameEdit && !status.isError && rendered &&
    currentId === pinEdit && render.artifact_id === pinMaster &&
    item.current_edit_version_id === pinEdit && item.approval_render?.artifact_id === pinMaster &&
    item.approval_render.edit_version_id === pinEdit && item.approval_render.state === "READY";
  const [verifiedPin, setVerifiedPin] = useState(false);
  useLayoutEffect(() => {
    if (!matchingPin || ready) setVerifiedPin(matchingPin && ready);
  }, [matchingPin, ready]);
  const retainingPlayer = !ready && verifiedPin && matchingPin;
  const artifact = ready ? render.artifact_id! : retainingPlayer ? pinMaster : null;
  const approval = masterApproval(item, ready && sameEdit && !status.isError ? render : undefined,
    edit.data?.item_version, currentId);
  useLayoutEffect(() => {
    if (!matchingPin || approval !== "current" || !draft || draft.expected >= item.item_version ||
        draft.based !== edit.data?.based_on_version_id || history.isError || history.data?.item_id !== item.id ||
        history.data.item_version !== item.item_version || busy || rejecting || unconfirmed || forceConflict) return;
    setDraft({ ...draft, expected: item.item_version });
  }, [matchingPin, approval, draft, item.id, item.item_version, edit.data, history.data, history.isError,
    busy, rejecting, unconfirmed, forceConflict]);
  const reviewLabel = decisionLabel(item, approval, c);
  const needsApproval = approval === "none" || approval === "previous";
  const message = typeof feedback === "string" ? feedback :
    approval === "current" && feedback.master === artifact && feedback.version === item.item_version ? c.approved : "";
  useEffect(() => { if (!busyRef.current && messageVersion.current !== currentId) { setMessage(""); setSeekNotice(""); } }, [currentId]);
  useEffect(() => {
    if (error && errorNode.current) { errorNode.current.focus({ preventScroll: true }); errorNode.current.scrollIntoView({ block: "nearest" }); }
  }, [error]);
  useLayoutEffect(() => {
    if (message === c.decisionChecked && document.activeElement === document.body)
      decisionNotice.current?.focus({ preventScroll: true });
  }, [message, c.decisionChecked]);
  useEffect(() => {
    if (rejecting) { rejectForm.current?.querySelector("select")?.focus({ preventScroll: true }); rejectForm.current?.scrollIntoView({ block: "nearest" }); }
  }, [rejecting]);
  useEffect(() => {
    if (!rail.current || !editorNode.current) return;
    const measure = () => editorNode.current?.style.setProperty("--review-rail-height", rail.current!.getBoundingClientRect().height + "px");
    const observer = new ResizeObserver(measure); observer.observe(rail.current); measure();
    return () => observer.disconnect();
  }, [draft !== null, mobile, checkingMaster, status.isPending, awaitingPin]);
  const playbackIdentity = artifact ? JSON.stringify([currentId, artifact]) : null;
  const masterSelected = !!playbackIdentity && playbackIdentity === selectedMaster;
  const previewSrc = item.preview.available ? `${path}/preview` : null;
  const src = videoMode === "master"
    ? masterSelected ? `${path}/approval-renders/${artifact}` : null
    : previewSrc;
  const mediaFailed = !!src && failedSrc === src;
  // The immutable S1 preview uses v1's SOURCE interval, never a later edit's offset.
  const seedRange = history.data?.versions.find(v => v.version_no === 1)?.range ?? (!edit.data?.persisted ? edit.data?.range : undefined);
  const shownRange = videoMode === "master" ? edit.data?.range : seedRange;
  const queryError = edit.isError || history.isError || status.isError;
  const syncingPin = matchingPin && verifiedPin && (!ready ||
    item.item_version !== edit.data?.item_version || history.data?.item_version !== edit.data?.item_version);
  const canWrite = !!draft && !busy && !unconfirmed && !conflict && !queryError && !syncingPin && item.reviewable;
  const invalidRange = !whole && !!draft && (draft.first < 0 || draft.last < draft.first || draft.last >= (edit.data?.word_count ?? 0));
  const invalidCaption = !!draft?.captions && Object.values(draft.overrides).some(text => !validCaptionWord(text));
  const activeRender = !!render && ["QUEUED", "RUNNING", "RETRYING"].includes(render.state);
  const canApprove = canWrite && !changed && needsApproval && ready && masterSelected &&
    watched === playbackIdentity && videoMode === "master" && !mediaFailed;
  const pinReadFailed = !!pinMaster && (edit.isError || status.isError);
  useEffect(() => { setWatched(null); }, [src, playbackIdentity, pinReadFailed]);
  useLayoutEffect(() => {
    if (!restorePlayerFocus.current) return;
    restorePlayerFocus.current = false;
    if (document.activeElement === document.body) (mediaFailed ? retryButton : video).current?.focus();
  }, [mediaFailed]);
  async function retryMedia() {
    if (!src || !mediaFailed || busyRef.current) return;
    await action(async () => {
      // Re-read the pinned pair before remounting. A delayed result must never open a replacement.
      const [checked, latest] = await Promise.all([edit.refetch(), status.refetch()]);
      if (checked.isError || latest.isError || checked.data?.item_id !== item.id ||
          checked.data.item_version !== latest.data?.item_version) return;
      const confirmed = latest.data.approval_render;
      if (videoMode === "master" && (checked.data.version?.id !== currentId ||
          confirmed.state !== "READY" || confirmed.edit_version_id !== currentId ||
          confirmed.artifact_id !== artifact)) return;
      restorePlayerFocus.current = document.activeElement === retryButton.current;
      setFailedSrc(previous => previous === src ? null : previous);
    });
  }
  async function reload({ resetDraft = false } = {}) {
    setError(""); setMessage("");
    const inboxKey = [...prefix, "inbox"];
    const results = await Promise.all([edit.refetch(), history.refetch(), status.refetch(), client.invalidateQueries({ queryKey: inboxKey })]);
    const fresh = results[0];
    if (unconfirmed) {
      // The inbox reports the current decision, not a receipt for the lost POST.
      const inbox = client.getQueryState<{ runs: ReviewRun[] }>(inboxKey);
      const row = inbox?.data?.runs.find(run => run.id === item.run_id)?.items.find(i => i.id === item.id);
      const [, versions, master] = results;
      if (inbox?.status !== "success" || inbox.fetchStatus !== "idle" || !row ||
          !fresh.isSuccess || !versions.isSuccess || !master.isSuccess ||
          fresh.data.item_id !== item.id || versions.data.item_id !== item.id ||
          row.item_version !== fresh.data.item_version || row.item_version !== versions.data.item_version ||
          row.item_version !== master.data.item_version || row.current_edit_version_id !== (fresh.data.version?.id ?? null)) {
        setError(c.decisionCheckFailed);
        return false;
      }
      if (row.review_state !== "NEW") resetRejection();
    }
    const failed = results.slice(0, 3).find(result => result && "isError" in result && result.isError);
    if (failed && "error" in failed) { setError(errorMessage(failed.error)); return false; }
    if (resetDraft && fresh.data && !fresh.isError) { setDraft(draftOf(fresh.data)); setForceConflict(false); saveAttempt.current = null; }
    return true;
  }
  async function action(fn: () => Promise<void>) {
    if (busyRef.current) return;
    busyRef.current = true; setBusy(true); setError(""); setMessage("");
    try { await fn(); }
    catch (e) {
      if (e instanceof ApiError && e.status === 409 && (e.code === "STALE_VERSION" || e.code === "VERSION_SUPERSEDED")) setForceConflict(true);
      setError(e instanceof ApiError && e.code === "CAPTION_PRESET_UNKNOWN" ? c.captionPresetUnknown :
        `${errorMessage(e)}${e instanceof ApiError && e.status === 0 ? " " + c.uncertain : ""}`);
    } finally { busyRef.current = false; setBusy(false); }
  }
  async function save(version?: Version) {
    if (whole || !draft || !canWrite || invalidCaption || !edit.data) return;
    const enabled = version ? version.captions.enabled : draft.captions;
    const overrides = version ? captionWords(version.captions) : draft.overrides;
    const finish = enabled ? (version ? version.openedit : draft.openedit) : null;
    const shortenPauses = version ? !!version.pause_cuts : draft.shortenPauses;
    const body = {
      ...(!sameOpenEdit(finish, edit.data.version?.openedit) ? { openedit: finish ?? "OFF" } : {}),
      ...(enabled && !sameCaptionWords(overrides, captionWords(edit.data.captions)) ? { caption_overrides: overrides } : {}),
      ...(enabled === edit.data?.captions.enabled ? {} : { captions_enabled: enabled }),
      ...(shortenPauses === !!edit.data.pause_cuts ? {} : { shorten_pauses: shortenPauses }),
      expected_item_version: draft.expected, based_on_version_id: draft.based,
      first_word: version?.range.first_word ?? draft.first, last_word: version?.range.last_word ?? draft.last,
      framing_policy: version?.framing ?? draft.framing,
    };
    const signature = JSON.stringify(body);
    if (saveAttempt.current?.body !== signature) saveAttempt.current = { body: signature, key: crypto.randomUUID() };
    const key = saveAttempt.current.key;
    await action(async () => {
      const saved = await api<{ version: Version }>(`${path}/edit/versions`, "POST", body, { idempotencyKey: key });
      messageVersion.current = saved.version.id;
      const refreshed = await reload({ resetDraft: true }); setMessage(refreshed ? c.saved : c.appliedRefresh);
    });
  }
  async function decide(decision: "APPROVED" | "REJECTED" | "CLEARED") {
    if (!draft || !canWrite || changed) return;
    if (decision === "APPROVED" && !canApprove) return;
    const trigger = document.activeElement;
    const restoreFocus = decision === "REJECTED" ? !!rejectForm.current?.contains(trigger)
      : decision === "CLEARED" && !!rail.current?.contains(trigger);
    await action(async () => {
      const decisionResult = await api<{ item: { current_edit_version_id: string | null; item_version: number } }>(`${path}/review`, "POST", {
        decision, expected_item_version: draft.expected, edit_version_id: currentId,
        ...(decision === "APPROVED" ? { subject_artifact_id: artifact } : {}),
        ...(decision === "REJECTED" ? { reason_code: reason, note: note.trim() || null } : {}),
      }).catch(e => {
        if (e instanceof ApiError && !e.offline) throw e;
        // A transport failure or truncated response may follow a committed decision.
        return null;
      });
      if (!decisionResult?.item) {
        setUnconfirmed(true);
        setError(c.decisionUnknown);
        return;
      }
      messageVersion.current = decisionResult.item.current_edit_version_id;
      returnDecisionFocus.current = restoreFocus;
      resetRejection(); await reload({ resetDraft: true });
      if (decision === "APPROVED" && artifact) setMessage({ master: artifact, version: decisionResult.item.item_version });
      else setMessage(decision === "REJECTED" ? c.rejected : c.cleared);
    });
  }
  function selectWord(index: number) {
    pendingBoundarySeek.current = null;
    setSelectedWord(index);
    const word = edit.data?.words.find(w => w.index === index);
    if (word && shownRange && src && video.current && word.start_us >= shownRange.start_us && word.start_us < shownRange.end_us) {
      const sourceOffset = word.start_us - shownRange.start_us;
      video.current.currentTime = (videoMode === "master" ? word.output_start_us ?? sourceOffset : sourceOffset) / 1_000_000;
      setSeekNotice("");
    } else setSeekNotice(c.outside);
  }
  if (edit.isPending || history.isPending || awaitingPin) return <Card><SkeletonRows rows={12} /></Card>;
  if (!edit.data || !history.data || !draft) return <ErrorState error={edit.error ?? history.error ?? new Error(c.loadFailed)} onRetry={() => void reload()} />;
  if (pinEdit !== null || pinMaster !== null) {
    const validEdit = whole && !!pinEdit && !edit.isError && currentId === pinEdit &&
      ["run","clip","exportEdit"].every(k => selection.getAll(k).length === 1) &&
      selection.getAll("exportMaster").length <= 1;
    if (validEdit && pinMaster && checkingMaster) {
      return <Card className="review-master-check"><div className="stack">
        <p id={uiId + "-check"} role="alert">{c.masterCheckFailed}</p>
        <div><Button ref={checkButton} icon={<RefreshCw />} aria-describedby={uiId + "-check"}
          aria-busy={status.isFetching} aria-disabled={status.isFetching}
          onKeyDown={e => { if (e.key === "Enter" && e.repeat) e.preventDefault(); }}
          onClick={() => { if (!status.isFetching) void status.refetch({ cancelRefetch: false }); }}>
          {c.checkMasterNow}
        </Button></div>
      </div></Card>;
    }
    if (validEdit && pinMaster && status.isPending) return <Card><SkeletonRows rows={4} /></Card>;
    if (!validEdit || (pinMaster !== null && (!pinMaster || status.isError || artifact !== pinMaster))) {
      return <Card><p role="alert" ref={unavailable} tabIndex={-1}>{lang === "ru" ?
        "Выбранная версия или мастер недоступны. Откройте сохранённый экспорт в Workflow Studio." :
        "The selected edit or master is unavailable. Reopen the saved export in Workflow Studio."}</p></Card>;
    }
  }
  const editData = edit.data;
  // Keep the write lock until all reads converge, without reporting a cut
  // conflict while the peer's decision is still arriving.
  const showConflict = conflict && (!syncingPin || forceConflict || queryError || rejecting);
  const guidance = approvalGuidance({ busy, conflict: showConflict, queryError, reviewable: item.reviewable,
    changed, invalidRange, approval, ready: ready && !syncingPin, renderState: render?.state,
    masterSelected, viewingMaster: videoMode === "master", played: watched === playbackIdentity, mediaFailed });
  const approvalHelp = approval === "previous" ? c.approvalPrevious + " " + c[guidance] : c[guidance];
  const savedVersion = editData.version ? `v${editData.version.version_no}` : c.noSavedVersion;
  const viewing = videoMode === "suggestion" ? (whole ? c.noSelectedMaster : c.suggestion) : masterSelected
    ? `${c.master} · ${savedVersion}` : c.noSelectedMaster;
  const selected = editData.words.find(w => w.index === selectedWord);
  const selectedInCut = selected && selected.index >= draft.first && selected.index <= draft.last;
  function changeCaption(index: number, original: string, text: string) {
    setDraft(current => {
      if (!current) return current;
      const overrides = { ...current.overrides };
      const normalized = text.normalize("NFC");
      if (normalized === original) delete overrides[index];
      else overrides[index] = normalized;
      return { ...current, overrides };
    });
  }
  const first = editData.words.find(w => w.index === draft.first);
  const last = editData.words.find(w => w.index === draft.last);
  const approxDuration = first && last ? last.end_us - first.start_us : null;
  const draftRange = !invalidRange && first && last ? { start_us: first.start_us, end_us: last.end_us } : null;
  const savedFirst = editData.words.find(w => w.index === editData.range.first_word);
  const savedLast = editData.words.find(w => w.index === editData.range.last_word);
  const savedBoundaryWarning = boundaryWarning(c, savedFirst, savedLast);
  const boundariesChanged = draft.first !== editData.range.first_word || draft.last !== editData.range.last_word;
  const draftBoundaryWarning = boundariesChanged && draftRange ? boundaryWarning(c, first, last) : undefined;
  const longWordIn = (start?: number, end?: number) => start === undefined || end === undefined
    ? undefined
    : editData.words.find(word => word.index >= start && word.index <= end
      && word.end_us - word.start_us >= LONG_WORD_WARNING_US);
  const savedLongWord = whole ? undefined : longWordIn(editData.range.first_word, editData.range.last_word);
  const draftLongWord = !whole && boundariesChanged && draftRange ? longWordIn(draft.first, draft.last) : undefined;
  function positionBoundaryCue(player: HTMLVideoElement) {
    const offset = pendingBoundarySeek.current;
    if (offset === null || videoMode !== "suggestion" || player.readyState < 1) return;
    pendingBoundarySeek.current = null;
    player.pause();
    player.currentTime = Math.min(offset, player.duration);
    player.focus({ preventScroll: true });
    player.scrollIntoView({ block: "nearest" });
    setSeekNotice(c.boundaryCueReady);
  }
  function boundaryCue(sourceUs: number, label: string) {
    if (!previewSrc || !seedRange || sourceUs < seedRange.start_us || sourceUs > seedRange.end_us) return null;
    return <Button variant="ghost" onClick={() => {
      pendingBoundarySeek.current = Math.max(0, sourceUs - seedRange.start_us - BOUNDARY_PREROLL_US) / 1_000_000;
      setSeekNotice("");
      if (mobile && view !== "preview") switchView("preview");
      if (videoMode === "suggestion" && video.current) positionBoundaryCue(video.current);
      else setVideoMode("suggestion");
    }} disabled={videoMode === "suggestion" && mediaFailed}>{label}</Button>;
  }
  function untimedCues(start: typeof first, end: typeof last) {
    const startCue = start && start.start_us === start.end_us && boundaryCue(start.start_us, c.boundaryCueStart);
    const endCue = end && end.index !== start?.index && end.start_us === end.end_us &&
      boundaryCue(end.end_us, c.boundaryCueEnd);
    return startCue || endCue ? <div className="review-inline">{startCue}{endCue}</div> : null;
  }
  const boundaryDescriptions = [uiId + "-boundary-help"];
  if (draftBoundaryWarning) boundaryDescriptions.push(uiId + "-draft-boundary-warning");
  if (!boundariesChanged && savedBoundaryWarning) boundaryDescriptions.push(uiId + "-saved-boundary-warning");
  if (draftLongWord) boundaryDescriptions.push(uiId + "-draft-long-word");
  if (!boundariesChanged && savedLongWord) boundaryDescriptions.push(uiId + "-saved-long-word");
  const playbackRange = videoMode === "master" && !masterSelected ? null : shownRange;
  const selectReason = (code: string | null) => code && REASONS.includes(code as typeof REASONS[number]) ? c[code as typeof REASONS[number]] : code;
  const renderHelp = !render ? c.renderWaiting : render.state === "READY" ? c.renderReady : render.state === "QUEUED" || render.state === "RETRYING" ? c.renderQueued : render.state === "RUNNING" ? c.renderRunning : render.state === "NOT_STARTED" ? c.renderIdle : c.renderFailed;
  const audioFailure = whole && render?.failure?.reasons?.find(reason =>
    ["AUDIO_STREAM_MISSING", "SILENT_AUDIO", "AUDIO_INTENT_MISMATCH"].includes(reason));
  const switchView = (next: typeof view) => { viewRequested.current = true; setView(next); if (next === "history") video.current?.pause(); };
  const views = [{ id: "preview", label: c.previewView }, { id: "edit", label: c.editView }, { id: "history", label: c.historyView }] as const;
  return <section ref={editorNode} className="review-editor" aria-label={item.label} data-view={view}>
    <div className="review-editor__heading">
      <div><span className="review-eyebrow">{c.version} {editData.version?.version_no ?? "—"}</span><h2 title={item.label}>{item.label}</h2></div>
      <div className="review-inline"><ClipDecision item={item} c={c} approval={approval} />
        <Button iconOnly icon={<ArrowLeft />} disabled={!canPrevious || busy} onClick={() => onMove(-1)}>{c.previous}</Button>
        <Button iconOnly icon={<ArrowRight />} disabled={!canNext || busy} onClick={() => onMove(1)}>{c.next}</Button>
      </div>
    </div>
    <div ref={rail} className="review-actionbar">
      <div className="review-actionbar__edit" role="group" aria-label={c.editView}>
        {!whole && <Button aria-label={c.save} variant="primary" icon={<Save />} disabled={!canWrite || invalidRange || invalidCaption || (!changed && editData.persisted)} onClick={() => void save()}><span className="review-long-label">{busy ? c.busy : c.save}</span><span className="review-short-label">{c.saveShort}</span></Button>}
        <Button aria-label={c.render} icon={<Film />} disabled={!canWrite || changed || activeRender || !!ready} onClick={() => void action(async () => {
          await api(`${path}/approval-render`, "POST", { edit_version_id: currentId }); await reload({ resetDraft: true });
        })}><span className="review-long-label">{c.render}</span><span className="review-short-label">{c.renderShort}</span></Button>
      </div>
      <div className="review-actionbar__decisions" role="group" aria-label="Review">
        {item.review_state !== "NEW" && <Button aria-label={c.undo} icon={<Undo2 />} disabled={!canWrite || changed} onClick={() => void decide("CLEARED")}><span className="review-long-label">{c.undo}</span><span className="review-short-label">{c.undoShort}</span></Button>}
        <Button ref={rejectButton} aria-label={c.reject} aria-expanded={rejecting} aria-controls={uiId + "-reject"} variant="danger" icon={<X />} disabled={!canWrite || changed} onClick={() => rejecting ? closeRejection() : setRejecting(true)}><span className="review-long-label">{c.reject}</span><span className="review-short-label">{c.rejectShort}</span></Button>
        <Button aria-label={c.approve} aria-describedby={uiId + "-approval-help"} variant="primary" icon={<Check />} disabled={!canApprove} onClick={() => void decide("APPROVED")}><span className="review-long-label">{c.approve}</span><span className="review-short-label">{c.approveShort}</span></Button>
      </div>
      {mobile && <div className="review-view-tabs" role="tablist" aria-label={c.viewLabel}>
        {views.map((tab, index) => <button type="button" role="tab" id={uiId + "-tab-" + tab.id} key={tab.id}
          aria-selected={view === tab.id} tabIndex={view === tab.id ? 0 : -1}
          aria-controls={uiId + (tab.id === "history" ? "-history" : "-stage")}
          onClick={() => switchView(tab.id)} onKeyDown={e => {
            let next = index;
            if (e.key === "ArrowRight") next = (index + 1) % views.length;
            else if (e.key === "ArrowLeft") next = (index + views.length - 1) % views.length;
            else if (e.key === "Home") next = 0;
            else if (e.key === "End") next = views.length - 1;
            else return;
            e.preventDefault(); const target = views[next]!; switchView(target.id);
            document.getElementById(uiId + "-tab-" + target.id)?.focus();
          }}>{tab.label}</button>)}
      </div>}
    </div>
    <div className="review-approval-guidance">
      <div className="review-approval-guidance__context"><span>{c.savedVersion}: <strong>{savedVersion}</strong></span><span>{c.viewing}: <strong>{viewing}</strong></span></div>
      {!unconfirmed && <p id={uiId + "-approval-help"}>{approvalHelp}</p>}
    </div>
    <div className="review-live-state"><Badge tone={tone(render?.state ?? "")} pulse={activeRender}>{render ? c[render.state] : c.renderWaiting}</Badge><span>{changed ? c.unsaved : reviewLabel}</span></div>
    {!item.reviewable && <p className="review-alert">{c.unavailable}</p>}
    {!unconfirmed && showConflict && <div className="review-alert" role="alert">{whole
      ? lang === "ru" ? "Состояние композиции изменилось. Обновите Review и снова проверьте master."
        : "The composition changed. Reload Review and check the master again."
      : c.conflict} <Button disabled={busy} onClick={() => void reload({ resetDraft: true })}>
        {whole ? c.refresh : c.reload}</Button></div>}
    {!unconfirmed && queryError && <ErrorState error={edit.error ?? history.error ?? status.error} onRetry={() => void reload()} />}
    {(error || unconfirmed) && <div ref={errorNode} tabIndex={-1} className="review-alert review-alert--error" role="alert">
      {unconfirmed ? <span id={uiId + "-approval-help"}>{error || c.decisionUnknown}</span> : error}
      {unconfirmed && <Button disabled={busy} onKeyDown={e => { if (e.key === "Enter" && e.repeat) e.preventDefault(); }}
        onClick={() => void action(async () => {
          if (await reload({ resetDraft: true })) {
            setUnconfirmed(false);
            setMessage(c.decisionChecked);
          }
        })}>{c.checkDecision}</Button>}
    </div>}
    {message && <p className="review-message" role="status" ref={decisionNotice} tabIndex={message === c.decisionChecked ? -1 : undefined}>
      {message === c.saved && ready ? c.savedMasterReady : message}
    </p>}
    {rejecting && <form ref={rejectForm} id={uiId + "-reject"} aria-label={c.reject} className="review-reject" onSubmit={e => { e.preventDefault(); if (reason !== "OTHER" || note.trim()) void decide("REJECTED"); }}>
      <label>{c.reason}<select aria-label={c.reason} value={reason} onChange={e => setReason(e.target.value as typeof reason)}>{REASONS.map(r => <option key={r} value={r}>{c[r]}</option>)}</select></label>
      <label>{c.note}<textarea aria-label={c.note} aria-describedby={reason === "OTHER" ? uiId + "-required" : undefined} maxLength={500} value={note} required={reason === "OTHER"} onChange={e => setNote(e.target.value)} /></label>
      {reason === "OTHER" && <p id={uiId + "-required"} className="review-required" aria-live="polite">{c.noteRequired}</p>}
      <div className="review-inline"><Button type="submit" variant="solid-danger" disabled={!canWrite || changed || (reason === "OTHER" && !note.trim())}>{c.confirmReject}</Button><Button onClick={closeRejection}>{c.cancel}</Button></div>
    </form>}
    <div className="review-stage" id={uiId + "-stage"} role={mobile ? "tabpanel" : undefined} aria-labelledby={mobile ? uiId + "-tab-" + (view === "preview" ? "preview" : "edit") : undefined} hidden={mobile && view === "history"} data-mode={view}>
      <div className="review-player-panel">
        <div className="review-player-tabs" role="group" aria-label={c.player}>
          {!whole && <button aria-pressed={videoMode === "suggestion"} onClick={() => {
            pendingBoundarySeek.current = null; setSeekNotice(""); setVideoMode("suggestion");
          }}>{c.suggestion}</button>}
          <button aria-pressed={videoMode === "master" && masterSelected} disabled={!ready} onClick={() => {
            pendingBoundarySeek.current = null; setSeekNotice("");
            setSelectedMaster(playbackIdentity); setVideoMode("master");
          }}>{c.master}<span className={ready ? "review-live-dot" : ""} /></button>
        </div>
        <div className="review-video" data-playable={Boolean(src && !mediaFailed)}>
          {src && !mediaFailed ? <video key={videoMode === "master" ? playbackIdentity : src} ref={video} src={src} controls preload="metadata" playsInline aria-label={c.player}
            onLoadedMetadata={event => positionBoundaryCue(event.currentTarget)}
            onError={event => {
              pendingBoundarySeek.current = null;
              restorePlayerFocus.current = document.activeElement === event.currentTarget;
              setWatched(null); setFailedSrc(src);
            }}
            onPlaying={() => { if (videoMode === "master" && masterSelected) setWatched(playbackIdentity); }} /> :
            <div className="review-video__empty"><Film size={28} />
              {mediaFailed ? <>
                <p role="alert">{c.mediaError}</p>
                <Button ref={retryButton} size="sm" aria-disabled={busy} aria-busy={busy}
                  onKeyDown={e => { if (e.key === "Enter" && e.repeat) e.preventDefault(); }}
                  onClick={() => void retryMedia()}>{c.retryMedia}</Button>
              </> : <p>{videoMode === "master" && !masterSelected ? c.masterChanged : whole ? c.noSelectedMaster : c.noPreview}</p>}
            </div>}
          <span className="review-video__tag">{editData.offline_test && "MOCK · "}{videoMode === "master" ? masterSelected ? `MASTER · v${editData.version?.version_no}` : "" : whole ? "" : "S1 · PREVIEW"}</span>
        </div>
        {videoMode === "master"
          ? masterSelected && !mediaFailed && <p className="review-muted review-player-hint">{c.masterHint}</p>
          : <p className="review-muted review-player-hint">{whole
            ? lang === "ru" ? "Подготовьте master и воспроизведите его перед одобрением." : "Render the master and play it before approving."
            : c.previewHint}</p>}
        {videoMode === "master" && masterSelected && src && !mediaFailed &&
          <MasterPlaybackCheck key={playbackIdentity} player={video} ru={lang === "ru"} />}
        {seekNotice && <p className="review-seek-notice" role="status">{seekNotice}</p>}
        <section className="review-source-range review-playback-context" aria-label={c.playbackContext}>
          {whole && pinEdit && pinMaster && !syncingPin && masterSelected && videoMode === "master" &&
            !mediaFailed && !queryError && !conflict && editData.version &&
            <ExportOrigin run={item.run_id} item={item.id} edit={pinEdit} master={pinMaster} editNo={editData.version.version_no}/>}
          <p ref={viewingLabel} tabIndex={-1}><span>{c.viewing}</span><strong>{viewing}</strong></p>
          {videoMode === "master" && !syncingPin && masterSelected && artifact && src && !mediaFailed &&
            !changed && !conflict && !queryError && !busy &&
            <a className="btn" ref={masterDownload} href={src} download={`master-${savedVersion}-${artifact}.mp4`}>
              {lang === "ru" ? "Скачать master" : "Download master"} · {savedVersion} (MP4)
            </a>}
          <dl><dt>{c.sourceTime}</dt><dd className="mono">{playbackRange ? `${time(playbackRange.start_us)} → ${time(playbackRange.end_us)}` : "—"}</dd></dl>
        </section>
        {!whole && <div className="review-range-controls" hidden={mobile && view === "preview"}>
          <p className="review-boundary-help" id={uiId + "-boundary-help"}>{c.boundaryHelp}</p>
          <label>{c.first}<select aria-label={c.first} aria-describedby={boundaryDescriptions.join(" ")} value={draft.first} disabled={!canWrite} onChange={e => setDraft({ ...draft, first: Number(e.target.value) })}>
            {!first && <option value={draft.first}>#{draft.first}</option>}
            {editData.words.map(w => <option key={w.index} value={w.index}>{time(w.start_us)} · {w.text}</option>)}
          </select></label>
          <label>{c.last}<select aria-label={c.last} aria-describedby={boundaryDescriptions.join(" ")} value={draft.last} disabled={!canWrite} onChange={e => setDraft({ ...draft, last: Number(e.target.value) })}>
            {!last && <option value={draft.last}>#{draft.last}</option>}
            {editData.words.map(w => <option key={w.index} value={w.index}>{time(w.end_us)} · {w.text}</option>)}
          </select></label>
        </div>}
      </div>
      <div className="review-inspector" hidden={mobile && view !== "edit"}>
        <div className="review-inspector__section">
          <section className="review-cut-context" aria-label={c.cutBoundaries}>
            <h3>{c.cutBoundaries}</h3>
            <div className="review-saved-cut">
              <h4>{editData.persisted ? c.savedCut : c.initialCut}{editData.persisted && editData.version ? ` · v${editData.version.version_no}` : ""}</h4>
              <dl className="review-cut-metrics">
                <div><dt>{c.boundaryStart}</dt><dd>{time(editData.range.start_us)}</dd></div>
                <div><dt>{c.boundaryEnd}</dt><dd>{time(editData.range.end_us)}</dd></div>
                <div><dt>{c.duration}</dt><dd>{time(editData.range.duration_us)}</dd></div>
              </dl>
              {savedBoundaryWarning && <div className="review-alert">
                <span id={uiId + "-saved-boundary-warning"}>{savedBoundaryWarning}</span>
                {untimedCues(savedFirst, savedLast)}
              </div>}
              {savedLongWord && <div className="review-alert">
                <span id={uiId + "-saved-long-word"}>
                  {c.longWordTiming} <span className="mono">{time(savedLongWord.start_us)} → {time(savedLongWord.end_us)}</span>
                </span>
                {boundaryCue(savedLongWord.start_us, c.boundaryCueWord)}
              </div>}
            </div>
            {changed && <div className="review-draft-cut">
              <h4>{c.draftCut}</h4>
              <dl className="review-cut-metrics">
                <div><dt>{c.boundaryStart}</dt><dd>{draftRange ? time(draftRange.start_us) : "—"}</dd></div>
                <div><dt>{c.boundaryEnd}</dt><dd>{draftRange ? time(draftRange.end_us) : "—"}</dd></div>
                <div><dt>{c.duration}</dt><dd>{draftRange && approxDuration !== null ? `≈ ${time(approxDuration)}` : "—"}</dd></div>
              </dl>
              <p>{c.draftCutHint}</p>
              {draftBoundaryWarning && <div className="review-alert">
                <span id={uiId + "-draft-boundary-warning"}>{draftBoundaryWarning}</span>
                {untimedCues(first, last)}
              </div>}
              {draftLongWord && <div className="review-alert">
                <span id={uiId + "-draft-long-word"}>
                  {c.longWordTiming} <span className="mono">{time(draftLongWord.start_us)} → {time(draftLongWord.end_us)}</span>
                </span>
                {boundaryCue(draftLongWord.start_us, c.boundaryCueWord)}
              </div>}
            </div>}
          </section>
          {whole ? <p>{editData.audio_intent === "INTENTIONAL_SILENCE"
            ? lang === "ru" ? "Звук: намеренная тишина. Аудиодорожка обязательна." : "Audio: intentional silence. An audio track is required."
            : lang === "ru" ? "Звук: требуется слышимая аудиодорожка." : "Audio: an audible track is required."}</p> : <>
          <div className="review-section-title"><Scissors size={16} /><h3>{c.transcript}</h3><Badge tone={changed ? "warn" : "neutral"}>{changed ? c.unsaved : editData.persisted ? c.clean : c.seed}</Badge></div>
          <p className="review-muted">{c.transcriptHint}</p>
          <Transcript words={editData.words} first={draft.first} last={draft.last} selected={selectedWord} total={editData.word_count} onSelect={selectWord} c={c} />
          <div className="review-inline review-word-tools">
            <span className="review-muted">{c.selected}: {selected?.text ?? "—"}</span>
            <Button disabled={selectedWord === null || !canWrite} onClick={() => selectedWord !== null && setDraft({ ...draft, first: selectedWord })}>{c.setStart}</Button>
            <Button disabled={selectedWord === null || !canWrite} onClick={() => selectedWord !== null && setDraft({ ...draft, last: selectedWord })}>{c.setEnd}</Button>
          </div>
          {invalidRange && <p role="alert" className="review-alert">{c.invalidRange}</p>}
          <label><input type="checkbox" checked={draft.shortenPauses} disabled={!canWrite}
            onChange={e => setDraft({ ...draft, shortenPauses: e.target.checked })} />
            {lang === "ru" ? " Сократить длинные паузы" : " Shorten long pauses"}
          </label>
          {!changed && editData.pause_cuts && <p className="review-muted">
            {lang === "ru" ? "Длительность после сокращения" : "Duration after shortening"} · {time(editData.pause_cuts.output_duration_us)}
          </p>}
          <label className="review-field">{c.frame}<select aria-label={c.frame} value={draft.framing} disabled={!canWrite} onChange={e => setDraft({ ...draft, framing: e.target.value as Draft["framing"] })}>{Object.entries(framingLabels).map(([policy, label]) => <option key={policy} value={policy}>{label}</option>)}</select></label>
          {changed && !conflict && <Button disabled={busy} onClick={() => void reload({ resetDraft: true })}>{c.reload}</Button>}
          <section className="review-caption-settings" aria-labelledby={uiId + "-captions-title"}>
          <h3 id={uiId + "-captions-title"}>{lang === "ru" ? "Настройки субтитров" : "Caption settings"}</h3>
          <label><input type="checkbox" checked={draft.captions} disabled={!canWrite} aria-describedby={uiId + "-captions-help"}
            onChange={e => setDraft({ ...draft, captions: e.target.checked, openedit: e.target.checked ? draft.openedit : null })} /> {c.captions}</label>
          <p id={uiId + "-captions-help"} className="review-muted">{c.captionsHelp}</p>
          {draft.captions && <>
            {(editData.openedit_available || draft.openedit) && <OpenEditSettings value={draft.openedit ?? null}
              available={!!editData.openedit_available} lang={lang} disabled={!canWrite} id={uiId + "-openedit"}
              onChange={openedit => setDraft({ ...draft, openedit })} />}
            {selectedInCut ? <>
              <label className="review-field review-word-search">{c.captionWord}
                <input type="text" disabled={!canWrite} aria-describedby={[uiId + "-original-word", invalidCaption && uiId + "-word-error"].filter(Boolean).join(" ")}
                  aria-invalid={draft.overrides[selected.index] !== undefined && !validCaptionWord(draft.overrides[selected.index]!)}
                  value={draft.overrides[selected.index] ?? selected.text}
                  onChange={e => changeCaption(selected.index, selected.text, e.target.value)} />
              </label>
              <p id={uiId + "-original-word"} className="review-muted">{c.originalWord}: {selected.text}</p>
              <Button disabled={!canWrite || draft.overrides[selected.index] === undefined}
                onClick={() => changeCaption(selected.index, selected.text, selected.text)}>{c.resetCaptionWord}</Button>
            </> : <p className="review-muted">{c.selectCaptionWord}</p>}
            {invalidCaption && <p id={uiId + "-word-error"} className="review-alert">{c.invalidCaptionWord}</p>}
          </>}
          </section>
          </>}
        </div>
      </div>
    </div>
    <div className="review-render-status" role="status"><p>{renderHelp}</p>
      {audioFailure && <p>{audioFailure === "AUDIO_STREAM_MISSING"
        ? lang === "ru" ? "В master отсутствует аудиодорожка." : "The master has no audio track."
        : lang === "ru" ? "Звук в master не соответствует подтверждённому режиму. Проверьте исходную сборку."
          : "The master's audio does not match the confirmed intent. Check the original assembly."}</p>}
      {render?.failure && <details><summary>{c.details}: {render.failure.code}</summary><p className="mono">{render.failure.reasons?.join(", ") || render.failure.code}</p><ButtonLink to={`/queue?account=${encodeURIComponent(slug)}`}>{c.queueLink}</ButtonLink></details>}
      {!ready && <p className="review-muted">{c.approvalHint}</p>}
    </div>
    {item.decision && <div className="review-current-decision"><strong>{c.decision}: {reviewLabel}</strong><time dateTime={item.decision.decided_at}>{new Date(item.decision.decided_at).toLocaleString(locale)}</time>
      {item.decision.reason_code && <span>{selectReason(item.decision.reason_code)}</span>}{item.decision.note && <p>{item.decision.note}</p>}
    </div>}
    {editData.offline_test && <p className="review-muted">{lang === "ru"
      ? "Локальный тест. Модель не запускалась. Проверка оффера для тестового видео недоступна."
      : "Offline test. No model ran. Offer checks are unavailable for test videos."}</p>}
    {!editData.offline_test && canWrite && !changed && !mediaFailed && item.item_version === editData.item_version &&
      currentId && artifact && videoMode === "master" && masterSelected &&
      <OfferCheck key={JSON.stringify([path, currentId, artifact, item.item_version, editData.source?.id, rightsCheck])}
        path={path} slug={slug} itemId={item.id} editId={currentId} itemVersion={item.item_version}
        artifactId={artifact} sourceId={editData.source?.id} whole={whole} />}
    {!whole && canWrite && !changed && approval === "current" && currentId && artifact &&
      (videoMode === "master" && masterSelected
        ? <PublicationReadiness key={JSON.stringify([path, currentId, artifact, item.item_version, editData.source?.id, rightsCheck])}
            slug={slug} accountPath={base(slug)} path={path} itemId={item.id} editId={currentId} artifactId={artifact}
            sourceId={editData.source?.id} c={c} />
        : <p className="review-muted">{c.readinessSelect}</p>)}
    {editData.source?.id && <SourceRights key={editData.source.id} accountPath={base(slug)}
      source={editData.source} c={c} invalidateReadiness={() => setRightsCheck(n => n + 1)} />}
    <div className="review-details" id={uiId + "-history"} role={mobile ? "tabpanel" : undefined} aria-labelledby={mobile ? uiId + "-tab-history" : undefined} hidden={mobile && view !== "history"}>
      <Card title={c.why} icon={<Scissors />}>
        {item.why.length ? <ul className="review-reasons">{item.why.map((r, i) => <li key={`${r.code}:${i}`}><span className={r.kind === "CAUTION" ? "review-caution" : "review-strength"}>{r.kind === "CAUTION" ? "!" : "+"}</span><span>{reasonText(r.code, r.kind, r.text, lang)}</span></li>)}</ul> : <p className="review-muted">—</p>}
        <div className="review-quality"><span>{c.qa}</span><Badge tone={item.technical_check.state === "PASS" ? "ok" : "warn"}>{item.technical_check.state}</Badge>{item.technical_check.reasons.join(", ")}</div>
        {item.rights.blocked && <p className="review-alert">{c.rights} · {item.rights.class}<br /><small>{c.rightsHint}</small></p>}
        <details className="review-diagnostics"><summary>{c.details}</summary><p>{item.label}</p><p className="mono">{editData.range.time_derivation_algo}</p><ul>{item.why.map((r, i) => <li key={i}>{r.code}: {r.text}</li>)}</ul></details>
      </Card>
      <Card title={c.history} icon={<HistoryIcon />} meta={<span className="mono">{history.data.versions.length}</span>}>
        <p className="review-muted">{c.historyHint}</p>
        {!history.data.versions.length ? <p>{c.noHistory}</p> : <ol className="review-history">
          {[...history.data.versions].reverse().map(v => <li key={v.id}><div><strong>v{v.version_no}</strong> {v.is_current && <Badge>{c.current}</Badge>}<span className="mono">{time(v.range.start_us)} → {time(v.range.end_us)}</span><small><time dateTime={v.created_at}>{new Date(v.created_at).toLocaleString(locale)}</time> · {framingLabels[v.framing]}{v.captions?.enabled && ` · ${c.captions}`}{v.openedit && " · OpenEdit"}</small>
            {v.reviews.map((r, index) => <small className="review-history-decision" key={index}>{r.decision === "CLEARED" ? c.cleared : r.decision === "APPROVED" ? c.APPROVED : c.REJECTED}{r.reason_code ? ` · ${selectReason(r.reason_code)}` : ""}<time dateTime={r.decided_at}>{new Date(r.decided_at).toLocaleString(locale)}</time></small>)}
            {v.captions?.enabled && <Button disabled={busy} aria-label={`${c.downloadSrt} · v${v.version_no}`}
              onClick={() => void action(() => downloadSrt(`${path}/edit/versions/${v.id}/captions.srt`, `captions-v${v.version_no}-${v.id}.srt`))}>{c.downloadSrt}</Button>}</div>
            {!whole && !v.is_current && <Button disabled={!canWrite || changed} onClick={() => void save(v)}>{c.restore}</Button>}
          </li>)}
        </ol>}
        {history.data.versions.some(v => v.reviews.length > 0) && <p className="review-muted">{c.noteUnavailable}</p>}
      </Card>
    </div>
  </section>;
}
