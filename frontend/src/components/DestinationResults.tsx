import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { ChevronRight, Film, Folder, Play, X } from "lucide-react";
import { api } from "../api/client";
import type { ReviewState } from "../review/types";
import type { ControlItem } from "../layout/control";
import type { Account, Platform } from "../api/types";
import { accountPath } from "../layout/AccountContext";
import { useI18n } from "../i18n";
import { socialPath } from "../pages/socialTypes";
import { useLocalCopy } from "../pages/socialTools";
import { useReadRecovery } from "../workflow/useReadRecovery";
import { Button, PlatformMark } from "./primitives";
import { InlineVideo } from "./InlineVideo";
import "./destinations.css";

type Delivery = {
  mode: string; state: string; scheduled_at?: string | null; confirmed_at?: string | null;
  job_id?: string | null;
};
type Video = {
  item_id: string; run_id: string; edit_id: string; artifact_id: string; sha256: string;
  label: string; ready_at: string; available: boolean; duration_us?: number | null;
  // Nullable projection for this exact edit and master, never the latest review of the item.
  item_kind?: "CLIP_EDIT" | "WHOLE_COMPOSITION";
  edit_version_no?: number | null;
  format?: "mp4" | null;
  width?: number | null;
  height?: number | null;
  project?: {kind:"DAILY" | "RUN"; id:string; title:string} | null;
  review_state?: ReviewState | null;
  poster_url: string | null; delivery: Delivery | null;
};
type Destination = {
  id: string; platform: string; label: string; external_id: string; auth_state: string; videos: Video[];
};
type Response = { account_slug: string; timezone: string; destinations: Destination[] };
export type PreviewSelection = { owner: string; key: string; trigger: HTMLButtonElement };
type Props = {
  account: Account; profile?: ControlItem; compact?: boolean; selection: PreviewSelection | null; select: (next: PreviewSelection | null) => void;
};

function keyFor(video: Video, destination?: Destination) {
  return JSON.stringify([destination?.id, video.item_id, video.edit_id, video.artifact_id, video.sha256]);
}

function latest(videos: Video[]) {
  const seen = new Set<string>();
  return [...videos].sort((a,b) => Date.parse(b.ready_at) - Date.parse(a.ready_at)
    || keyFor(b).localeCompare(keyFor(a))).filter(v => {
      const key = keyFor(v);
      if (!v.artifact_id || !v.item_id || !v.edit_id || !v.sha256 || seen.has(key)) return false;
      seen.add(key);
      return true;
    }).slice(0,3);
}

function positive(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value > 0;
}

// Only the master's measured dimensions can establish its format. Keep non-standard
// sizes intact rather than rounding them to the destination's preferred ratio.
function formatOf({width, height}: Video) {
  if (!positive(width) || !positive(height)) return null;
  const pixels = width+" × "+height;
  const ratio = [[16,9],[9,16],[1,1],[4,5],[5,4],[4,3],[3,4]] as const;
  const match = ratio.find(([x,y])=>width*y===height*x);
  return {pixels, short:match ? match.join(":") : width+"×"+height};
}

function timestamp(value?: string | null) {
  return value && /(Z|[+-]\d\d:\d\d)$/.test(value) && Number.isFinite(Date.parse(value)) ? value : null;
}

