import { useId, useLayoutEffect, useRef, type ReactNode } from "react";
import { useIsMutating, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "../api/client";
import { Button, Card, Field } from "../components/primitives";
import { useLocalCopy } from "./socialTools";

export type TemplateSelection = {plan_id:string; plan_version:number; plan_sha256:string};
export const templateCheckKey=(root:string, plan:TemplateSelection, day:string)=>
  ["daily-template-preflight",root,plan.plan_id,plan.plan_version,plan.plan_sha256,day];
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

export function DailyTemplateLaunch<Entry extends TemplateSelection & {id:string;day:string}>({root,selection,timezone,day,setDay,onPrepared,renderEntry}:{
  root:string; selection:TemplateSelection; timezone:string; day:string; setDay:(day:string)=>void;
  onPrepared:()=>Promise<unknown>; renderEntry:(entry:Entry)=>ReactNode;
}) {
  const t=useLocalCopy(), dateId=useId();
  const cache=useQueryClient();
  const criteria={...selection,day};
  const queryKey=templateCheckKey(root,selection,day);
  const matches=(value:Entry)=>!!value?.id && value.day===day && value.plan_id===selection.plan_id &&
    value.plan_version===selection.plan_version && value.plan_sha256===selection.plan_sha256;
  // A return via Back creates a new observer. The original POST can still be in flight.
  const mutation={mutationKey:queryKey,exact:true};
  const pending=useIsMutating(mutation)>0;
  const query=useQuery({
    queryKey, gcTime:0,
    enabled:!pending && /^\d{4}-\d{2}-\d{2}$/.test(day),
    retry:false,
    queryFn:async({signal})=>{
      const result=await api<TemplateCheck<Entry>>(root+"/template-preflight?"+new URLSearchParams({
        ...criteria,plan_version:String(selection.plan_version),
      }),"GET",undefined,{signal});
      if (result.day!==day || result.plan.id!==selection.plan_id || result.plan.version!==selection.plan_version ||
          result.plan.sha256!==selection.plan_sha256 || (result.entry!==null && !matches(result.entry))) {
        throw new Error("Unverified template assignment");
      }
      return result;
    },
  });
  const prepare=useMutation({
    mutationKey:queryKey, retry:false,
    mutationFn:async(digest:string)=>{
      const result=await api<Entry>(root+"/template-prepare","POST",{...criteria,preflight_sha256:digest});
      if (!matches(result)) throw new Error("Unverified template assignment");
      return result;
    },
    onSuccess:entry=>{
      // Keep the assignment with its own validated day and plan, never as a cross-date fallback.
      const previous=cache.getQueryState<TemplateCheck<Entry>>(queryKey);
      if (previous?.status==="success") cache.setQueryData(queryKey,{...previous.data,entry});
      return onPrepared();
    },
  });
  const checked=query.isSuccess && !prepare.isError && (!pending || prepare.isPending) &&
    (!query.isFetching || query.data.entry) ? query.data : undefined;
  const entry=checked?.entry;
  const error=query.error??prepare.error;
  const occupied=error instanceof ApiError && error.code==="DAILY_DAY_ALREADY_PINNED";
  const action=useRef<HTMLButtonElement>(null), retry=useRef<HTMLButtonElement>(null), open=useRef<HTMLAnchorElement>(null);
  const origin=useRef<HTMLButtonElement|null>(null);
  useLayoutEffect(()=>{
    if (!origin.current || query.isFetching || pending || prepare.isPending) return;
    const previous=origin.current;
    origin.current=null;
    if (document.activeElement===previous || document.activeElement===document.body) {
      (open.current ?? retry.current ?? action.current)?.focus();
    }
  });
  return <><Card title={t("Запуск из шаблона","Start from a template")}>
    <div className="stack-sm" onKeyDown={event=>{if(event.key==="Enter" && event.repeat)event.preventDefault();}}>
      <Field htmlFor={dateId} label={t("Дата задания шаблона","Template assignment date")+" · "+timezone}>
        <input id={dateId} className="input" type="date" value={day} disabled={pending || prepare.isPending} onChange={event=>{
          setDay(event.target.value); prepare.reset();
        }}/>
      </Field>
      {pending && <p role="status">{t("Подготовка задания…","Preparing assignment…")}</p>}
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
          ? <a ref={open} href={"#daily-entry-"+entry.id}>{t("Открыть задание шаблона","Open template assignment")}</a>
          : <Button ref={action} variant="primary" disabled={!readyLocalEdit(checked)||query.isFetching||prepare.isPending||!day}
              onClick={event=>{
                if(origin.current || cache.isMutating(mutation) || cache.isFetching({queryKey,exact:true})) return;
                origin.current=event.currentTarget;
                prepare.mutate(checked.preflight_sha256);
              }}>
              {t("Подготовить задание из шаблона","Prepare template assignment")}
            </Button>}
      </>}
      {error && <p role="alert">{occupied
        ? t("На эту дату уже закреплено другое задание. Выберите другую дату.","This date already has a different pinned assignment. Choose another date.")
        : query.isError
          ? t("Не удалось проверить задание на эту дату. Повторите проверку.","Could not check the assignment for this date. Check again.")
          : t("Подготовка не подтверждена. Проверьте, сохранилось ли задание.","Preparation was not confirmed. Check whether the assignment was saved.")}</p>}
      {(query.isError||prepare.isError||checked?.blocker) && <Button ref={retry} variant="ghost" disabled={!day||query.isFetching||pending}
        onClick={event=>{
          if(origin.current) return;
          origin.current=event.currentTarget;
          prepare.reset();
          void query.refetch();
        }}>{t("Проверить ещё раз","Check again")}</Button>}
    </div>
  </Card>{entry && <ul className="social-list">{renderEntry(entry)}</ul>}</>;
}
