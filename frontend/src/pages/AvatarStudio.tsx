import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { ApiError, api, postWav } from "../api/client";
import { PageHeader } from "../components/PageHeader";
import { Button, ButtonLink, Card } from "../components/primitives";
import type { VoiceProfile } from "../creative/types";
import { accountPath, useCurrentAccount } from "../layout/AccountContext";
import { useLocalCopy } from "./socialTools";
import "./avatar.css";

type Copy = ReturnType<typeof useLocalCopy>;
type Profile = "standard" | "economy";
type Rights = "OWN" | "LICENSED";
type Job = { id: string; state: string; character: string; seconds: number; profile: Profile;
  sha256: string | null; error: string | null; metrics: { wall_s: number } | null };
type Studio = { available: boolean; reason: string | null; openedit_configured: boolean; speech_configured: boolean;
  speech_profiles?: VoiceProfile[];
  profiles: Record<Profile, [number, number, number]>; vram_admission_mb: number; jobs: Job[] };
type Character = { id: string; name: string; versions: number[]; rigs?: Record<string, string>;
  voices?: Record<string, VoiceProfile> };
type Review = { run_id: string; item_id: string };

const running = (state: string) => ["QUEUED", "LEASED", "RUNNING", "WAITING_RESOURCE", "RETRY_SCHEDULED"].includes(state);
const labels: Record<string, [string, string]> = {
  QUEUED: ["В очереди", "Queued"], LEASED: ["Подготовка", "Starting"], RUNNING: ["Локальная генерация", "Generating locally"],
  WAITING_RESOURCE: ["Ожидание GPU", "Waiting for GPU"], RETRY_SCHEDULED: ["Ожидание восстановления", "Waiting for recovery"],
  COMPLETED: ["Видео готово", "Video ready"], CANCELLED: ["Отменено", "Cancelled"],
  FAILED: ["Генерация остановлена", "Generation failed"], DEAD_LETTER: ["Попытки исчерпаны", "Attempts exhausted"],
};
const explanations: Record<string, [string, string]> = {
  AVATAR_GPU_DISABLED: ["GPU отключён в настройках Factory.", "Factory GPU processing is disabled."],
  AVATAR_MODEL_MISSING: ["Закреплённая модель Mark не найдена.", "The pinned Mark model is missing."],
  AVATAR_MODEL_CHANGED: ["Файлы Mark не совпадают с проверенной версией.", "The Mark files differ from the verified release."],
  AVATAR_RUNTIME_REQUIRED: ["Требуется настроенное окружение Mark.", "The Mark runtime needs to be configured."],
  AVATAR_RUNTIME_CHANGED: ["Окружение Mark изменилось.", "The Mark runtime has changed."],
  AVATAR_RIG_CHANGED: ["Файлы закреплённого рига изменились.", "The pinned rig files have changed."],
  AVATAR_CHARACTER_NOT_FOUND: ["Выбранная версия персонажа недоступна.", "The selected character version is unavailable."],
  AVATAR_WAV_INVALID: ["Проверьте формат WAV и длительность.", "Check the WAV format and duration."],
  AVATAR_TTS_WAV_INVALID: ["Сократите текст или выберите более длинный дубль.", "Shorten the text or choose a longer take."],
  AVATAR_TTS_TEXT_INVALID: ["Введите текст для озвучки.", "Enter text to synthesize."],
  AVATAR_TTS_PROFILE_REQUIRED: ["Сохраните голос в версии персонажа.", "Save a voice on the character revision."],
  AVATAR_TTS_UNCONFIGURED: ["Настройте локальный синтез для выбранного голоса.", "Configure the local synthesizer for this voice."],
  AVATAR_TTS_RUNTIME_CHANGED: ["Файлы синтезатора или голоса отличаются от закреплённых.", "The configured synthesizer or voice files differ from their pins."],
  AVATAR_TTS_BUSY: ["Piper озвучивает другую реплику. Повторите после её завершения.", "Piper is generating another line. Try again when it finishes."],
  AVATAR_TTS_FAILED: ["Локальный синтез завершился ошибкой.", "Local speech synthesis failed."],
  AVATAR_AUDIO_SILENT: ["В записи недостаточно слышимого звука.", "The recording has too little audible sound."],
  AVATAR_ARTIFACT_CHANGED: ["Файл видео не совпадает с квитанцией.", "The video file differs from its receipt."],
  AVATAR_RIGHTS_CHANGED: ["Подтверждённые права изменились.", "The recorded rights have changed."],
  AVATAR_CUDA_UNAVAILABLE: ["Окружение Mark не запустилось на CUDA.", "Mark could not start on CUDA."],
  AVATAR_CUDA_PARTITION_CHANGED: ["Проверка выполнения модели на CUDA не пройдена.", "The model did not pass the CUDA execution check."],
  OPENEDIT_RUNTIME_UNAVAILABLE: ["Для передачи в Review требуется настроенный OpenEdit.", "Opening this video in Review requires a configured OpenEdit runtime."],
  VRAM_LOW: ["Недостаточно свободной видеопамяти.", "Not enough VRAM is available."],
};

