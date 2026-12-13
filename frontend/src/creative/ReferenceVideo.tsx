import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, ApiError } from "../api/client";
import type { Language, Message, Plan, Pointer, Summary } from "./types";

type Frame = {ordinal: number; source_us: number; source_pts: number};
type Analysis = {
  sha256: string;
  duration_us: number;
  decoded_frame_count: number;
  source_sha256: string;
  suggested_cuts: number[];
  frames: Frame[];
};
type Status = {job_id: string | null; state: string; error_code: string | null; analysis: Analysis | null};
type Grant = {digest: string; rights: "OWN" | "LICENSED"; evidence: string};
const terminal = new Set(["NOT_STARTED", "COMPLETED", "FAILED", "CANCELLED", "DEAD_LETTER"]);
const maxBytes = 4 * 1024 * 1024;
const displayedSeconds = (micros: number) => (micros / 1_000_000).toFixed(3);

interface Props {
  root: string;
  active: boolean;
  language: Language;
  t: Message;
  actors: Summary[];
  actor: Pointer;
  openDraft: (plan: Plan) => void;
}

function message(t: Message, code: string | null) {
  switch (code) {
    case "REFERENCE_TIMEOUT":
      return t("Анализ не уложился в отведённое время. Попробуйте меньший клип.", "Analysis timed out. Try a smaller clip.");
    case "REFERENCE_FFMPEG_MISSING":
      return t("CPU-воркеру нужны FFmpeg и FFprobe.", "The CPU worker needs FFmpeg and FFprobe.");
    case "LOCAL_REFERENCE_TOO_LARGE":
      return t("Размер MP4 превышает 4 МиБ.", "The MP4 is larger than 4 MiB.");
    case "REFERENCE_TOO_MANY_CUTS":
      return t("Разделите референс на клипы по 20 сцен или меньше.", "Split the reference into clips with 20 shots or fewer.");
    case "REFERENCE_FACTORY_STOPPED":
      return t("Очередь Factory остановлена.", "The Factory queue is stopped.");
    case "REFERENCE_DECODE_FAILED":
    case "LOCAL_MEDIA_TYPE_UNSUPPORTED":
    case "REFERENCE_CLOCK_UNSUPPORTED":
    case "REFERENCE_DURATION_UNSUPPORTED":
    case "REFERENCE_VIDEO_UNSUPPORTED":
      return t("Не удалось прочитать видеошкалу. Выберите локальный MP4 длительностью до 2 минут.",
        "The video clock could not be read. Choose a local MP4 up to 2 minutes long.");
    default:
      return t("Не удалось подготовить референс. Повторите попытку или проверьте очередь.",
        "The reference could not be prepared. Retry or check the queue.");
  }
}

export function ReferenceVideo(props: Props) {
  const {root, active, t} = props;
  const endpoint = root + "/reference-analyses";
  const [file, setFile] = useState<File | null>(null);
  const [rights, setRights] = useState<Grant["rights"] | "">("");
  const [evidence, setEvidence] = useState("");
  const [jobId, setJobId] = useState<string | null>(null);
  const [lastGrant, setLastGrant] = useState<{jobId: string; grant: Grant} | null>(null);
  const [problem, setProblem] = useState("");
  const [uploading, setUploading] = useState(false);
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);

  const status = useQuery({
    queryKey: ["creative-reference-analysis", root, jobId],
    queryFn: ({signal}) => api<Status>(endpoint + (jobId ? "?job_id=" + jobId : ""), "GET", undefined, {signal}),
    enabled: active,
    refetchInterval: query => query.state.data && !terminal.has(query.state.data.state) ? 1000 : false,
  });
  const job = status.data;

  async function submit(retry = false) {
    if (uploading || (retry ? !lastGrant : !file || !rights || !evidence.trim() || file.size > maxBytes)) return;
    const control = new AbortController();
    request.current = control;
    setUploading(true);
    setProblem("");
    try {
      let grant;
      if (retry && lastGrant) {
        grant = {...lastGrant.grant, retry_job_id: lastGrant.jobId};
      } else if (file && rights) {
        const query = new URLSearchParams({media: "video", rights});
        const {digest} = await api<{digest: string}>(root + "/references?" + query, "POST", undefined,
          {raw: file, signal: control.signal});
        grant = {digest, rights, evidence: evidence.trim()};
      } else {
        return;
      }
      const state = await api<Status>(endpoint, "POST", grant, {signal: control.signal});
      if (control.signal.aborted || !state.job_id) return;
      setLastGrant({jobId: state.job_id, grant: {digest: grant.digest, rights: grant.rights, evidence: grant.evidence}});
      if (state.job_id === jobId) void status.refetch();
      else setJobId(state.job_id);
    } catch (error) {
      if (!control.signal.aborted) setProblem(message(t, error instanceof ApiError ? error.code : null));
    } finally {
      if (!control.signal.aborted) setUploading(false);
    }
  }

  const running = Boolean(job && !terminal.has(job.state));
  return <section className="creative-reference-video" aria-labelledby="creative-reference-video-title">
    <h2 id="creative-reference-video-title">{t("Раскадровка по референсному видео", "Storyboard from a reference video")}</h2>
    <p>{t("Локальный MP4 до 4 МиБ и 2 минут. Выберите границы сцен на извлечённых кадрах.",
      "Local MP4 up to 4 MiB and 2 minutes. Choose shot boundaries on the extracted frames.")}</p>
    <div className="creative-grid">
      <label>{t("Референсное видео (MP4)", "Reference video (MP4)")}
        <input type="file" accept=".mp4,video/mp4" onChange={event => {
          setFile(event.currentTarget.files?.[0] ?? null);
          setProblem("");
        }}/></label>
      <label>{t("Права на анализ", "Analysis rights")}
        <select value={rights} onChange={event => setRights(event.target.value as typeof rights)}>
          <option value="">{t("Выберите основание", "Choose permission")}</option>
          <option value="OWN">{t("Моё видео", "I own the video")}</option>
          <option value="LICENSED">{t("Есть разрешение на анализ", "I have permission to analyze it")}</option>
        </select></label>
      <label>{t("Источник или подтверждение прав", "Source or permission evidence")}
        <input value={evidence} maxLength={100} onChange={event => setEvidence(event.target.value)} /></label>
    </div>
    <button className="creative-primary" type="button" disabled={uploading || running || !file || file.size > maxBytes ||
        !rights || !evidence.trim()} onClick={() => void submit()}>
      {t("Найти границы сцен", "Find shot boundaries")}
    </button>
    {file && file.size > maxBytes && <p role="alert">{message(t, "LOCAL_REFERENCE_TOO_LARGE")}</p>}
    {uploading && <p role="status">{t("Загружаем референс…", "Uploading the reference…")}</p>}
    {running && <p role="status">{t("Анализ в очереди CPU", "Analysis in the CPU queue")} · {job?.state}</p>}
    {(problem || status.isError || job?.error_code) && <p role="alert">{problem || message(t, job?.error_code ?? null)}</p>}
    {job && job.error_code && lastGrant?.jobId === job.job_id && <button type="button" disabled={uploading}
      onClick={() => void submit(true)}>{t("Повторить анализ", "Retry analysis")}</button>}
    {job?.analysis && job.job_id && !uploading && <BoundaryPicker {...props} key={job.job_id}
      endpoint={endpoint + "/" + job.job_id} analysis={job.analysis}/>}
  </section>;
}

