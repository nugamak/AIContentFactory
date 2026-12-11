import { useEffect, useRef, useState } from "react";
import { errorMessage, postWav } from "../api/client";
import { useLocalCopy } from "./socialTools";

export type SavedSpeech = {text: string; voice: string; available: boolean; seconds: number};

export function DailyShotVoice({root, packet, scene, speech, disabled, useLine}: {
  root: string; packet: string; scene: string; speech: SavedSpeech; disabled: boolean; useLine: (file: File) => void;
}) {
  const t = useLocalCopy();
  const request = useRef<AbortController | null>(null);
  const [wav, setWav] = useState<File | null>(null);
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  useEffect(() => () => request.current?.abort(), []);
  useEffect(() => {
    if (!wav) { setUrl(""); return; }
    const objectUrl = URL.createObjectURL(wav);
    setUrl(objectUrl);
    return () => URL.revokeObjectURL(objectUrl);
  }, [wav]);
  async function generate() {
    if (request.current || disabled || !speech.available) return;
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setProblem("");
    try {
      const audio = await postWav(root + "/assembly/dialogue", {packet_sha256:packet, scene_id:scene}, controller.signal);
      if (!controller.signal.aborted) setWav(new File([audio], "dialogue.wav", {type:"audio/wav"}));
    } catch (error) {
      if (!controller.signal.aborted) setProblem(errorMessage(error));
    } finally {
      request.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }
  return <section className="stack-sm" aria-label={t("Реплика из раскадровки", "Storyboard dialogue")}>
    <p>{speech.text}</p>
    <p>{speech.voice} · {speech.seconds} {t("с", "s")}</p>
    {!speech.available && <p>{t("Сохранённый голос не настроен на этом ПК.", "The saved voice is not configured on this PC.")}</p>}
    <button type="button" disabled={disabled || busy || !speech.available} onClick={() => void generate()}>
      {t("Озвучить сохранённую реплику", "Synthesize saved dialogue")}</button>
    {busy && <p role="status">{t("Создаём запись локально…", "Generating speech locally…")}</p>}
    {problem && <p role="alert">{problem.includes("AVATAR_TTS_WAV_INVALID") ?
      t("Реплика не поместилась в сцену или синтезатор вернул некорректный звук.",
        "The line did not fit the shot, or the synthesizer returned invalid audio.") : problem}</p>}
    {url && wav && <>
      <audio src={url} controls aria-label={t("Прослушать реплику сцены", "Listen to shot dialogue")}/>
      <button type="button" disabled={disabled || busy} onClick={() => useLine(wav)}>
        {t("Использовать эту запись в сцене", "Use this recording in the shot")}</button>
    </>}
  </section>;
}
