import { useEffect, useId, useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import { Button } from "../components/primitives";
import { useI18n } from "../i18n";
import { currentRights } from "../ingest/types";
import { fingerprint, firstDifference, offerProblems, type Offer } from "./offer";
import "./offer.css";

type Binding = {
  account_id: string; content_item_id: string; item_version: number; edit_version_id: string;
  artifact_id: string; sha256: string; source_artifact_id: string; source_sha256: string;
  edit_payload_sha256: string; rights_class: string; rights_version: number;
  origin: { method: "CLIP" | "AVATAR_MARK" } | {
    method: "LOCAL_REFERENCE_EDIT"; entry_id: string; job_id: string; packet_sha256: string; receipt_sha256: string;
    shots: number; lines: number; narration: boolean;
    banner: null | { sha256: string; rights: string; start_s: number; end_s: number };
  };
};
type Reply = { scope: "LOCAL_REVIEW"; checked_at: string; binding: Binding };
type Props = { path: string; slug: string; itemId: string; editId: string; itemVersion: number; artifactId: string; sourceId?: string; whole: boolean };
const empty: Offer = { program: "", offerId: "", creativeId: "", placement: "", evidence: "", issued: "", proposed: "",
  until: "", commercial: false, terms: false };

function matches(r: Reply, p: Props) {
  const b = r?.binding;
  const rights = currentRights({ class: b?.rights_class, version: b?.rights_version });
  const sha = (s: string) => typeof s === "string" && /^[0-9a-f]{64}$/.test(s);
  const o = b?.origin;
  return r?.scope === "LOCAL_REVIEW" && Number.isFinite(Date.parse(r.checked_at)) && b?.account_id &&
    b.content_item_id === p.itemId && b.edit_version_id === p.editId && b.item_version === p.itemVersion &&
    b.artifact_id === p.artifactId && b.source_artifact_id && (!p.sourceId || b.source_artifact_id === p.sourceId) &&
    sha(b.sha256) && sha(b.edit_payload_sha256) && sha(b.source_sha256) && rights && rights.class !== "UNKNOWN" &&
    Number.isSafeInteger(rights.version) && (p.whole ? o?.method === "AVATAR_MARK" ||
      (o?.method === "LOCAL_REFERENCE_EDIT" && o.entry_id && o.job_id && sha(o.receipt_sha256) && sha(o.packet_sha256) &&
        o.shots > 0 && o.lines >= 0 && typeof o.narration === "boolean" &&
        (o.banner === null || (sha(o.banner?.sha256) && o.banner.start_s < o.banner.end_s))) : o?.method === "CLIP");
}

export function OfferCheck(props: Props) {
  const { lang, locale } = useI18n();
  const t = (ru: string, en: string) => lang === "ru" ? ru : en;
  const formId = useId();
  const [basis, setBasis] = useState<Reply | null>(null);
  const [draft, setDraft] = useState<Offer>(empty);
  const [attempted, setAttempted] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<"rights" | "changed" | "failed" | null>(null);
  const [report, setReport] = useState("");
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);
  const expires = Date.parse(draft.until);
  useEffect(() => {
    if (!report) return;
    const expire = () => { if (Date.now() >= expires) setReport(""); };
    const timer = window.setInterval(expire, 1000);
    document.addEventListener("visibilitychange", expire);
    return () => { clearInterval(timer); document.removeEventListener("visibilitychange", expire); };
  }, [report, expires]);

  const messages = {
    details: t("Укажите программу, место размещения и источник утверждений.", "Supply the program, placement and evidence for claims."),
    offer: t("Сверьте ID оффера с заданием для этого ролика.", "Match the offer ID to this video's brief."),
    rights: t("Проверьте коммерческие права на все материалы.", "Check commercial rights to all materials."),
    terms: t("Проверьте условия программы и маркировку.", "Check the program terms and disclosures."),
    expired: t("Укажите ближайший действующий срок.", "Enter the earliest valid expiry."),
    format: t("Нужна полная HTTPS-ссылка с доменом без логина и порта.", "Use a full HTTPS URL with a domain, no credentials or port."),
    link: t("Ссылка отличается от выданной. Первое отличие на позиции ", "The links differ. First difference at character ") +
      firstDifference(draft.issued, draft.proposed),
  };
  const b = basis?.binding;
  const origin = b?.origin;
  const issues = attempted ? offerProblems(draft, Math.max(Date.now(), Date.parse(basis?.checked_at ?? "") || 0)) : [];

  function change(patch: Partial<Offer>) {
    setReport("");
    setDraft({ ...draft, commercial: false, terms: false, ...patch });
  }

  async function check() {
    if (request.current) return;
    setAttempted(!!basis);
    setFailure(null);
    setReport("");
    if (basis && offerProblems(draft, Date.now()).length) return;
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    try {
      const current = await api<Reply>(props.path + "/offer-check", "POST", {
        edit_version_id: props.editId, artifact_id: props.artifactId, expected_item_version: props.itemVersion,
      }, { signal: controller.signal });
      if (controller.signal.aborted) return;
      if (!matches(current, props) || (basis && JSON.stringify(current.binding) !== JSON.stringify(b))) {
        setFailure("changed"); setBasis(null); setDraft(empty); return;
      }
      setBasis(current);
      if (!basis || offerProblems(draft, Date.parse(current.checked_at)).length) return;
      const result = {
        schema: "kadrdeck.review-offer.v1", account_slug: props.slug, ...current,
        commercial_scope: "OPERATOR_DECLARATION_ONLY", program_terms: "OPERATOR_DECLARATION_ONLY",
        offer_id_comparison: "EXACT", link_comparison: "EXACT_OFFLINE", effective_until: new Date(expires).toISOString(),
        offer_sha256: await fingerprint(JSON.stringify([draft.program, draft.offerId, draft.placement])),
        evidence_sha256: await fingerprint(draft.evidence), destination_sha256: await fingerprint(draft.issued),
      };
      if (!controller.signal.aborted && expires > Date.now()) setReport(JSON.stringify(result, null, 2));
    } catch (error) {
      if (controller.signal.aborted) return;
      const code = error instanceof ApiError ? error.code : "";
      setFailure(code?.startsWith("RIGHTS_") || code?.includes("GRANT") || code?.includes("RIGHTS_CHANGED")
        ? "rights" : code?.match(/^(WHOLE_|CUT_|RENDER_|SOURCE_|VERSION_|READINESS_)/) ? "changed" : "failed");
      setBasis(null); setDraft(empty);
    } finally {
      request.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  function download() {
    if (!report || Date.now() >= expires) { setReport(""); return; }
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([report], { type: "application/json" }));
    a.download = "review-offer-" + props.artifactId + ".json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }

  const field = (key: Exclude<keyof Offer, "commercial" | "terms">, label: string) =>
    <div><label htmlFor={formId + key}>{label}</label>{key === "issued" || key === "proposed"
      ? <textarea id={formId + key} value={draft[key]} rows={2}
          aria-invalid={issues.includes(key === "issued" ? "format" : "link")} autoComplete="off" spellCheck={false}
          onChange={event => change({ [key]: event.target.value })} />
      : <input id={formId + key} type={key === "until" ? "datetime-local" : "text"} value={draft[key]}
          autoComplete="off" spellCheck={false} onChange={event => change({ [key]: event.target.value })} />}</div>;
  return <details className="review-offer">
    <summary>{t("Права, оффер и ссылка", "Rights, offer and link")}</summary>
    <p>{t("Только локальная сверка выбранного мастера. Не заменяет одобрение и не даёт разрешения на публикацию.",
      "Local comparison for this master only. No approval or permission to publish.")}</p>
    <code>Master · {props.artifactId}</code>
    {basis && b && <>
      <p><strong>{t("Исходник", "Source")} · {b.rights_class} v{b.rights_version}</strong>
        {" · "}{new Date(basis.checked_at).toLocaleString(locale)}</p>
      <code>MP4 SHA-256 · {b.sha256}</code>
      {origin?.method === "LOCAL_REFERENCE_EDIT" && <p>Daily · {t("Кадры", "Shots")} {origin.shots} · {t("Реплики", "Lines")} {origin.lines}
        {" · "}{t("Диктор", "Narration")} {origin.narration ? t("есть", "yes") : t("нет", "no")}<br />
        {origin.banner ? <>{t("Баннер", "Banner")} · {origin.banner.rights} · {origin.banner.start_s}–{origin.banner.end_s} s
          <code>PNG · {origin.banner.sha256}</code></> : t("Без партнёрского баннера", "No partner banner")}</p>}
      <p>{t("Права в Factory относятся к исходнику и локальной сборке. Сверьте условия договора с этим мастером. Введите ссылки без секретов. Адреса сравниваются без перехода по ним.",
        "Factory checks source and local assembly records. Compare the contract to this master. Enter links without secrets. Links are compared without opening them.")}</p>
      <fieldset disabled={busy}>
        <legend>{t("Условия от оператора", "Operator declarations")}</legend>
        <div className="review-offer-fields">
          {field("program", t("Программа или рекламодатель", "Program or sponsor"))}
          {field("placement", t("Канал и место размещения", "Channel and placement"))}
          {field("offerId", t("ID оффера из программы", "Issued offer ID"))}
          {field("creativeId", t("ID оффера из задания на ролик", "Brief offer ID"))}
          {field("evidence", t("Документ и источник утверждений", "Document and evidence for claims"))}
          {field("until", t("Ближайший срок прав или оффера, местное время", "Earliest expiry of rights or offer, local time"))}
          {field("issued", t("Выданная ссылка", "Issued link"))}
          {field("proposed", t("Ссылка из текста размещения", "Link in proposed copy"))}
        </div>
        <label><input type="checkbox" checked={draft.commercial} onChange={e => { setReport(""); setDraft({ ...draft, commercial: e.target.checked }); }} />
          {t("Коммерческие права покрывают все материалы этого мастера, включая музыку, голос и баннер.",
            "Commercial rights cover every asset in this master, including music, voice and banner.")}</label>
        <label><input type="checkbox" checked={draft.terms} onChange={e => { setReport(""); setDraft({ ...draft, terms: e.target.checked }); }} />
          {t("Условия допускают ИИ и это размещение. Маркировка и утверждения проверены.",
            "The program allows AI and this placement. I checked disclosures and claims.")}</label>
      </fieldset>
    </>}
    <div role="status">
      {failure && (failure === "rights" ? t("Запись о правах отсутствует или изменилась. Сверьте исходник и разрешения.", "Rights missing or changed. Check the source and grants.")
        : failure === "changed" ? t("Изменились версия, сборка или мастер. Заново откройте результат.", "Edit, assembly or master changed. Reopen this result.")
        : t("Не удалось выполнить проверку.", "Check unavailable."))}
      {basis && issues.length > 0 && <ul>{issues.map(i => <li key={i}>{messages[i]}</li>)}</ul>}
      {report && <p>{t("ID оффера и ссылки совпали дословно. Условия подтверждены оператором. В отчёте текстовые поля и ссылки заменены хешами.",
        "Offer IDs and links match exactly. Terms declared by the operator. The report uses fingerprints for the entered text.")}</p>}
    </div>
    <Button disabled={busy} onClick={check}>{busy ? t("Проверяем…", "Checking…")
      : basis ? t("Сверить оффер и ссылку", "Compare offer and link") : t("Проверить мастер и права", "Check master and rights")}</Button>
    {report && <Button onClick={download}>{t("Скачать отчёт JSON", "Download JSON report")}</Button>}
  </details>;
}