function useVideoInfo(v: Video, zone: string) {
  const {lang,t:messages} = useI18n();
  const t = useLocalCopy();
  const d = v.delivery;
  const mock = d?.mode === "MOCK";
  const posted = d?.mode === "LIVE" && d.state === "CONFIRMED" && timestamp(d.confirmed_at);
  const planned = d?.state === "SCHEDULED" && timestamp(d.scheduled_at);
  const failed = d && ["FAILED","DEAD_LETTER","REFUSED"].includes(d.state);
  const unknown = t("Нет данных","Unknown");
  const review = v.review_state==="APPROVED" ? t("Одобрено","Approved")
    : v.review_state==="REJECTED" ? t("Отклонено","Rejected")
    : v.review_state==="NEW" ? t("Без решения","Undecided") : unknown;
  const states = messages.enums.jobState;
  const waiting = d && ["LEASED","WAITING_APPROVAL","WAITING_RESOURCE","WAITING_QUOTA","RETRY_SCHEDULED",
    "PUBLISH_STATUS_UNKNOWN"].includes(d.state) ? states[d.state as keyof typeof states] : null;
  const delivery = posted ? t("Опубликовано","Published")
    : planned ? t("В расписании","Scheduled")
    : failed ? t("Сбой публикации","Delivery failed")
    : d?.state==="CANCELLED" ? t("Отменено","Cancelled")
    : d?.state==="QUEUED" ? t("В очереди","Queued")
    : d?.state==="RUNNING" ? t("В процессе","In progress")
    : mock && (d.state==="COMPLETED" || d.state==="CONFIRMED") ? t("Завершён","Completed")
    : waiting ?? unknown;

  const stamp = posted || planned || timestamp(v.ready_at);
  let formatted = "";
  try {
    if (stamp && zone) formatted = new Date(stamp).toLocaleString(lang === "ru" ? "ru-RU" : "en-GB",
      {day:"numeric",month:"short",hour:"2-digit",minute:"2-digit",timeZone:zone});
  } catch { /* No local time without a valid destination timezone. */ }
  const seconds = positive(v.duration_us) ? Math.max(1,Math.round(v.duration_us/1e6)) : 0;
  const p = v.project;
  const project = p?.id && p.title?.trim() && (p.kind==="DAILY" || (p.kind==="RUN" && p.id===v.run_id)) ? p : null;
  return {review, project, formatted, seconds, stamp,
    version: positive(v.edit_version_no) ? "v"+v.edit_version_no : null,
    format: formatOf(v), container: v.format === "mp4" ? "MP4" : null,
    reviewTone: v.review_state==="APPROVED" ? "ok" : v.review_state==="REJECTED" ? "error" : "neutral",
    publication: mock ? t("Тест · ","Test · ")+delivery : delivery,
    publicationTone: failed ? "error" : posted ? "ok" : planned ? "planned" : "neutral",
    dateShort: posted ? t("Пост","Post") : planned ? t("План","Plan") : t("Файл","File"),
    dateLabel: posted ? t("Дата публикации","Published at") : planned ? t("Расписание","Scheduled") : t("Готовность","Ready at"),
  };
}

function PreviewCard({video:v, zone, slug, selected, toggle}: {
  video: Video; zone: string; slug: string; selected: boolean; toggle: (trigger: HTMLButtonElement) => void;
}) {
  const t = useLocalCopy();
  const {version,format,container,project,review,reviewTone,publication,publicationTone,stamp,formatted,seconds,dateLabel,dateShort}
    = useVideoInfo(v,zone);
  const [broken, setBroken] = useState<string>();
  const poster = v.poster_url;
  const showPoster = poster && poster !== broken && poster.startsWith(socialPath(slug)+"/")
    && !poster.includes("..") && !/[\\%]/.test(poster);
  return <button type="button" className="dest-video" aria-expanded={selected}
    onClick={e => toggle(e.currentTarget)} title={v.label}>
    <span className="dest-still">
      {showPoster ? <img src={poster} loading="lazy" decoding="async" alt="" onError={() => setBroken(poster)}
        onLoad={({currentTarget:img})=>{img.dataset.portrait=String(img.naturalHeight>img.naturalWidth);}}/>
        : <Film aria-hidden size={22}/>}
      {v.available && <span className="dest-play"><Play size={12} fill="currentColor" aria-hidden/></span>}
      {seconds > 0 && <span className="dest-duration">{Math.floor(seconds/60)}:{String(seconds%60).padStart(2,"0")}</span>}
    </span>
    <strong>{v.label}</strong>
    <span className="dest-project" title={project?.title}>
      <Folder size={13} aria-hidden/><span className="visually-hidden">{t("Проект","Project")} </span>
      <bdi>{project?.title ?? t("Проект неизвестен","Unknown project")}</bdi>
    </span>
    <span className="dest-spec" title={format?.pixels}>
      <span><span className="visually-hidden">{t("Версия монтажа","Edit version")} </span>{version ?? "v—"}</span>
      <span><span className="visually-hidden">{t("Формат","Format")} </span>{format?.short ?? container ?? t("Формат —","Format —")}</span>
      {format && container && <span className="dest-container">{container}</span>}
    </span>
    {!v.available && <span className="dest-missing">{t("Файл недоступен","File unavailable")}</span>}
    <span className="dest-mark" data-tone={reviewTone}>
      <span>Review</span><span>{review}</span>
    </span>
    <span className="dest-mark" data-tone={publicationTone}>
      <span>{t("Пост","Post")}</span><span>{publication}</span>
    </span>
    {formatted && stamp && <time dateTime={stamp} title={dateLabel+" · "+zone}>
      {dateShort} · {formatted}
    </time>}
  </button>;
}