function stateLabel(t: Copy, state: string) {
  const label = labels[state];
  return label ? t(...label) : state;
}
function problem(t: Copy, error: unknown) {
  const code = error instanceof ApiError ? error.code : "";
  return explain(t, code) || t("Не удалось выполнить запрос. Обновите список заданий перед повтором.",
    "The request did not complete. Refresh the job list before trying again.");
}
function explain(t: Copy, code: string | null | undefined) {
  return code && explanations[code] ? t(...explanations[code]) : "";
}

export default function AvatarStudio() {
  const { account } = useCurrentAccount();
  return account ? <StudioForm key={account.slug} slug={account.slug} name={account.name} /> : null;
}

function StudioForm({ slug, name }: { slug: string; name: string }) {
  const t = useLocalCopy();
  const root = "/api/accounts/" + encodeURIComponent(slug) + "/avatar";
  const studio = useQuery({ queryKey: ["avatar-studio", slug], retry: false,
    queryFn: ({ signal }) => api<Studio>(root, "GET", undefined, { signal }),
    refetchInterval: query => query.state.data?.jobs.some(job => running(job.state)) ? 1500 : false });
  const characters = useQuery({ queryKey: ["avatar-characters", slug], retry: false,
    queryFn: ({ signal }) => api<Character[]>(root + "/characters", "GET", undefined, { signal }) });
  const [character, setCharacter] = useState("");
  const [version, setVersion] = useState(1);
  const [recording, setRecording] = useState<File | null>(null);
  const [source, setSource] = useState<"recording" | "text">("recording");
  const [text, setText] = useState("");
  const [speech, setSpeech] = useState<Blob | null>(null);
  const [speechUrl, setSpeechUrl] = useState("");
  useEffect(() => {
    if (!speech) {
      setSpeechUrl("");
      return;
    }
    const url = URL.createObjectURL(speech);
    setSpeechUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [speech]);
  const [rights, setRights] = useState<Rights>("OWN");
  const [basis, setBasis] = useState("");
  const [consent, setConsent] = useState(false);
  const [seconds, setSeconds] = useState(15);
  const [profile, setProfile] = useState<Profile>("standard");
  const [expression, setExpression] = useState("natural");
  const [selected, setSelected] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [review, setReview] = useState<(Review & { job: string }) | null>(null);
  const action = useRef<AbortController | null>(null);
  useEffect(() => () => action.current?.abort(), []);
  const data = studio.data;
  const records = data?.jobs ?? [];
  const job = records.find(job => job.id === selected) ?? records[0];
  const chosen = characters.data?.find(row => row.id === character);
  const voice = chosen?.voices?.[version];
  const speechConfigured = voice && (data?.speech_profiles?.includes(voice) ?? (voice.startsWith("espeak-") && data?.speech_configured));
  const usingSpeech = source === "text" && Boolean(voice);
  const file = usingSpeech ? speech : recording;
  const [width, height, cadence] = data?.profiles[profile] ?? [];
  const canStart = Boolean(data?.available && chosen && file && consent && basis.trim());
  const canOpen = job?.state === "COMPLETED" && job.seconds === 15 && !!job.sha256 && data?.openedit_configured;
  const media = job?.sha256 ? root + "/jobs/" + job.id + "/video" : null;

  async function act(run: (signal: AbortSignal) => Promise<void>) {
    if (action.current) return;
    const controller = new AbortController();
    action.current = controller;
    setBusy(true);
    setMessage("");
    try {
      await run(controller.signal);
    } catch (error) {
      if (!controller.signal.aborted) setMessage(problem(t, error));
    } finally {
      if (action.current === controller) action.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  return <>
    <PageHeader eyebrow={name} title={t("Студия аватаров", "Avatar Studio")}
      description={t("Создайте говорящего 3D-персонажа из записи или текста на этом ПК.", "Create a talking 3D character from a recording or text on this PC.")}
      actions={<ButtonLink to={accountPath(slug, "creative-library")}>{t("Библиотека персонажей", "Character Bible")}</ButtonLink>} />
    <div className="avatar-studio">
      <Card><form className="stack" onSubmit={event => {
        event.preventDefault();
        if (!canStart || !file) return;
        void act(async signal => {
          const ref = await api<{ digest: string }>(
            "/api/accounts/" + encodeURIComponent(slug) + "/creative-library/references?media=audio&rights=" + rights,
            "POST", undefined, { raw: file, signal });
          const result = await api<{ job_id: string }>(root + "/jobs", "POST", {
            character_id: character, character_version: version, audio_sha256: ref.digest,
            seconds, profile, expression, rights, rights_basis: basis.trim(), rights_confirmed: true,
          }, { signal });
          if (!signal.aborted) { setSelected(result.job_id); await studio.refetch(); }
        });
      }}>
        <h2>{t("Новый дубль", "New take")}</h2>
        {chosen && <p>{t("Риг этой версии персонажа", "Rig for this character version")} · {
          chosen.rigs?.[version] === "tavi/1" ? t("Тави · v1", "Tavi · v1") : t("Мира · v1", "Mira · v1")
        }</p>}
        <fieldset className="avatar-fields" disabled={busy}>
          <label className="field">{t("Персонаж", "Character")}
            <select className="input" value={character} onChange={event => {
              const next = characters.data?.find(row => row.id === event.target.value);
              setCharacter(next?.id ?? ""); setVersion(next?.versions[0] ?? 1); setSpeech(null); setConsent(false);
            }}>
              <option value="">{t("Выберите персонажа", "Choose a character")}</option>
              {characters.data?.map(row => <option key={row.id} value={row.id}>{row.name}</option>)}
            </select>
          </label>
          <label className="field">{t("Версия", "Version")}
            <select className="input" value={chosen ? version : ""} disabled={!chosen} onChange={event => {
              setVersion(Number(event.target.value)); setSpeech(null); setConsent(false);
            }}>
              {chosen && chosen.versions.map(number => <option key={number} value={number}>v{number}</option>)}
            </select>
          </label>
          {voice && <label className="field avatar-span">{t("Источник речи", "Speech source")}
            <select className="input" value={source} onChange={event => {
              setSource(event.target.value === "text" ? "text" : "recording");
              setRecording(null); setConsent(false);
            }}>
              <option value="recording">{t("Запись WAV", "WAV recording")}</option>
              <option value="text">{voice.endsWith("-ru/1") ? t("Текст · русский", "Text · Russian") : t("Текст · английский (США)", "Text · English (US)")}</option>
            </select>
          </label>}
          {usingSpeech ? <div className="field avatar-span">
            <label className="field">{t("Текст реплики", "Speech text")}
              <textarea className="input" rows={3} maxLength={600} value={text} onChange={event => {
                setText(event.target.value); setSpeech(null); setConsent(false);
              }} />
            </label>
            {!speechConfigured && <p>{explain(t, "AVATAR_TTS_UNCONFIGURED")}</p>}
            <div className="btn-row">
              <Button type="button" disabled={!speechConfigured || !text.trim()} onClick={() => void act(async signal => {
                const wav = await postWav(root + "/speech", {
                  character_id: character, character_version: version, seconds, text: text.trim(),
                }, signal);
                if (!signal.aborted) { setSpeech(wav); setConsent(false); }
              })}>{t("Создать WAV", "Generate WAV")}</Button>
              {speech && speechUrl && <a href={speechUrl} download="speech.wav">{t("Скачать WAV", "Download WAV")}</a>}
            </div>
            {speech && speechUrl && <audio controls src={speechUrl} aria-label={t("Прослушать реплику", "Listen to speech")} />}
          </div> : <label className="field avatar-span">{t("Запись речи", "Speech recording")}
            <input type="file" accept=".wav,audio/wav" aria-describedby="avatar-wav-help" onChange={event => {
              const next = event.target.files?.[0] ?? null;
              if (next && next.size > 4 * 1024 * 1024) {
                event.target.value = ""; setRecording(null);
                setMessage(t("Выберите WAV размером до 4 МиБ.", "Choose a WAV of 4 MiB or less."));
              } else { setRecording(next); setMessage(""); }
              setConsent(false);
            }} />
            <span id="avatar-wav-help">{t("WAV PCM 16 бит, до 4 МиБ и не длиннее дубля.", "16-bit PCM WAV, up to 4 MiB and no longer than the take.")}</span>
          </label>}
          <label className="field">{t("Длительность", "Duration")}
            <select className="input" value={seconds} onChange={event => {
              setSeconds(Number(event.target.value)); setSpeech(null);
              if (usingSpeech) setConsent(false);
            }}>
              <option value={15}>{t("15 секунд · для Review", "15 seconds · ready for Review")}</option>
              <option value={5}>{t("5 секунд · пробный дубль", "5 seconds · test take")}</option>
            </select>
          </label>
          <label className="field">{t("Качество · 9:16", "Quality · 9:16")}
            <select className="input" value={profile} onChange={event => setProfile(event.target.value as Profile)}>
              <option value="standard">{t("Стандартное", "Standard")}</option>
              <option value="economy">{t("Экономичное", "Economy")}</option>
            </select>
          </label>
          <label className="field">{t("Мимика", "Expression")}
            <select className="input" value={expression} onChange={event => setExpression(event.target.value)}>
              <option value="natural">{t("Естественная", "Natural")}</option>
              <option value="subtle">{t("Сдержанная", "Subtle")}</option>
            </select>
          </label>
          <label className="field">{t("Права на запись", "Recording rights")}
            <select className="input" value={rights} onChange={event => { setRights(event.target.value as Rights); setConsent(false); }}>
              <option value="OWN">{t("Собственная", "Owned")}</option>
              <option value="LICENSED">{t("По лицензии", "Licensed")}</option>
            </select>
          </label>
          <label className="field avatar-span">{t("Основание использования", "Basis for use")}
            <input className="input" value={basis} maxLength={400} onChange={event => {
              setBasis(event.target.value); setConsent(false);
            }} />
          </label>
          <label className="avatar-span avatar-consent"><input type="checkbox" checked={consent}
            onChange={event => setConsent(event.target.checked)} />
            {t("У меня есть права на этот голос и запись для выбранного персонажа.", "I have permission to use this voice and recording for the selected character.")}
          </label>
        </fieldset>
        {width && <p className="avatar-meta">{width}×{height} · {cadence} {t("расчётов мимики в секунду", "facial samples per second")} ·
          {" "}{t("Для старта нужно свободной VRAM:", "Free VRAM required to start:")} {data?.vram_admission_mb} MB</p>}
        {characters.data?.length === 0 && <p>{t("Создайте вымышленного персонажа в Character Bible.", "Create a fictional character in Character Bible.")}</p>}
        {data && !data.available && <p>{explain(t, data.reason) || t("Mark недоступен. Проверьте локальное окружение.", "Mark is unavailable. Check the local runtime.")}</p>}
        {(studio.isError || characters.isError) && <p role="alert">{problem(t, studio.error ?? characters.error)}</p>}
        <div className="btn-row">
          <Button type="submit" variant="primary" disabled={!canStart || busy}>{t("Создать видео", "Generate video")}</Button>
          {(studio.isError || characters.isError) && <Button onClick={() => { void studio.refetch(); void characters.refetch(); }}>{t("Обновить", "Refresh")}</Button>}
        </div>
      </form></Card>
      <Card><div className="stack">
        <h2>{t("Дубли", "Takes")}</h2>
        <p role="status">{studio.isPending ? t("Загрузка заданий…", "Loading jobs…") : job
          ? (stateLabel(t, job.state))
          : t("Дубли этого аккаунта появятся здесь.", "Takes for this account will appear here.")}</p>
        {records.length > 0 && <label className="field">{t("Выбранное задание", "Selected job")}
          <select className="input" value={job?.id} onChange={event => { setSelected(event.target.value); setMessage(""); }}>
            {records.map(row => <option key={row.id} value={row.id}>{row.character} · {row.seconds}s · {row.id.slice(-6)}</option>)}
          </select>
        </label>}
        {explain(t, job?.error) && <p>{explain(t, job?.error)}</p>}
        {message && <p role="alert">{message}</p>}
        {job && running(job.state) && <div><Button disabled={busy} onClick={() => void act(async signal => {
          await api(root + "/jobs/" + job.id + "/cancel", "POST", undefined, { signal });
          if (!signal.aborted) await studio.refetch();
        })}>{t("Отменить задание", "Cancel job")}</Button></div>}
        {media && <video key={media} className="avatar-video" controls preload="metadata" src={media}
          aria-label={t("Воспроизведение дубля", "Take playback")} />}
        {job?.metrics && <p className="avatar-meta">{t("Генерация и рендер:", "Generation and rendering:")} {job.metrics.wall_s.toFixed(1)} s</p>}
        {media && <div className="btn-row"><a href={media} download>{t("Скачать MP4", "Download MP4")}</a>
          {canOpen && <Button disabled={busy} onClick={() => void act(async signal => {
            const result = await api<Review>(root + "/jobs/" + job.id + "/review", "POST", { sha256: job.sha256 }, { signal });
            if (!signal.aborted) setReview({ ...result, job: job.id });
          })}>{t("Передать в OpenEdit и Review", "Send to OpenEdit and Review")}</Button>}
        </div>}
        {media && job?.seconds === 15 && !data?.openedit_configured &&
          <p>{explain(t, "OPENEDIT_RUNTIME_UNAVAILABLE")}</p>}
        {review && review.job === job?.id && <Link to={accountPath(slug, "review") + "?run=" + review.run_id + "&clip=" + review.item_id}>
          {t("Открыть ролик в Review", "Open video in Review")}
        </Link>}
      </div></Card>
    </div>
  </>;
}
