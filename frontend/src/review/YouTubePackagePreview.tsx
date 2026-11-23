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
  const [phase, setPhase] = useState<"idle" | "busy" | "ready" | "invalid" | "changed" | "failed">("idle");
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);

  function edited() {
    request.current?.abort();
    request.current = null;
    setPhase("idle");
  }

  async function preview() {
    if (request.current) return;
    if (!title.trim() || Array.from(title).length > 100 || new TextEncoder().encode(description).length > 5000 ||
        /[<>]/.test(title) || /[<>]/.test(description)) {
      setPhase("invalid");
      return;
    }
    const controller = new AbortController();
    request.current = controller;
    setPhase("busy");
    const kids = audience === "" ? undefined : audience === "yes";
    const syntheticMedia = synthetic === "" ? undefined : synthetic === "yes";
    try {
      const result = await api<Package>(url + "/youtube-package-preview", "POST", {
        expected_generation: receipt.generation, title, description, made_for_kids: kids, contains_synthetic_media: syntheticMedia,
      }, { signal: controller.signal });
      if (controller.signal.aborted) return;
      const video = result?.video;
      const exact = result?.local_preview === true && samePreparation(result.receipt, receipt) &&
        video?.snippet?.title === title && video.snippet.description === description &&
        video.status?.privacyStatus === "private" && video.status.selfDeclaredMadeForKids === kids &&
        video.status.containsSyntheticMedia === syntheticMedia && !("publishAt" in video.status);
      setPhase(exact ? "ready" : "failed");
    } catch (error) {
      if (!controller.signal.aborted) setPhase(error instanceof ApiError && (error.status === 409 || error.status === 404) ?
        "changed" : error instanceof ApiError && error.status === 422 ? "invalid" : "failed");
    } finally {
      if (request.current === controller) request.current = null;
    }
  }

  const message = { idle: "", busy: c.packageChecking, ready: c.packageReady, invalid: c.packageInvalid,
    changed: c.prepareChanged, failed: c.packageFailed }[phase];
  return <details>
    <summary>{c.packageHeading}</summary>
    <form className="stack" onChange={edited} onSubmit={event => { event.preventDefault(); void preview(); }}>
      <label className="review-field">{c.packageTitle}<input required value={title} onChange={event => setTitle(event.target.value)} /></label>
      <label className="review-field">{c.packageDescription}
        <textarea rows={3} value={description} onChange={event => setDescription(event.target.value)} />
      </label>
      <DeclarationField label={c.packageAudience} value={audience} change={setAudience} c={c} />
      <DeclarationField label={c.packageSynthetic} value={synthetic} change={setSynthetic} c={c} />
      <div><Button type="submit" aria-disabled={phase === "busy"}>{c.packageCheck}</Button></div>
      <p role="status" aria-atomic="true" className="review-muted">{message}</p>
    </form>
  </details>;
}