function Viewer({video:v, slug, close, zone, context}: {
  video: Video; slug: string; close: () => void; zone: string; context?: string;
}) {
  const t = useLocalCopy();
  const [error,setError] = useState(false);
  const panel = useRef<HTMLDivElement>(null);
  // Review only accepts master pins for whole compositions. An older clip may still
  // be playable here even when Review has since moved to a different edit.
  const whole = v.item_kind === "WHOLE_COMPOSITION";
  const current = v.review_state==="NEW" || v.review_state==="APPROVED" || v.review_state==="REJECTED";
  const reviewParams = new URLSearchParams({run:v.run_id,clip:v.item_id});
  if (whole) {
    reviewParams.set("exportEdit",v.edit_id);
    reviewParams.set("exportMaster",v.artifact_id);
  }
  const {version,format,container,project,review,reviewTone,publication,publicationTone,formatted,dateLabel} = useVideoInfo(v,zone);
  const reviewHref = v.run_id && current && (whole ? v.available : v.item_kind==="CLIP_EDIT")
    ? accountPath(slug,"review")+"?"+reviewParams : null;
  const links = (
    <div className="dest-links">
      {reviewHref && <Link to={reviewHref}>{whole ? "Review" : t("Текущий клип в Review","Current clip in Review")}</Link>}
      <Link to={accountPath(slug,"social")+(v.delivery?.job_id ? "#social-job-"+encodeURIComponent(v.delivery.job_id) : "")}>
        {t("Публикации","Publications")}</Link>
    </div>
  );
  const projectHref = project?.kind==="DAILY"
    ? accountPath(slug,"daily")+"?"+new URLSearchParams({entry:project.id})
    : project?.kind==="RUN" ? reviewHref : null;
  useEffect(() => {
    panel.current?.focus({preventScroll:true});
    panel.current?.scrollIntoView({block:"nearest"});
  },[]);
  return <div ref={panel} tabIndex={-1} role="region" aria-label={v.label} className="dest-viewer"
    onKeyDown={e=>{if(e.key==="Escape" && !document.fullscreenElement){e.preventDefault(); close();}}}>
    {context && <div className="dest-context">
      <strong><bdi>{context}</bdi> · {version ?? "v—"}</strong>
      {links}
    </div>}
    {v.available && !error ? <InlineVideo start label={v.label} onError={()=>setError(true)}
      url={"/api/accounts/"+encodeURIComponent(slug)+"/content-items/"+encodeURIComponent(v.item_id)+
        "/approval-renders/"+encodeURIComponent(v.artifact_id)}/>
      : <p role="status">{t("Файл недоступен","File unavailable")}</p>}
    <div className="dest-details">
      <strong>{v.label}</strong>
      <dl>
        <dt>{t("Проект","Project")}</dt>
        <dd>{project && projectHref ?
          <Link to={projectHref}><bdi>{project.title}</bdi><ChevronRight aria-hidden size={14}/></Link>
          : <bdi>{project?.title ?? t("Нет данных","Unknown")}</bdi>}</dd>
        <dt>{t("Версия монтажа","Edit version")}</dt><dd>{version ?? "—"}</dd>
        <dt>{t("Формат","Format")}</dt><dd>{[container,format?.pixels].filter(Boolean).join(" · ") || "—"}</dd>
        <dt>{t("Файл","File")}</dt>
        <dd>{v.available && !error ? t("Готово","Ready") : t("Недоступен","Unavailable")}</dd>
        <dt>Review</dt><dd data-tone={reviewTone}>{review}</dd>
        <dt>{t("Публикация","Publication")}</dt><dd data-tone={publicationTone}>{publication}</dd>
        {formatted && <><dt>{dateLabel}</dt><dd>{formatted} ({zone})</dd></>}
      </dl>
      {v.delivery?.mode==="MOCK" && <p>{t("Тестовая доставка без публикации","Simulated delivery only")}</p>}
      {!context && links}
    </div>
    <Button size="sm" iconOnly icon={<X size={16}/>} onClick={close}>{t("Закрыть","Close")}</Button>
  </div>;
}

