import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { ChevronRight, Film, Play, X } from "lucide-react";
import { api } from "../api/client";
import type { ControlItem } from "../layout/control";
import type { Account, Platform } from "../api/types";
import { accountPath } from "../layout/AccountContext";
import { useI18n } from "../i18n";
import { socialPath } from "../pages/socialTypes";
import { useLocalCopy } from "../pages/socialTools";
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
  poster_url: string | null; delivery: Delivery | null;
};
type Destination = {
  id: string; platform: string; label: string; external_id: string; auth_state: string; videos: Video[];
};
type Response = { account_slug: string; timezone: string; destinations: Destination[] };
export type PreviewSelection = { slug: string; key: string; trigger: HTMLButtonElement };
type Props = {
  account: Account; profile?: ControlItem; selection: PreviewSelection | null; select: (next: PreviewSelection | null) => void;
};

function keyFor(destination: Destination, video: Video) {
  return JSON.stringify([destination.id, video.item_id, video.edit_id, video.artifact_id, video.sha256]);
}

function latest(videos: Video[]) {
  const seen = new Set<string>();
  return [...videos].sort((a,b) => Date.parse(b.ready_at) - Date.parse(a.ready_at)
    || b.artifact_id.localeCompare(a.artifact_id)).filter(v => {
      if (!v.artifact_id || !v.item_id || !v.edit_id || !v.sha256 || seen.has(v.artifact_id)) return false;
      seen.add(v.artifact_id);
      return true;
    }).slice(0,3);
}

function useVideoInfo(v: Video, zone: string) {
  const { lang } = useI18n();
  const t = useLocalCopy();
  const d = v.delivery;
  const planned = d?.state === "SCHEDULED" && d.scheduled_at;
  const posted = d?.mode === "LIVE" && d.state === "CONFIRMED" && d.confirmed_at;
  const failed = d && ["FAILED","DEAD_LETTER","REFUSED"].includes(d.state);
  const mock = d?.mode === "MOCK";
  const status = !v.available ? t("Файл недоступен","File unavailable")
    : failed ? t("Сбой публикации","Delivery failed")
    : posted ? t("Опубликовано","Published")
    : planned ? t("В расписании","Scheduled")
    : t("Готово","Ready");
  const stamp = (v.available && (posted || planned)) || v.ready_at;
  const date = new Date(stamp);
  let formatted = '';
  try {
    if (Number.isFinite(date.valueOf())) formatted = date.toLocaleString(lang === 'ru' ? 'ru-RU' : 'en-GB',
      {day:'numeric',month:'short',hour:'2-digit',minute:'2-digit',timeZone:zone});
  } catch { /* No local time without a valid destination timezone. */ }
  const seconds = v.duration_us && v.duration_us > 0 ? Math.max(1,Math.round(v.duration_us/1e6)) : 0;
  return {status, mock, failed, planned, stamp, formatted, seconds,
    dateLabel: v.available && posted ? t("Публикация","Publication") :
      v.available && planned ? t("Расписание","Schedule") : t("Готовность","Ready at")};
}

function PreviewCard({video:v, zone, slug, selected, toggle}: {
  video: Video; zone: string; slug: string; selected: boolean; toggle: (trigger: HTMLButtonElement) => void;
}) {
  const t = useLocalCopy();
  const {status, mock, failed, planned, stamp, formatted, seconds, dateLabel} = useVideoInfo(v,zone);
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
    <span className={failed || !v.available ? "dest-error" : planned ? "dest-planned" : "dest-state"}>
      {mock && (failed || v.delivery?.state === "SCHEDULED") ? t("Тест · ","Test · ") : ""}{status}
    </span>
    {formatted && <time dateTime={stamp} title={dateLabel+" · "+zone}>
      <span className="visually-hidden">{dateLabel} </span>{formatted}
    </time>}
  </button>;
}

