import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "../api/client";
import { useLocalCopy } from "../pages/socialTools";
import { socialPath } from "../pages/socialTypes";

export interface SkillPin { id:string; version:number; sha256:string }
interface Saved extends SkillPin {payload:{purpose:string; instruction:string; model_sha256:string}}
interface Props {
  slug:string;
  disabled:boolean;
  instruction:string;
  select:(pin:SkillPin, instruction:string)=>void;
}

export function sameSkill(a?:SkillPin, b?:SkillPin) {
  return a?.id===b?.id && a?.version===b?.version && a?.sha256===b?.sha256;
}

export function SceneSkill({slug,disabled,instruction,select}:Props) {
  const t=useLocalCopy(), cache=useQueryClient();
  const [open,setOpen]=useState(false);
  const [purpose,setPurpose]=useState<string>();
  const endpoint=socialPath(slug)+"/daily/scene-skill";
  const key=["scene-skill",slug];
  const query=useQuery({queryKey:key,enabled:open,retry:false,refetchOnWindowFocus:false,
    queryFn:({signal})=>api<Saved|null>(endpoint,"GET",undefined,{signal})});
  const saved=query.data;
  const label=purpose??saved?.payload.purpose??"";
  const save=useMutation({retry:false,mutationFn:()=>api<Saved>(endpoint,"PUT",{
    expected:saved?.version??0, purpose:label.trim(), instruction,
  }),onSuccess:value=>{cache.setQueryData(key,value);setPurpose(undefined);}});
  const busy=disabled || query.isFetching || save.isPending;
  const identical=saved?.payload.instruction===instruction && saved.payload.purpose===label.trim();
  const invalid=save.error instanceof ApiError && save.error.status===422;
  return <details onToggle={e=>setOpen(e.currentTarget.open)}>
    <summary>{t("Навык редактора сцены","Scene editor skill")}</summary>
    <p>{t("Одна инструкция для этого аккаунта. Сохраняется текст запроса выше. Запуск Qwen — отдельной кнопкой.",
      "One instruction for this account. Save the request above, then run Qwen separately.")}</p>
    <p>{t("Контекст ограничен сюжетом, вымышленным персонажем и выбранной сценой. Без инструментов. Результат — обстановка, действие и реплика.",
      "Only the story goal, fictional character and selected shot are in scope. No tools. Output includes setting, action and dialogue.")}</p>
    {saved && <div>
      <p>v{saved.version} · {saved.payload.purpose} · {saved.payload.instruction}</p>
      <button className="btn" type="button" disabled={busy||query.isError}
        onClick={()=>select({id:saved.id,version:saved.version,sha256:saved.sha256},saved.payload.instruction)}>
        {t("Подставить инструкцию","Use instruction")} v{saved.version}
      </button>
    </div>}
    <label>{t("Задача навыка","Skill purpose")}
      <input className="input" type="text" maxLength={64} value={label} disabled={busy||query.isError}
        placeholder={t("Сократить реплику","Shorten dialogue")} onChange={e=>{setPurpose(e.target.value);save.reset();}}/>
    </label>
    <p>{t("Только русский текст. До 240 знаков в инструкции. Не вводите секреты.",
      "Russian prose only. Instructions up to 240 characters. Do not enter secrets.")}</p>
    <button className="btn" type="button" disabled={busy||query.isError||query.data===undefined||
      !label.trim()||!instruction||instruction.length>240||identical}
      onClick={()=>save.mutate()}>{t("Сохранить навык","Save skill")} v{(saved?.version??0)+1}</button>
    {(save.isError||query.isError)&&<div role="alert">
      {invalid?t("Используйте кириллицу без ссылок и цифр.","Use Cyrillic text without links or digits."):
        t("Не удалось сверить навык. Обновите версию перед сохранением.","Check the latest skill before saving.")}
      {!invalid&&<button type="button" className="btn" disabled={busy} onClick={()=>{
        save.reset();setPurpose(undefined);void query.refetch();
      }}>{t("Обновить навык","Refresh skill")}</button>}
    </div>}
  </details>;
}
