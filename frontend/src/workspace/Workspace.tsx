import { Agent } from "./Agent";
import { useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useLibrary } from "./library";
import { ArrowUpRight, ArrowRight, Search, Sparkles, Layers3, Folder, Cpu, FileVideo, Radio, History, CalendarDays, Cable } from "lucide-react";
import { useProviders } from "../api/hooks";
import { LocalCheck } from "../components/TaskSetup";
import { ErrorState } from "../components/states";
import { SkeletonRows } from "../components/primitives";
import { useCurrentAccount, accountPath } from "../layout/AccountContext";
import { useLocalCopy } from "../pages/socialTools";
import { DailyEpisodes } from "../pages/DailyEpisodes";
import { socialPath } from "../pages/socialTypes";
import "./workspace.css";

export default function Workspace() {
  const {account} = useCurrentAccount();
  return account ? <Desk slug={account.slug} name={account.name} key={account.id} /> : null;
}

function Desk({slug,name}:{slug:string;name:string}) {
  const t = useLocalCopy();
  const [params] = useSearchParams();
  const tabs = [
    ["agent","Factory Agent",Sparkles],
    ["skills",t("Сценарии","Skills"),Layers3],
    ["models",t("Модели","Models"),Cpu],
    ["projects",t("Проекты","Projects"),Folder],
  ] as const;
  const page = tabs.find(a=>a[0]===params.get("tab")) ?? tabs[0];
  // Keep the draft in this account only. Avoid loading the library on catalog-only visits.
  const inAgent = page[0] === "agent";
  const [opened, setOpened] = useState(inAgent);
  if (inAgent && !opened) setOpened(true);
  return <div className="workdesk">
    <div className="desk-head"><h1>{t("Студия","Workspace")}</h1><span>{name}</span><Link className="desk-access" to="/access">{t("Личный кабинет","My plan")}<ArrowUpRight aria-hidden/></Link></div>
    <nav className="desk-tabs" aria-label={t("Инструменты студии","Workspace tools")}>
      {tabs.map(([key,label,Icon])=><Link aria-current={page[0]===key?"page":undefined} key={key} to={"?tab="+key}><Icon aria-hidden/>{label}</Link>)}
    </nav>
    {opened && <div hidden={!inAgent}>
      <Agent slug={slug} preset={inAgent ? params.get("preset") : null}/>
    </div>}
    {page[0]==="skills" && <Skills slug={slug}/>}
    {page[0]==="models" && <Models/>}
    {page[0]==="projects" && <Projects slug={slug}/>}
  </div>;
}

function Skills({slug}:{slug:string}) {
  const t=useLocalCopy();
  const categories=[t("Все","All"),t("Видео","Video"),t("Звук","Audio"),t("Монтаж","Editing")];
  const [group,select]=useState(0);
  const [search,filter]=useState("");
  const searchField = useRef<HTMLInputElement>(null);
  const cards=[
    ["short",1,t("Вертикальный ролик","Vertical short"),t("Три сцены по 5 секунд. Начните с идеи и персонажа.","Three five-second scenes. Start with a brief and character."),"creative-library","9:16"],
    ["cut",3,t("Нарезка из видео","Cut a long video"),t("Загрузите исходник с правами и выберите фрагменты в Review.","Import a licensed file and choose clips in Review."),"overview","S1"],
    ["voice",2,t("Озвучка сцен","Scene narration"),t("Для задания Daily добавьте WAV или подключите голос Piper.","Add WAV to a Daily assignment or configure Piper."),"daily","WAV"],
    ["avatar",1,t("Говорящий персонаж","Talking avatar"),t("Нужны разрешённый риг, речь и локальная модель Mark.","Requires an authorized rig, speech and the local Mark model."),"avatar","3D"],
    ["captions",3,t("Субтитры","Captions"),t("Выберите расшифрованный клип и создайте версию с титрами.","Choose a transcribed clip to make a captioned version."),"review","Aa"],
    ["mix",2,t("Монтаж звука","Audio editing"),t("Откройте готовый выпуск и выгрузите раздельные дорожки для монтажа.","Open a finished Daily episode to export separate tracks."),"daily","OTIOZ"],
  ] as const;
  const shown=cards.filter(row=>(!group||row[1]===group)&&row.slice(2).join(" ").toLowerCase().includes(search.trim().toLowerCase()));
  return <>
    <div className="desk-tools"><label><Search aria-hidden/><input ref={searchField} type="search" aria-label={t("Поиск сценариев","Search skills")} placeholder={t("Найти сценарий","Find a skill")} value={search} onChange={e=>filter(e.target.value)}/></label>
      {categories.map((c,i)=><button type="button" key={c} aria-pressed={group===i} onClick={()=>select(i)}>{c}</button>)}
    </div>
    {!shown.length && <div className="row wrap">
      <p role="status">{t("Нет совпадений. Измените запрос или категорию.","No matches. Change your search or category.")}</p>
      <button type="button" className="btn" onClick={()=>{
        filter("");
        select(0);
        searchField.current?.focus();
      }}>{t("Сбросить фильтры","Reset filters")}</button>
    </div>}
    <div className="desk-grid">{shown.map(([id,,title,detail,route,badge])=><article key={id}>
      <div className={"desk-art art-"+id} aria-hidden="true"><div>{Array.from({length:24},(_,i)=><i key={i} style={{height:(14+Math.round(Math.abs(Math.cos(i*0.49)*Math.sin(0.13*i))*85))+"%"}}/>)}</div><b>{badge}</b></div>
      <h2>{title}</h2><p>{detail}</p>
      <Link aria-label={t("Открыть","Open")+" · "+title} to={id==="short"?"?tab=agent&preset=short":accountPath(slug,route)}>{t("Открыть","Open")}<ArrowUpRight aria-hidden/></Link>
    </article>)}</div>
  </>;
}

