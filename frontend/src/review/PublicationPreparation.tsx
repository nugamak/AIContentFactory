import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, ApiError } from "../api/client";
import { YouTubePackagePreview } from "./YouTubePackagePreview";
import { Button } from "../components/primitives";
import type { reviewCopy } from "./messages";

export type PreparationBinding = { decision_id: string; rights_version: number; sha256: string };
type Copy = ReturnType<typeof reviewCopy>;
type Channel = { id: string; channel_id: string; selected: boolean };
export type PreparationReceipt = PreparationBinding & {
  id: string; state: string; content_item_id: string; edit_version_id: string; artifact_id: string;
  connection_id: string; generation: number;
};
type Props = { accountPath: string; path: string; itemId: string; editId: string; artifactId: string; binding: PreparationBinding; c: Copy };

export function PublicationPreparation(props: Props) {
  const { accountPath, c } = props;
  const channels = useQuery({
    queryKey: ["preparation-destinations", accountPath],
    queryFn: ({ signal }) => api<{ channels: Channel[] }>(accountPath + "/youtube-channels", "GET", undefined, { signal }),
    retry: false, staleTime: 0,
  });
  if (channels.isPending) return <p className="review-muted">{c.prepareLoading}</p>;
  const selected = Array.isArray(channels.data?.channels) ? channels.data.channels.filter(channel => channel?.selected === true) : null;
  if (channels.isError || !selected || selected.length > 1) return <div>
    <p role="status">{c.prepareReadFailed}</p>
    <Button onClick={() => void channels.refetch()}>{c.prepareRefresh}</Button>
  </div>;
  const [channel] = selected;
  if (!channel) return <p className="review-muted">{c.prepareNoChannel}</p>;
  if (!channel.id || !/^UC[A-Za-z0-9_-]{22}$/.test(channel.channel_id)) return <p role="status">{c.prepareReadFailed}</p>;
  return <Destination key={channel.id} {...props} channel={channel} />;
}

function belongsTo(row: PreparationReceipt, itemId: string, editId: string, connectionId: string) {
  return row?.state === "PREPARED" && row.content_item_id === itemId && row.edit_version_id === editId &&
    row.connection_id === connectionId && Number.isSafeInteger(row.generation) && row.generation > 0 &&
    typeof row.id === "string" && !!row.id && typeof row.artifact_id === "string" && !!row.artifact_id &&
    typeof row.decision_id === "string" && !!row.decision_id && Number.isSafeInteger(row.rights_version) &&
    row.rights_version > 0 && typeof row.sha256 === "string" && /^[a-f0-9]{64}$/.test(row.sha256);
}

function Destination({ path, itemId, editId, artifactId, binding, channel, c }: Props & { channel: Channel }) {
  const url = path + "/versions/" + encodeURIComponent(editId) + "/publication-preparations/" + encodeURIComponent(channel.id);
  const [attempt, setAttempt] = useState(0);
  const [receipt, setReceipt] = useState<PreparationReceipt | null>(null);
  const [phase, setPhase] = useState<"loading" | "ready" | "saving" | "changed" | "uncertain" | "failed">("loading");
  const pending = useRef<AbortController | null>(null);
  const matches = (r: PreparationReceipt) => r.artifact_id === artifactId && r.sha256 === binding.sha256 &&
    r.decision_id === binding.decision_id && r.rights_version === binding.rights_version;

  useEffect(() => {
    const controller = new AbortController();
    setPhase("loading");
    setReceipt(null);
    api<PreparationReceipt>(url, "GET", undefined, { signal: controller.signal }).then(row => {
      if (controller.signal.aborted) return;
      if (!belongsTo(row, itemId, editId, channel.id)) { setPhase("failed"); return; }
      setReceipt(row);
      setPhase("ready");
    }).catch(error => {
      if (controller.signal.aborted) return;
      if (error instanceof ApiError && error.status === 404 && error.code === "PUBLICATION_NOT_FOUND") setPhase("ready");
      else setPhase("failed");
    });
    return () => { controller.abort(); pending.current?.abort(); };
  }, [url, itemId, editId, channel.id, attempt]);

  async function prepare() {
    if (phase !== "ready" || pending.current || (receipt && matches(receipt))) return;
    const controller = new AbortController();
    pending.current = controller;
    setPhase("saving");
    try {
      const row = await api<PreparationReceipt>(url, "PUT", {
        artifact_id: artifactId, decision_id: binding.decision_id, rights_version: binding.rights_version,
        expected_generation: receipt?.generation ?? 0,
      }, { signal: controller.signal });
      if (controller.signal.aborted) return;
      if (!belongsTo(row, itemId, editId, channel.id) || !matches(row)) { setPhase("uncertain"); return; }
      setReceipt(row);
      setPhase("ready");
    } catch (error) {
      if (!controller.signal.aborted) setPhase(error instanceof ApiError && error.status === 409 ? "changed" : "uncertain");
    } finally {
      if (pending.current === controller) pending.current = null;
    }
  }
  const saved = receipt !== null && matches(receipt);
  const status = phase === "loading" ? c.prepareLoading : phase === "saving" ? c.prepareBusy :
    phase === "changed" ? c.prepareChanged : phase === "uncertain" ? c.prepareUncertain :
    phase === "failed" ? c.prepareReadFailed : saved ? c.prepareSaved : receipt ? c.prepareOlder : "";
  const readAgain = phase === "failed" || phase === "uncertain";
  return <div className="stack">
    <p>{c.prepareFor}: <span className="mono" translate="no">{channel.channel_id}</span></p>
    <p role="status" aria-atomic="true" className="review-muted">{status}</p>
    <div>
      <Button aria-disabled={!readAgain && (phase !== "ready" || saved)} onClick={() => {
        if (readAgain) setAttempt(n => n + 1);
        else void prepare();
      }}>{readAgain ? c.prepareRefresh : receipt && !saved ? c.prepareReplace : c.prepareLocal}</Button>
    </div>
    {phase === "ready" && receipt && saved && <YouTubePackagePreview key={url + "/" + receipt.generation}
      url={url} receipt={receipt} c={c} />}
  </div>;
}
