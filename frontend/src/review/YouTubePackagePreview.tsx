import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import { Button } from "../components/primitives";
import type { PreparationReceipt } from "./PublicationPreparation";
import type { reviewCopy } from "./messages";

type Copy = ReturnType<typeof reviewCopy>;
type Declaration = "" | "yes" | "no";
type Package = {
  local_preview: boolean;
  receipt: PreparationReceipt;
  video: {
    snippet: { title: string; description: string };
    status: { privacyStatus: string; selfDeclaredMadeForKids?: boolean; containsSyntheticMedia?: boolean };
  };
};
type Confirmation = Pick<Package, "receipt" | "video"> & {confirmed: boolean; marker: string};
type Offer = Package & { marker: string; current_marker: string | null };
type PreviewReply = Package & Partial<Pick<Offer, "marker" | "current_marker">>;
const markerPattern = /^aicf:[0-9a-f]{12}4[0-9a-f]{3}[89ab][0-9a-f]{15}$/;

function isOffer(result: PreviewReply): result is Offer {
  return typeof result.marker === "string" && markerPattern.test(result.marker) &&
    (result.current_marker === null || (typeof result.current_marker === "string" && markerPattern.test(result.current_marker)));
}

function sameVideo(video: Package["video"] | undefined, title: string, description: string,
  kids: boolean | undefined, synthetic: boolean | undefined) {
  return video?.snippet?.title === title && video.snippet.description === description &&
    video.status?.privacyStatus === "private" && video.status.selfDeclaredMadeForKids === kids &&
    video.status.containsSyntheticMedia === synthetic && !("publishAt" in video.status);
}

function DeclarationField({ label, value, change, c }: {
  label: string; value: Declaration; change: (value: Declaration) => void; c: Copy;
}) {
  return <label className="review-field">{label}
    <select value={value} onChange={event => change(event.target.value as Declaration)}>
      <option value="">{c.packageUnspecified}</option>
      <option value="yes">{c.packageYes}</option>
      <option value="no">{c.packageNo}</option>
    </select>
  </label>;
}

function samePreparation(row: PreparationReceipt, expected: PreparationReceipt) {
  return row?.id === expected.id && row.content_item_id === expected.content_item_id &&
    row.edit_version_id === expected.edit_version_id && row.connection_id === expected.connection_id &&
    row.generation === expected.generation && row.state === "PREPARED" && row.artifact_id === expected.artifact_id &&
    row.sha256 === expected.sha256 && row.decision_id === expected.decision_id && row.rights_version === expected.rights_version;
}