function BoundaryPicker({endpoint, analysis, actors, actor, language, t, openDraft}: Props & {
  endpoint: string; analysis: Analysis;
}) {
  const [cuts, setCuts] = useState(analysis.suggested_cuts);
  const [selectedActor, setSelectedActor] = useState("");
  const [opening, setOpening] = useState(false);
  const [problem, setProblem] = useState("");
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);
  const currentActor = actors.find(person => person.id === (selectedActor || actor.id)) ?? actors[0];
  const version = actor.id === currentActor?.id && !selectedActor ? actor.version : currentActor?.version;

  async function open() {
    if (!currentActor || !version || opening) return;
    const control = new AbortController();
    request.current = control;
    setOpening(true);
    setProblem("");
    try {
      const plan = await api<Plan>(endpoint + "/draft", "POST", {
        sha256: analysis.sha256, character: {id: currentActor.id, version}, language, cuts,
      }, {signal: control.signal});
      if (!control.signal.aborted) openDraft(plan);
    } catch (error) {
      if (!control.signal.aborted) setProblem(message(t, error instanceof ApiError ? error.code : null));
    } finally {
      if (!control.signal.aborted) setOpening(false);
    }
  }
  return <>
    <h3>{t("Границы сцен", "Shot boundaries")}</h3>
    <p>{displayedSeconds(analysis.duration_us)} {t("с", "s")} · {analysis.decoded_frame_count} {t("кадров", "frames")}
      {" · "}{t("Сцен в черновике", "Draft shots")}: {cuts.length + 1}</p>
    <p>{t("Выбранный кадр начинает новую сцену. Начало и конец ролика фиксированы.",
      "A selected frame starts a new shot. The video's start and end are fixed.")}</p>
    <ol className="creative-reference-frames" aria-label={t("Кадры для выбора границ", "Boundary frames")}>
      {analysis.frames.map(frame => {
        const selected = cuts.includes(frame.ordinal);
        const name = t("Кадр", "Frame") + " " + frame.ordinal;
        const label = name + " · " + displayedSeconds(frame.source_us) + " " + t("с", "s");
        return <li key={frame.ordinal}>
          <button type="button" aria-label={label} aria-pressed={frame.ordinal === 0 || selected}
            disabled={opening || frame.ordinal === 0 || (!selected && cuts.length >= 19)}
            onClick={() => setCuts(current => current.includes(frame.ordinal)
              ? current.filter(ordinal => ordinal !== frame.ordinal) : [...current, frame.ordinal].sort((a,b) => a-b))}>
            <img src={endpoint + "/frames/" + frame.ordinal} loading="lazy" alt="" />
            <span>{name}</span>
            <small>{displayedSeconds(frame.source_us)} {t("с", "s")}{frame.ordinal === 0
              ? " · " + t("Начало", "Start") : selected ? " · " + t("Граница", "Cut") : ""}</small>
            {analysis.suggested_cuts.includes(frame.ordinal) && <small>{t("Предложено", "Suggested")}</small>}
          </button>
        </li>;
      })}
    </ol>
    <div className="creative-grid">
      <label>{t("Персонаж для черновика", "Character for the draft")}
        <select value={currentActor?.id ?? ""} onChange={event => setSelectedActor(event.target.value)}>
          {!currentActor && <option value="">{t("Создайте персонажа в библиотеке", "Create a library character")}</option>}
          {actors.map(person => <option value={person.id} key={person.id}>{person.name} v{person.id === currentActor?.id
            ? version : person.version}</option>)}
        </select></label>
      <button type="button" className="creative-primary" disabled={opening || !currentActor}
        onClick={() => void open()}>{t("Открыть черновик в раскадровке", "Open draft in storyboard")}</button>
    </div>
    {problem && <p role="alert">{problem}</p>}
  </>;
}
