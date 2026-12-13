import { useId, type ReactNode } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api, ApiError, errorMessage } from "../api/client";
import { Button, Card, Field } from "../components/primitives";
import { useLocalCopy } from "./socialTools";

export type TemplateSelection = {plan_id:string; plan_version:number; plan_sha256:string};
export interface LocalEditQuote {
  preflight_sha256:string;
  provider:{id:string; resource:string; readiness:string};
  cost:{provider_charge_micros:number; external_calls:boolean};
  blocker:string|null;
}

interface TemplateCheck<Entry> extends LocalEditQuote {
  plan:{
    id:string; sha256:string; name:string; version:number; ratio:string; duration_s:number; shot_count:number;
    template:{id:string; version:number; name?:{ru:string; en:string}};
  };
  day:string;
  entry:Entry|null;
}

export function templateSelection(params:URLSearchParams):TemplateSelection|null {
  const plan_id=params.get("template")??"", plan_sha256=params.get("plan_sha256")??"";
  const version=params.get("version")??"";
  const plan_version=Number(version);
  if (!/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/.test(plan_id) ||
      !/^[1-9][0-9]*$/.test(version) || !Number.isSafeInteger(plan_version) || !/^[a-f0-9]{64}$/.test(plan_sha256)) return null;
  return {plan_id,plan_version,plan_sha256};
}

export function readyLocalEdit(quote?:LocalEditQuote):boolean {
  return !!quote && !quote.blocker && quote.provider.id==="ffmpeg-local" && quote.provider.resource==="CPU" &&
    quote.provider.readiness==="FILES_FOUND" && quote.cost.provider_charge_micros===0 && !quote.cost.external_calls;
}

export function LocalEditPreflight({quote}:{quote?:LocalEditQuote}) {
  const t=useLocalCopy();
  const providerKnown=quote?.provider.id==="ffmpeg-local" && quote.provider.resource==="CPU";
  const costKnown=providerKnown && quote.cost.provider_charge_micros===0 && !quote.cost.external_calls;
  return <div className="daily-launch-facts"><dl aria-label={t("Исполнитель и стоимость","Provider and cost")}>
    <div><dt>{t("Исполнитель","Provider")}</dt><dd>{providerKnown
      ? t("Локальный FFmpeg · CPU","Local FFmpeg · CPU") : t("Не подтверждён","Unverified")}</dd></div>
    <div><dt>{t("Готовность","Readiness")}</dt><dd>{providerKnown && quote.provider.readiness==="FILES_FOUND"
      ? t("Файлы FFmpeg и шрифт найдены","FFmpeg files and font found")
      : t("Монтаж пока недоступен. Проверьте раздел провайдеров.","Local edit unavailable. Check Providers.")}</dd></div>
    <div><dt>{t("Списания у провайдеров","Provider charges")}</dt><dd>{costKnown
      ? t("0 · без внешних вызовов","0 · no external calls") : t("Стоимость не подтверждена","Cost unverified")}</dd></div>
  </dl>{quote?.blocker==="SOCIAL_FACTORY_STOPPED" && <p role="status">{t("Очередь остановлена","Queue stopped")}</p>}</div>;
}

export function DailyTemplateLaunch<Entry extends {id:string}>({root,selection,timezone,day,setDay,onPrepared,renderEntry}:{
  root:string; selection:TemplateSelection; timezone:string; day:string; setDay:(day:string)=>void;
  onPrepared:()=>Promise<unknown>; renderEntry:(entry:Entry)=>ReactNode;
}) {
  const t=useLocalCopy(), dateId=useId();
  const criteria={...selection,day};
  const query=useQuery({
    queryKey:["daily-template-preflight",root,selection.plan_id,selection.plan_version,selection.plan_sha256,day],
    enabled:/^\d{4}-\d{2}-\d{2}$/.test(day),
    retry:false,
    queryFn:({signal})=>api<TemplateCheck<Entry>>(root+"/template-preflight?"+new URLSearchParams({
      ...criteria,plan_version:String(selection.plan_version),
    }),"GET",undefined,{signal}),
  });
  const prepare=useMutation({retry:false,mutationFn:(digest:string)=>api<Entry>(root+"/template-prepare","POST",
    {...criteria,preflight_sha256:digest}),
    onSuccess:()=>onPrepared(),
  });
  const checked=query.data;
  const entry=checked?.entry??prepare.data;
  const error=query.error??prepare.error;
  const occupied=error instanceof ApiError && error.code==="DAILY_DAY_ALREADY_PINNED";
  return <><Card title={t("Запуск из шаблона","Start from a template")}>
    <div className="stack-sm">
      <Field htmlFor={dateId} label={t("Дата задания шаблона","Template assignment date")+" · "+timezone}>
        <input id={dateId} className="input" type="date" value={day} disabled={prepare.isPending} onChange={event=>{
          setDay(event.target.value); prepare.reset();
        }}/>
      </Field>
      {query.isFetching && <p role="status">{t("Проверяем раскадровку и локальный монтаж…","Checking the storyboard and local edit…")}</p>}
      {checked && <>
        <dl aria-label={t("Проверенная версия плана","Checked storyboard version")}>
          <div><dt>{t("Раскадровка","Storyboard")}</dt><dd>{checked.plan.name} · v{checked.plan.version}</dd></div>
          <div><dt>{t("Шаблон","Template")}</dt><dd>{checked.plan.template.name
            ? t(checked.plan.template.name.ru,checked.plan.template.name.en) : checked.plan.template.id} · v{checked.plan.template.version}</dd></div>
          <div><dt>{t("Формат, длительность и сцены","Format, duration and shots")}</dt>
            <dd>{checked.plan.ratio} · {checked.plan.duration_s} {t("с","s")} · {checked.plan.shot_count}</dd></div>
        </dl>
        <LocalEditPreflight quote={checked}/>
        <p>{t("В Daily выберите материалы для сцен. Монтаж начнётся после вашего подтверждения.",
          "Choose the media for each shot in Daily. The edit starts after you confirm.")}</p>
        {checked.blocker==="DAILY_USE_SAVED_PROFILE" && <p role="status">{t("У аккаунта уже есть профиль Daily. Для подготовки задания откройте рабочее пространство Daily.",
          "This account already has a Daily profile. Open the Daily workspace to prepare an assignment.")}</p>}
        {entry
          ? <a href={"#daily-entry-"+entry.id}>{t("Открыть задание шаблона","Open template assignment")}</a>
          : <Button variant="primary" disabled={!readyLocalEdit(checked)||query.isFetching||prepare.isPending||!day}
              onClick={()=>prepare.mutate(checked.preflight_sha256)}>
              {t("Подготовить задание из шаблона","Prepare template assignment")}
            </Button>}
      </>}
      {error && <p role="alert">{occupied
        ? t("На эту дату уже закреплено другое задание. Выберите другую дату.","This date already has a different pinned assignment. Choose another date.")
        : errorMessage(error)}</p>}
      {(query.isError||prepare.isError||checked?.blocker) && <Button variant="ghost" disabled={!day||query.isFetching}
        onClick={()=>{prepare.reset();void query.refetch();}}>{t("Проверить ещё раз","Check again")}</Button>}
    </div>
  </Card>{entry && <ul className="social-list">{renderEntry(entry)}</ul>}</>;
}