function Models() {
  const t=useLocalCopy();
  const providers=useProviders();
  const tasks=[
    ["video","Wan GGUF · ComfyUI",t("Видео · GPU","Video · GPU")],
    ["voice","Piper",t("Голос · CPU","Voice · CPU")],
    ["script","Qwen3 8B · llama.cpp",t("Сценарий · GPU","Script · GPU")],
    ["edit","FFmpeg",t("Монтаж · CPU","Editing · CPU")],
  ] as const;
  return <>
    <p>{t("Поддерживаемые локальные профили. Проверьте файлы на этом компьютере перед запуском.","Supported local profiles. Check the files on this computer before starting.")}</p>
    <div className="desk-grid">{tasks.map(([task,model,label])=><article key={task}>
      <small>{label}</small><h2>{model}</h2><LocalCheck task={task} copy={t}/>
    </article>)}</div>
    <section><h2>{t("Изображения","Images")}</h2><p>{t("Доступна подготовка промптов. Исполнитель для генерации изображений в этой студии не подключён.","Prompt design is available. No image generator is connected to this workspace.")}</p></section>
    <section><h2>{t("Внешние провайдеры · свой ключ","External providers · BYOK")}</h2>
      {providers.isPending?<SkeletonRows rows={2}/>:providers.isError?<ErrorState error={providers.error} onRetry={()=>void providers.refetch()}/>:
        <><p>{t("Только конфигурация. Стоимость не рассчитана, запуск здесь недоступен.","Configuration only. Price unknown, execution unavailable here.")}</p>
        {providers.data.roles.roles.map(r=><p key={r.role}>{r.role} · {r.provider} / {r.model}</p>)}</>}
      <Link to="/providers">{t("Подключения ИИ","AI connections")} <ArrowRight aria-hidden/></Link>
    </section>
  </>;
}

function Projects({slug}:{slug:string}) {
  const t=useLocalCopy(), library=useLibrary(slug);
  const plans=library.data?.documents.filter(d=>d.kind==="plan");
  const links=[
    [accountPath(slug,"content"),t("Файлы и версии","Files and versions"), FileVideo],
    [accountPath(slug,"review"),"Review",History],
    [accountPath(slug,"daily"),t("Расписание Daily","Daily schedule"),CalendarDays],
    [accountPath(slug,"social"),t("Публикации","Publishing"),Radio],
    ["/connections",t("Подключения","Connections"),Cable],
  ] as const;
  return <>
    <nav className="desk-links">{links.map(([href,title,Icon])=><Link key={href} to={href}><Icon aria-hidden/>{title}</Link>)}</nav>
    <section><h2>{t("Память проекта","Project memory")}</h2>
      <p>{t("Проект — сохранённая раскадровка с версиями и персонажами внутри аккаунта. История чата не сохраняется.","A project is a versioned storyboard with characters in this account. Chat history is not stored.")}</p>
      <Link to={accountPath(slug,"creative-library")}>{t("Создать в библиотеке","Create in Library")} <ArrowRight aria-hidden/></Link>
      {library.isPending?<SkeletonRows rows={2}/>:library.isError?<ErrorState error={library.error} onRetry={()=>void library.refetch()}/>:
       plans?.length?plans.map(p=><Link className="desk-row" key={p.id} to={accountPath(slug,"creative-library")+"?plan="+encodeURIComponent(p.id)+"&version="+p.version}>
       {p.name} · v{p.version}<ArrowUpRight aria-hidden/></Link>):<p>{t("Здесь появятся сохранённые проекты.","Your saved projects will appear here.")}</p>}
    </section>
    <DailyEpisodes root={socialPath(slug)+"/daily"} slug={slug} automatic launchBlocked/>
  </>;
}
