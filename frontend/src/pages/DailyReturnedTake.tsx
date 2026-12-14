import { DailyGeneration } from "./DailyGeneration";
import { useEffect, useRef, useState } from "react";
import { DailyPrediction } from "./DailyPrediction";
import { api, errorMessage } from "../api/client";
import { Button } from "../components/primitives";
import { useLocalCopy } from "./socialTools";

type Props = {
  root: string; slug: string; packet: string; scene: string; direction: string; prompt: string;
  disabled: boolean; refresh: () => Promise<unknown>;
  imported: {digest: string; grant_sha256?: string; provider?: string}[];
};

export function DailyReturnedTake({root, slug, packet, scene, direction, prompt, disabled, refresh, imported}: Props) {
  const t = useLocalCopy();
  const [file, setFile] = useState<File | null>(null);
  const [provider, setProvider] = useState("");
  const [rights, setRights] = useState("OWN");
  const [evidence, setEvidence] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [attached, setAttached] = useState("");
  const [withdrawal, setWithdrawal] = useState("");
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);

  async function withdraw() {
    const take = imported.find(item => item.grant_sha256 === withdrawal);
    if (!take || request.current || disabled) return;
    const ctl = new AbortController();
    request.current = ctl; setBusy(true); setProblem("");
    try {
      await api(root + "/assembly/returned-takes/withdraw", "POST", {
        packet_sha256: packet, scene_id: scene, digest: take.digest, grant_sha256: withdrawal,
      }, {signal: ctl.signal});
      await refresh();
      if (!ctl.signal.aborted) {setWithdrawal(""); setAttached("");}
    } catch (error) {
      if (!ctl.signal.aborted) setProblem(errorMessage(error));
    } finally {
      if (!ctl.signal.aborted) setBusy(false);
      request.current = null;
    }
  }

  async function attach() {
    if (request.current || disabled || !file || !provider.trim() || !evidence.trim() || !confirmed) return;
    const ctl = new AbortController();
    request.current = ctl;
    setBusy(true);
    setProblem("");
    try {
      const {digest} = await api<{digest: string}>(
        `/api/accounts/${encodeURIComponent(slug)}/creative-library/references?media=video&rights=${rights}`,
        "POST", undefined, {raw: file, signal: ctl.signal});
      await api(root + "/assembly/returned-takes", "POST", {
        packet_sha256: packet, scene_id: scene, direction_sha256: direction, digest, rights,
        evidence: evidence.trim(), provider: provider.trim(), fictional_visual_only: true,
      }, {signal: ctl.signal});
      await refresh();
      if (!ctl.signal.aborted) setAttached(digest);
    } catch (error) {
      if (!ctl.signal.aborted) setProblem(errorMessage(error));
    } finally {
      if (!ctl.signal.aborted) setBusy(false);
      request.current = null;
    }
  }

  return <details>
    <summary>{t("Импортировать дубль от исполнителя", "Import a take from a provider")}</summary>
    <label>{t("Задание этой сцены", "Prompt for this shot")}<textarea readOnly value={prompt} rows={3}/></label>
    <DailyGeneration key={root + packet + scene + direction} root={root} packet={packet} scene={scene}
      direction={direction} prompt={prompt} disabled={disabled || busy} refresh={refresh} imported={imported}/>
    <DailyPrediction key={root + packet + scene} root={root} packet={packet} scene={scene} direction={direction}
      disabled={disabled || busy} refresh={refresh} imported={imported}/>
    <p>{t("Выберите полученный MP4 до 4 МиБ. Монтаж использует только изображение. Озвучку можно добавить отдельно.",
      "Choose the returned MP4, up to 4 MiB. The edit uses its picture only. You can add narration separately.")}</p>
    <fieldset disabled={disabled || busy} className="stack-sm" onChange={() => {setAttached(""); setProblem("");}}>
      <legend>{t("Файл и права", "File and rights")}</legend>
      <label>MP4<input type="file" accept=".mp4,video/mp4" onChange={event => {
        const next = event.currentTarget.files?.[0];
        setFile(next ?? null); setConfirmed(false);
      }}/></label>
      {file && (file.size === 0 || file.size > 4*1024*1024) &&
        <p role="alert">{t("Выберите непустой MP4 до 4 МиБ.", "Choose a non-empty MP4 of at most 4 MiB.")}</p>}
      <label>{t("Исполнитель или программа", "Provider or application")}<input value={provider} maxLength={80}
        onChange={e => {setProvider(e.target.value); setConfirmed(false);}}/></label>
      <label>{t("Права на дубль", "Take rights")}<select value={rights} onChange={e => {setRights(e.target.value); setConfirmed(false);}}>
        <option>OWN</option><option>LICENSED</option></select></label>
      <label>{t("Основание для использования в монтаже", "Permission to edit this footage")}<input value={evidence} maxLength={300}
        onChange={e => {setEvidence(e.target.value); setConfirmed(false);}}/></label>
      <label><input type="checkbox" checked={confirmed} onChange={e => setConfirmed(e.target.checked)}/>
        {t(" Подтверждаю права на локальный монтаж. В кадре нет реальных людей.", " I hold local editing rights. No real people appear in this take.")}</label>
      <Button disabled={!file || !file.size || file.size > 4*1024*1024 || !confirmed || !provider.trim() || !evidence.trim() || !!attached}
        onClick={() => void attach()}>{t("Привязать к этой сцене", "Attach to this shot")}</Button>
    </fieldset>
    <p role="status">{attached && t(`Дубль ${attached.slice(0,12)} доступен в выборе этой сцены.`,
      `Take ${attached.slice(0,12)} is available in this shot’s source list.`)}</p>
    {problem && <p role="alert">{problem}</p>}
    {imported.length > 0 && <fieldset className="stack-sm" disabled={disabled || busy}>
      <legend>{t("Отзыв права на локальный монтаж", "Withdraw local editing permission")}</legend>
      <label>{t("Привязанный дубль", "Attached take")}<select value={withdrawal} onChange={e => setWithdrawal(e.target.value)}>
        <option value="">{t("Выберите дубль", "Choose a take")}</option>
        {imported.map(item => <option key={item.digest} value={item.grant_sha256}>{item.provider} · {item.digest.slice(0,12)}</option>)}
      </select></label>
      <Button disabled={!withdrawal} onClick={() => void withdraw()}>{t("Отозвать для этой сцены", "Withdraw for this shot")}</Button>
    </fieldset>}
  </details>;
}