export function YouTubePackagePreview({ url, receipt, c }: {
  url: string; receipt: PreparationReceipt; c: Copy;
}) {
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [audience, setAudience] = useState<Declaration>("");
  const [synthetic, setSynthetic] = useState<Declaration>("");
  const [marked, setMarked] = useState(false);
  const [offer, setOffer] = useState<Offer | null>(null);
  const [phase, setPhase] = useState<"idle" | "busy" | "ready" | "invalid" | "changed" | "failed" |
    "confirming" | "confirmed" | "exporting" | "markerChanged" | "markerSize" | "markerExists" | "locked" | "uncertain">("idle");
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);

  function edited() {
    request.current?.abort();
    request.current = null;
    setOffer(null);
    setPhase("idle");
  }

  async function preview() {
    if (request.current) return;
    const bytes = new TextEncoder().encode(description).length;
    if (!title.trim() || Array.from(title).length > 100 || bytes > 5000 ||
        /[<>]/.test(title) || /[<>]/.test(description)) {
      setPhase("invalid");
      return;
    }
    if (marked && bytes + (description ? 38 : 37) > 5000) { setOffer(null); setPhase("markerSize"); return; }
    const controller = new AbortController();
    request.current = controller;
    setOffer(null);
    setPhase("busy");
    const kids = audience === "" ? undefined : audience === "yes";
    const syntheticMedia = synthetic === "" ? undefined : synthetic === "yes";
    try {
      const result = await api<PreviewReply>(url + (marked ? "/youtube-marker-preview" : "/youtube-package-preview"), "POST", {
        expected_generation: receipt.generation, title, description, made_for_kids: kids, contains_synthetic_media: syntheticMedia,
      }, { signal: controller.signal });
      if (controller.signal.aborted) return;
      if (result?.local_preview !== true || !samePreparation(result.receipt, receipt)) { setPhase("failed"); return; }
      const proposal = marked && isOffer(result) ? result : null;
      const finalText = proposal ? description + (description ? "\n" : "") + proposal.marker : description;
      if ((marked && !proposal) || !sameVideo(result.video, title, finalText, kids, syntheticMedia)) {
        setPhase("failed"); return;
      }
      setOffer(proposal);
      setPhase(proposal && proposal.marker === proposal.current_marker ? "confirmed" : "ready");
    } catch (error) {
      if (!controller.signal.aborted) {
        if (error instanceof ApiError && error.code === "DESCRIPTION_HAS_MARKER") setPhase("markerExists");
        else if (error instanceof ApiError && error.code === "MARKED_DESCRIPTION_TOO_LONG") setPhase("markerSize");
        else if (error instanceof ApiError && error.code === "SUBMISSION_ALREADY_CLAIMED") setPhase("locked");
        else setPhase(error instanceof ApiError && (error.status === 409 || error.status === 404) ?
          "changed" : error instanceof ApiError && error.status === 422 ? "invalid" : "failed");
      }
    } finally {
      if (request.current === controller) request.current = null;
    }
  }

  async function confirm() {
    if (!offer || phase !== "ready" || request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setPhase("confirming");
    const { snippet, status } = offer.video;
    try {
      const result = await api<Confirmation>(
        url + "/youtube-marker-confirmation", "PUT", {
          expected_generation: receipt.generation, marker: offer.marker, expected_current: offer.current_marker,
          title: snippet.title, description: snippet.description, made_for_kids: status.selfDeclaredMadeForKids,
          contains_synthetic_media: status.containsSyntheticMedia,
        }, { signal: controller.signal });
      if (controller.signal.aborted) return;
      setPhase(result?.confirmed === true && result.marker === offer.marker && samePreparation(result.receipt, receipt) &&
        sameVideo(result.video, snippet.title, snippet.description, status.selfDeclaredMadeForKids, status.containsSyntheticMedia)
        ? "confirmed" : "uncertain");
    } catch (error) {
      if (!controller.signal.aborted) {
        if (error instanceof ApiError && error.code === "SUBMISSION_ALREADY_CLAIMED") setPhase("locked");
        else if (error instanceof ApiError && error.code === "MARKED_PACKAGE_CHANGED") setPhase("markerChanged");
        else setPhase(error instanceof ApiError && (error.status === 404 || error.status === 409) ? "changed" : "uncertain");
      }
    } finally {
      if (request.current === controller) request.current = null;
    }
  }

  async function download() {
    if (!offer || phase !== "confirmed" || request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setPhase("exporting");
    const { snippet, status } = offer.video;
    try {
      const result = await api<Confirmation>(url + "/youtube-confirmation-export", "POST", {
        expected_generation: receipt.generation, marker: offer.marker,
        title: snippet.title, description: snippet.description, made_for_kids: status.selfDeclaredMadeForKids,
        contains_synthetic_media: status.containsSyntheticMedia,
      }, { signal: controller.signal });
      if (controller.signal.aborted) return;
      if (result?.confirmed !== true || result.marker !== offer.marker || !samePreparation(result.receipt, receipt) ||
          !sameVideo(result.video, snippet.title, snippet.description, status.selfDeclaredMadeForKids, status.containsSyntheticMedia)) {
        setPhase("markerChanged");
        return;
      }
      const file = new Blob([JSON.stringify(result)], { type: "application/json" });
      const link = document.createElement("a");
      link.download = "youtube-private-" + receipt.sha256.slice(0, 12) + "-v" + receipt.generation + ".json";
      link.href = URL.createObjectURL(file);
      try { link.click(); } finally { window.setTimeout(() => URL.revokeObjectURL(link.href), 1000); }
      setPhase("confirmed");
    } catch (error) {
      if (!controller.signal.aborted) {
        if (error instanceof ApiError && error.code === "SUBMISSION_ALREADY_CLAIMED") setPhase("locked");
        else setPhase(error instanceof ApiError && [404, 409].includes(error.status) ? "markerChanged" : "failed");
      }
    } finally {
      if (request.current === controller) request.current = null;
    }
  }

  const message = { exporting: c.markerDownloadBusy, idle: "", busy: c.packageChecking, ready: c.packageReady, invalid: c.packageInvalid,
    changed: c.prepareChanged, failed: c.packageFailed, confirming: c.markerSaving, confirmed: c.markerSaved,
    markerChanged: c.markerChanged, markerSize: c.markerSize, markerExists: c.markerExists,
    locked: c.markerLocked, uncertain: c.markerUncertain }[phase];
  return <details>
    <summary>{c.packageHeading}</summary>
    <form className="stack" onChange={edited} onSubmit={event => { event.preventDefault(); void preview(); }}>
      <label className="review-field">{c.packageTitle}<input required value={title} onChange={event => setTitle(event.target.value)} /></label>
      <label className="review-field">{c.packageDescription}
        <textarea rows={3} value={description} onChange={event => setDescription(event.target.value)} />
      </label>
      <DeclarationField label={c.packageAudience} value={audience} change={setAudience} c={c} />
      <DeclarationField label={c.packageSynthetic} value={synthetic} change={setSynthetic} c={c} />
      <label><input type="checkbox" checked={marked} onChange={event => setMarked(event.target.checked)} /> {c.markerOption}</label>
      <div><Button type="submit" aria-disabled={phase === "busy" || phase === "confirming" || phase === "exporting"}>{c.packageCheck}</Button></div>
      {offer && <>
        <label className="review-field">{c.markerFinalText}
          <textarea readOnly rows={4} value={offer.video.snippet.description} />
        </label>
        <div><Button type="button" aria-disabled={phase !== "ready"} onClick={() => void confirm()}>{c.markerConfirm}</Button></div>
        {(phase === "confirmed" || phase === "exporting") && <div>
          <Button type="button" aria-disabled={phase === "exporting"} onClick={() => void download()}>{c.markerDownload}</Button>
          <p className="review-muted">{c.markerDownloadNote}</p>
        </div>}
      </>}
      <p role="status" aria-atomic="true" className="review-muted">{message}</p>
    </form>
  </details>;
}