export function DestinationResults({account,selection,select,profile,compact}:Props) {
  const { t: messages } = useI18n();
  const task = profile?.jobs[0] ?? profile?.errors[0];
  const t = useLocalCopy();
  const {slug} = account;
  const root = useRef<HTMLElement>(null);
  const [visible,show] = useState(false);
  useEffect(() => {
    const observer = new IntersectionObserver(([entry]) => show(!!entry?.isIntersecting), {rootMargin:"160px"});
    if (root.current) observer.observe(root.current);
    return () => observer.disconnect();
  }, []);
  const query = useQuery({queryKey:["destination-results", slug, account.id], enabled:visible,
    queryFn:({signal})=>api<Response>(socialPath(slug)+"/ready-videos","GET",undefined,{signal}),
    retry:false, staleTime:30000, refetchInterval:q=>q.state.error ? false : 30000});
  const info = query.isSuccess && query.data?.account_slug === slug && Array.isArray(query.data.destinations)
    && query.data.destinations.every(d=>Array.isArray(d?.videos)) ? query.data : undefined;
  const {issue, region, target} = useReadRecovery<HTMLDivElement>(query,
    t("Данные назначений недоступны","Destinations unavailable"),query.isSuccess && !info,
    t("Повторная загрузка списка не запустит видео.","Retrying the list will not play any videos."));
  const content = useCallback((node: HTMLDivElement | null) => {
    target.current = node;
    return region(node);
  }, [target,region]);
  // Only a click in this mounted account can open the player. A denied
  // refresh, a vanished version or a remount must never replay it.
  const owner = useId() + ":" + account.id;
  const chosen = selection?.owner === owner ? selection : null;
  useLayoutEffect(() => {
    if (chosen && !chosen.trigger.isConnected) select(null);
  }, [chosen,select,info,query.isPaused]);
  // In the compact layout the player replaces the strip. Restore focus once
  // the buttons have returned to the layout, only on an explicit close.
  const returnTo = useRef<HTMLButtonElement | null>(null);
  useLayoutEffect(() => {
    returnTo.current?.focus();
    returnTo.current = null;
  }, [chosen]);
  function close() {
    returnTo.current = chosen?.trigger ?? null;
    select(null);
  }
  return <section className="destinations" ref={root} aria-busy={query.isPending && !issue} aria-label={t("Готовые видео","Ready videos")+" · "+account.name}>
    <header><h3>{t("Готовые видео","Ready videos")} <span>· {account.name}</span></h3>
      <Link to={accountPath(slug,"social")}>{t("Публикации","Publications")} <ChevronRight size={14}/></Link>
    </header>
    {task && <div className="dest-task">
      <Link to={"/queue?"+new URLSearchParams({account:slug,job:task.job_id})}>
        {t("Задание профиля","Profile job")} · {task.stage} · {messages.enums.jobState[task.state as keyof typeof messages.enums.jobState] ?? task.state}
        <ChevronRight size={14}/>
      </Link>
    </div>}
    {issue || (!info ? <p>{t("Загрузка…","Loading…")}</p> :
    <div className="dest-content" ref={content} role="group" tabIndex={-1} aria-label={t("Назначения","Destinations")}>
    {info.destinations.length===0 && <p>{t("Нет назначенных видео","No videos assigned")}</p>}
    {info.destinations.map(d=>{
      const videos = latest(d.videos);
      const active = videos.find(v=>chosen?.key === keyFor(v,d));
      return <div className="dest-row" key={d.id}>
        <div className="dest-info">
          {["YOUTUBE","INSTAGRAM","TIKTOK"].includes(d.platform)
            ? <PlatformMark platform={d.platform as Platform} withLabel/> : d.platform}
          <strong>{d.label}</strong><bdi>{d.external_id}</bdi>
          <small>{d.auth_state === "MOCK_GRANTED" ? t("Тестовое подключение","Test connection") : d.auth_state === "REVOKED" ? t("Отключено","Disconnected") : d.auth_state}</small>
        </div>
        {videos.length ? <div className="dest-strip" hidden={compact && !!active}>{videos.map(v=>{
          const key = keyFor(v,d);
          return <PreviewCard key={key} video={v} slug={slug} zone={info.timezone} selected={active===v}
            toggle={trigger=>active===v ? close() : select({owner,key,trigger})}/>;
        })}</div> : <p>{t("Пока нет готовых видео","No ready videos yet")}</p>}
        {active && <Viewer key={keyFor(active,d)} video={active} slug={slug} close={close} zone={info.timezone}
          context={compact ? account.name : undefined}/>}
      </div>;
    })}
    </div>)}
  </section>;
}