function Viewer({video:v, slug, close, zone}: {video:Video; slug:string; close:()=>void; zone:string}) {
  const t = useLocalCopy();
  const [error,setError] = useState(false);
  const panel = useRef<HTMLDivElement>(null);
  const review = new URLSearchParams({run:v.run_id,clip:v.item_id,exportEdit:v.edit_id,exportMaster:v.artifact_id});
  const {status,formatted,dateLabel,mock} = useVideoInfo(v,zone);
  useEffect(() => {
    panel.current?.focus({preventScroll:true});
    panel.current?.scrollIntoView({block:"nearest"});
  },[]);
  return <div ref={panel} tabIndex={-1} role="region" aria-label={v.label} className="dest-viewer"
    onKeyDown={e=>{if(e.key==="Escape" && !document.fullscreenElement){e.preventDefault(); close();}}}>
    {v.available && !error ? <InlineVideo start label={v.label} onError={()=>setError(true)}
      url={"/api/accounts/"+encodeURIComponent(slug)+"/content-items/"+encodeURIComponent(v.item_id)+
        "/approval-renders/"+encodeURIComponent(v.artifact_id)}/>
      : <p role="status">{t("Файл недоступен","File unavailable")}</p>}
    <div><strong>{v.label}</strong>
      <p>{status} · {dateLabel} {formatted || "—"} ({zone})</p>
      {mock && <p>{t("Тестовая доставка без публикации","Simulated delivery only")}</p>}
      {v.run_id && <Link to={accountPath(slug,"review")+"?"+review}>Review</Link>}
      <Link to={accountPath(slug,"social")+(v.delivery?.job_id ? "#social-job-"+encodeURIComponent(v.delivery.job_id) : "")}>
        {t("Публикации","Publications")}</Link>
    </div>
    <Button size="sm" iconOnly icon={<X size={16}/>} onClick={close}>{t("Закрыть","Close")}</Button>
  </div>;
}

export function DestinationResults({account,selection,select,profile}:Props) {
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
  const info = query.data?.account_slug === slug && Array.isArray(query.data.destinations) ? query.data : undefined;
  const chosen = selection?.slug === slug ? selection : null;
  function close() {
    select(null);
    chosen?.trigger.focus();
  }
  return <section className="destinations" ref={root} aria-label={t("Готовые видео","Ready videos")+" · "+account.name}>
    <header><h3>{t("Готовые видео","Ready videos")} <span>· {account.name}</span></h3>
      <Link to={accountPath(slug,"social")}>{t("Публикации","Publications")} <ChevronRight size={14}/></Link>
    </header>
    {task && <div className="dest-task">
      <Link to={"/queue?"+new URLSearchParams({account:slug,job:task.job_id})}>
        {t("Задание профиля","Profile job")} · {task.stage} · {messages.enums.jobState[task.state as keyof typeof messages.enums.jobState] ?? task.state}
        <ChevronRight size={14}/>
      </Link>
    </div>}
    {query.isError || (!query.isPending && !info) ? <p>{t("Данные назначений недоступны","Destinations unavailable")}</p>
      : !info ? <p>{t("Загрузка…","Loading…")}</p> : null}
    {info?.destinations.length===0 && <p>{t("Нет назначенных видео","No videos assigned")}</p>}
    {info?.destinations.map(d=>{
      const videos = latest(d.videos);
      const active = videos.find(v=>chosen?.key === keyFor(d,v));
      return <div className="dest-row" key={d.id}>
        <div className="dest-info">
          {["YOUTUBE","INSTAGRAM","TIKTOK"].includes(d.platform)
            ? <PlatformMark platform={d.platform as Platform} withLabel/> : d.platform}
          <strong>{d.label}</strong><bdi>{d.external_id}</bdi>
          <small>{d.auth_state === "MOCK_GRANTED" ? t("Тестовое подключение","Test connection") : d.auth_state === "REVOKED" ? t("Отключено","Disconnected") : d.auth_state}</small>
        </div>
        {videos.length ? <div className="dest-strip">{videos.map(v=>{
          const key = keyFor(d,v);
          return <PreviewCard key={key} video={v} slug={slug} zone={info.timezone} selected={active===v}
            toggle={trigger=>active===v ? close() : select({slug,key,trigger})}/>;
        })}</div> : <p>{t("Пока нет готовых видео","No ready videos yet")}</p>}
        {active && <Viewer key={keyFor(d,active)} video={active} slug={slug} close={close} zone={info.timezone}/>}
      </div>;
    })}
  </section>;
}
