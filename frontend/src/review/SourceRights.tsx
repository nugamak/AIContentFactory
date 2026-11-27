import { useEffect, useId, useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import { Button } from "../components/primitives";
import { useI18n } from "../i18n";
import { currentRights, rightsClasses, type CurrentRights, type RightsClass } from "../ingest/types";
import type { reviewCopy } from "./messages";

export interface ReviewSource { id: string; name: string | null }
interface RecordView extends CurrentRights { source_artifact_id: string; basis: string | null; evidence_note: string | null }

function recordFor(value: unknown, sourceId: string): RecordView | null {
  const rights = currentRights(value);
  if (!rights || !Number.isSafeInteger(rights.version)) return null;
  const row = value as Partial<RecordView>;
  if (row.source_artifact_id !== sourceId || !(typeof row.basis === "string" || row.basis === null) ||
      !(typeof row.evidence_note === "string" || row.evidence_note === null)) return null;
  return { ...rights, source_artifact_id: sourceId, basis: row.basis, evidence_note: row.evidence_note };
}

export function SourceRights({ accountPath, source, c, invalidateReadiness }: {
  accountPath: string; source: ReviewSource; c: ReturnType<typeof reviewCopy>; invalidateReadiness: () => void;
}) {
  const { t } = useI18n();
  const formId = useId();
  const request = useRef<AbortController | null>(null);
  const [record, setRecord] = useState<RecordView | null>(null);
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [needsRead, setNeedsRead] = useState(true);
  const [kind, setKind] = useState<RightsClass | "">("");
  const [basis, setBasis] = useState("");
  const [evidence, setEvidence] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const path = accountPath + "/source-artifacts/" + encodeURIComponent(source.id) + "/rights";
  const needsBasis = !!kind && kind !== "UNKNOWN";
  const needsEvidence = needsBasis && kind !== "OWN";
  const valid = kind !== "" && (!needsBasis || !!basis.trim()) && (!needsEvidence || !!evidence.trim());
  useEffect(() => () => request.current?.abort(), []);

  async function read() {
    if (request.current) return;
    const ctrl = new AbortController();
    request.current = ctrl;
    setBusy(true);
    setConfirmed(false);
    setNeedsRead(true);
    setNotice(t.common.loading);
    try {
      const result = recordFor(await api<unknown>(path, "GET", undefined, { signal: ctrl.signal }), source.id);
      if (ctrl.signal.aborted) return;
      if (!result) throw new Error("Invalid source rights record");
      setRecord(result);
      setNeedsRead(false);
      setNotice(c.sourceRightsRead);
    } catch {
      if (!ctrl.signal.aborted) setNotice(c.sourceRightsReadError);
    } finally {
      if (!ctrl.signal.aborted) setBusy(false);
      request.current = null;
    }
  }

  async function save() {
    if (!record || !kind || !confirmed || needsRead || !valid || request.current) return;
    const ctrl = new AbortController();
    request.current = ctrl;
    setBusy(true);
    setConfirmed(false);
    setNeedsRead(true);
    setNotice(t.common.loading);
    invalidateReadiness();
    const body = { class: kind, basis: basis.trim() || null, evidence_note: evidence.trim() || null,
      expected_rights_version: record.version };
    try {
      const result = recordFor(await api<unknown>(path, "PUT", body, { signal: ctrl.signal }), source.id);
      if (ctrl.signal.aborted) return;
      const same = record.class === kind && record.basis === body.basis && record.evidence_note === body.evidence_note;
      if (!result || result.class !== kind || result.basis !== body.basis || result.evidence_note !== body.evidence_note ||
          result.version !== record.version + (same ? 0 : 1)) throw new Error("Unconfirmed source rights");
      setRecord(result);
      setKind("");
      setBasis("");
      setEvidence("");
      setNeedsRead(false);
      setNotice(c.sourceRightsSaved);
    } catch (err) {
      if (!ctrl.signal.aborted) setNotice(err instanceof ApiError && err.code === "RIGHTS_VERSION_CONFLICT"
        ? c.sourceRightsConflict : c.sourceRightsUncertain);
    } finally {
      if (!ctrl.signal.aborted) { setBusy(false); invalidateReadiness(); }
      request.current = null;
    }
  }

  return <section aria-label={t.ingest.rights} className="review-inspector__section review-source-rights">
    <Button aria-controls={formId} aria-disabled={busy} onClick={() => void read()}>{c.sourceRightsOpen}</Button>
    <p role="status" className="review-muted">{notice}</p>
    <div id={formId}>{record && <>
      <p><strong>{source.name || source.id}</strong> · {t.ingest.rightsClasses[record.class]} · v{record.version}</p>
      <details className="review-diagnostics"><summary>{c.sourceRightsId}</summary><span className="mono">{source.id}</span></details>
      {record.basis && <p>{t.ingest.basis} · {record.basis}</p>}
      {record.evidence_note && <p>{t.ingest.evidence} · {record.evidence_note}</p>}
      <form onSubmit={event => { event.preventDefault(); void save(); }}>
        <fieldset disabled={busy}>
          <legend>{c.sourceRightsEdit}</legend>
          <label className="review-field">{t.ingest.selectRights}
            <select required value={kind} onChange={event => { setKind(event.target.value as RightsClass | ""); setConfirmed(false); }}>
              <option value="">—</option>
              {rightsClasses.map(cls => <option key={cls} value={cls}>{t.ingest.rightsClasses[cls]}</option>)}
            </select>
          </label>
          <label className="review-field">{t.ingest.basis}
            <textarea required={needsBasis} maxLength={2000} value={basis} onChange={e => { setBasis(e.target.value); setConfirmed(false); }} />
          </label>
          <label className="review-field">{t.ingest.evidence}
            <textarea required={needsEvidence} maxLength={2000} value={evidence} onChange={e => { setEvidence(e.target.value); setConfirmed(false); }} />
          </label>
          <label><input type="checkbox" checked={confirmed} disabled={needsRead || !valid}
            onChange={event => setConfirmed(event.target.checked)} /> {c.sourceRightsConfirm}</label>
        </fieldset>
        <Button type="submit" aria-disabled={busy || needsRead || !valid || !confirmed}>{c.sourceRightsSave}</Button>
      </form>
    </>}</div>
  </section>;
}
