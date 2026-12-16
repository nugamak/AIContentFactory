import { useEffect, useId, useRef, useState } from "react";
import { ApiError, errorMessage } from "../api/client";
import { Button, Card } from "../components/primitives";
import { useI18n } from "../i18n";
import { checkOriginal, discardUpload, finalizeUpload, reserveUpload, stageUpload } from "./api";
import { youtubeReference } from "./youtube";
import { RunProgress } from "./RunProgress";
import { currentRights, rightsClasses, type CurrentRights, type FinalizeAttempt, type RightsClass, type RunRights } from "./types";

// An interrupted finalize may have committed. Keep its exact request within this tab
// across account navigation without persisting rights text to browser storage.
const pendingStarts = new Map<string, FinalizeAttempt>();
const runStorageKey = (slug: string) => `aicf.s1-run:${slug}`;

function rememberedRun(slug: string) {
  try { return sessionStorage.getItem(runStorageKey(slug)); }
  catch { return null; }
}

interface AssignmentImport {
  id: string;
  prepared?: {file: File; sha256: string};
  onClearPrepared?: () => void;
  onFileSelected?: (selected: boolean) => void;
  onStarted: (runId: string, sourceDigest: string) => void;
}

export function StartRun({ slug, assignment }: { slug: string; assignment?: AssignmentImport }) {
  const { t } = useI18n();
  const c = t.ingest;
  const id = useId();
  const [file, setFile] = useState<File | null>(assignment?.prepared?.file ?? null);
  const [inputRevision, setInputRevision] = useState(0);
  const [uploadId, setUploadId] = useState<string | null>(null);
  const [staged, setStaged] = useState(false);
  const [sourceDigest, setSourceDigest] = useState<string>();
  const [duplicate, setDuplicate] = useState<CurrentRights | null>(null);
  const [sourceUrl, setSourceUrl] = useState("");
  const youtube = youtubeReference(sourceUrl);
  const invalidLink = !!sourceUrl.trim() && !youtube && !/^https:\/\/(?:www\.)?instagram\.com\/(?:p|reel)\/[A-Za-z0-9_-]{1,64}\/?$/.test(sourceUrl.trim());
  const [linked, setLinked] = useState<boolean>();
  const [topic, setTopic] = useState("");
  const [previousRun, setPreviousRun] = useState<string>();
  const [rightsClass, setRightsClass] = useState<RightsClass | "">("");
  const [basis, setBasis] = useState("");
  const [evidence, setEvidence] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const scopeKey = assignment ? slug + "/daily/" + assignment.id : slug;
  const [runId, setRunId] = useState(() => assignment ? null : rememberedRun(slug));
  const [pending, setPending] = useState(() => pendingStarts.get(scopeKey) ?? null);
  const [busy, setBusy] = useState<"uploading" | "starting" | "discarding" | "checkingOriginal" | null>(null);
  const [error, setError] = useState("");
  const active = useRef<AbortController | null>(null);
  const lastAttempt = useRef<FinalizeAttempt | null>(null);

  useEffect(() => () => active.current?.abort(), []);
  const onFileSelected = assignment?.onFileSelected;
  useEffect(() => { onFileSelected?.(!!(file || pending || uploadId)); }, [onFileSelected, file, pending, uploadId]);

  function clearUpload() {
    setUploadId(null);
    setStaged(false);
    setSourceDigest(undefined);
    setDuplicate(null);
    setConfirmed(false);
    setRightsClass("");
    setSourceUrl("");
    setLinked(undefined);
    setTopic("");
    setPreviousRun(undefined);
    setBasis("");
    setEvidence("");
    setFile(assignment?.prepared?.file ?? null);
    setInputRevision(value => value + 1);
    lastAttempt.current = null;
  }

  async function perform(phase: NonNullable<typeof busy>, work: (signal: AbortSignal) => Promise<void>) {
    if (active.current) return;
    const operation = new AbortController();
    active.current = operation;
    setBusy(phase);
    setError("");
    try { await work(operation.signal); }
    catch (cause) {
      if (!operation.signal.aborted) setError(errorMessage(cause));
    } finally {
      if (active.current === operation) active.current = null;
      if (!operation.signal.aborted) setBusy(null);
    }
  }

  function checkLink() {
    if (!youtube || uploadId) return;
    void perform("checkingOriginal", async signal => {
      const result = await checkOriginal(slug, youtube.id, signal);
      if (signal.aborted) return;
      setLinked(result.linked);
      setPreviousRun(result.original_run_id ?? undefined);
    });
  }

  function uploadFile() {
    if (!file || !file.size || uploadId || pending || linked) return;
    void perform("uploading", async signal => {
      const reservation = await reserveUpload(slug, file, signal);
      if (signal.aborted) return;
      setUploadId(reservation.upload_id);
      const received = await stageUpload(slug, reservation.upload_id, file, signal);
      if (signal.aborted) return;
      if (assignment && (!/^[0-9a-f]{64}$/.test(received.sha256)
          || (assignment.prepared && received.sha256 !== assignment.prepared.sha256))) throw new Error(c.missingDigest);
      setSourceDigest(received.sha256);
      setDuplicate(received.duplicate?.current_rights ?? null);
      setPreviousRun(received.duplicate?.runs?.[0]);
      setStaged(true);
    });
  }

  function discard() {
    if (!uploadId || pending) return;
    void perform("discarding", async signal => {
      await discardUpload(slug, uploadId, signal);
      if (!signal.aborted) clearUpload();
    });
  }

  function submit(attempt: FinalizeAttempt) {
    void perform("starting", async scope => {
      pendingStarts.set(scopeKey, attempt);
      setPending(attempt);
      const signal = AbortSignal.any([scope, AbortSignal.timeout(90_000)]);
      try {
        const created = await finalizeUpload(slug, attempt, signal);
        if (scope.aborted) return;
        pendingStarts.delete(scopeKey);
        setPending(null);
        if (assignment && attempt.sourceDigest) {
          assignment.onStarted(created.id, attempt.sourceDigest);
        } else {
          try { sessionStorage.setItem(runStorageKey(slug), created.id); } catch { /* Optional storage. */ }
          setRunId(created.id);
        }
        clearUpload();
      } catch (cause) {
        if (scope.aborted) return;
        const rejected = cause instanceof ApiError && cause.status > 0 &&
          (cause.status < 500 || (cause.status === 503 && !!cause.code));
        if (rejected) {
          pendingStarts.delete(scopeKey);
          setPending(null);
          setConfirmed(false);
          if (cause.code === "YOUTUBE_ORIGINAL_LINKED" && !assignment) {
            const original = cause.detail?.original_run_id;
            if (typeof original === "string" && original) setPreviousRun(original);
            setError(c.linkedOriginal);
            return;
          }
          if (cause.code === "RIGHTS_VERSION_CONFLICT") {
            const rights = currentRights(cause.detail?.current_rights);
            if (rights) setDuplicate(rights);
            else setStaged(false);
          }
        }
        throw cause;
      }
    });
  }

  function start() {
    if (!uploadId || !staged || !confirmed || (assignment && !sourceDigest) || (!duplicate && !rightsClass)) return;
    const rights: RunRights = duplicate
      ? { confirm_current: true, expected_rights_version: duplicate.version }
      : { class: rightsClass as RightsClass, basis: basis.trim() || null, evidence_note: evidence.trim() || null };
    if (invalidLink && !assignment && !duplicate) return;
    const url = youtube?.url ?? sourceUrl.trim();
    const reference = !url || duplicate || assignment ? {} : /^https:\/\/(?:www\.)?instagram\.com\//.test(url)
      ? { instagram_url: url }
      : { youtube_url: url, youtube_topic: topic.trim() || undefined };
    const body = { upload_id: uploadId, rights, ...reference };
    let attempt = lastAttempt.current;
    if (!attempt || JSON.stringify(attempt.body) !== JSON.stringify(body)) {
      attempt = { body, key: crypto.randomUUID(), sourceDigest };
      lastAttempt.current = attempt;
    }
    submit(attempt);
  }

  const needsBasis = !!rightsClass && rightsClass !== "UNKNOWN";
  const needsEvidence = needsBasis && rightsClass !== "OWN";

  return <Card title={c.newSource}>
    <div className="stack">
      {pending ? <>
        {!busy && <p role="status">{c.startUncertain}</p>}
        <Button variant="primary" disabled={!!busy} onClick={() => submit(pending)}>{c.repeatStart}</Button>
      </> : <>
        {!assignment && !duplicate && <details>
          <summary>{c.findVideo}</summary>
          <label className="field"><span className="field__label">{c.topic}</span>
            <input className="input" value={topic} maxLength={160} disabled={!!busy}
              onChange={event => { setTopic(event.currentTarget.value); setConfirmed(false); }} />
          </label>
          {topic.trim() && <a target="_blank" rel="noopener noreferrer"
            href={"https://www.youtube.com/results?search_query=" + encodeURIComponent(topic.trim())}>{c.browserSearch}</a>}
          <p className="faint">{c.searchNote}</p>
        </details>}
        {!assignment && !duplicate && <>
          <label className="field"><span className="field__label">{c.sourceUrl}</span>
            <input className="input" type="url" value={sourceUrl} disabled={!!busy}
              placeholder="https://www.youtube.com/watch?v=…" aria-invalid={invalidLink} onChange={event => {
                if (previousRun && runId === previousRun) setRunId(null);
                setSourceUrl(event.currentTarget.value); setConfirmed(false); setPreviousRun(undefined);
                setLinked(undefined); setError("");
              }} />
            <span className="faint">{c.sourceHint}</span>
          </label>
          {invalidLink && <p role="alert">{c.invalidLink}</p>}
          {youtube && youtube.url !== sourceUrl.trim() && <p>{c.cleanLink} <code>{youtube.url}</code></p>}
          {youtube && !uploadId && <div>
            <Button disabled={!!busy} onClick={checkLink}>{c.checkOriginal}</Button>
            {linked !== undefined && <p role="status">{linked ? c.linkedOriginal : c.notLinked}</p>}
          </div>}
        </>}
        {assignment?.prepared ? <p>{assignment.prepared.file.name} · <code>{assignment.prepared.sha256}</code></p> : <label className="field" htmlFor={id}>
          <span className="field__label">{c.chooseFile}</span>
          <input className="input" key={inputRevision} id={id} type="file" accept="video/*,.mkv"
            disabled={!!busy || !!uploadId} onChange={event => { setFile(event.currentTarget.files?.[0] ?? null); setError(""); }} />
        </label>}
        {!uploadId && <div className="btn-row"><Button disabled={!!busy || !file?.size || linked} onClick={uploadFile}>{c.upload}</Button>
          {assignment?.prepared && assignment.onClearPrepared && <Button variant="ghost" disabled={!!busy} onClick={assignment.onClearPrepared}>{c.chooseFile}</Button>}</div>}
        {staged && <div className="stack-sm">
          {duplicate
            ? <p>{c.duplicate} {c.rightsClasses[duplicate.class]} · v{duplicate.version}</p>
            : <>
              <label className="field"><span className="field__label">{c.rights}</span>
                <select className="select" value={rightsClass} disabled={!!busy} onChange={event => {
                  setRightsClass(event.currentTarget.value as RightsClass | ""); setConfirmed(false);
                }}>
                  <option value="">{c.selectRights}</option>
                  {rightsClasses.map(value => <option key={value} value={value}>{c.rightsClasses[value]}</option>)}
                </select>
              </label>
              {needsBasis && <label className="field"><span className="field__label">{c.basis}</span>
                <input className="input" value={basis} maxLength={2000} disabled={!!busy}
                  onChange={event => { setBasis(event.currentTarget.value); setConfirmed(false); }} />
              </label>}
              {needsEvidence && <label className="field"><span className="field__label">{c.evidence}</span>
                <input className="input" value={evidence} maxLength={2000} disabled={!!busy}
                  onChange={event => { setEvidence(event.currentTarget.value); setConfirmed(false); }} />
              </label>}
            </>}
          <label className="row"><input type="checkbox" checked={confirmed} disabled={!!busy || (!duplicate && !rightsClass)}
            onChange={event => setConfirmed(event.currentTarget.checked)} />{c.confirmRights}</label>
          <div><Button variant="primary" onClick={start} disabled={!!busy || !confirmed ||
            (!duplicate && (!rightsClass || (needsBasis && !basis.trim()) || (needsEvidence && !evidence.trim()) ||
              invalidLink || (!!sourceUrl.trim() && rightsClass === "UNKNOWN")))}>{c.start}</Button></div>
        </div>}
        {uploadId && <div><Button variant="ghost" disabled={!!busy} onClick={discard}>{c.discard}</Button></div>}
      </>}
      {busy && <p role="status">{c[busy]}</p>}
      {error && <p role="alert">{error}</p>}
      {!assignment && previousRun && <div><Button variant="ghost" disabled={!!busy} onClick={() => setRunId(previousRun)}>
        {c.existingRun}
      </Button></div>}
      {runId && <RunProgress key={runId} slug={slug} runId={runId} />}
    </div>
  </Card>;
}
