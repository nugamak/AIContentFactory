import { DiscardChanges } from "./DiscardChanges";
import { useQueryClient } from "@tanstack/react-query";
import { useId, useImperativeHandle, useLayoutEffect, useRef, useState, type Ref as ReactRef } from "react";
import { api, ApiError } from "../api/client";
import type { Library, Message, Person, Ref, Revision, Summary } from "./types";
import { useI18n } from "../i18n";
import { needsConsent, referenceRoles } from "./referenceBindings";

const blank = ():Person=>({name:"",person:"fictional",consent:null,traits:{},references:[]});
// Compare the entire attempted document. A later revision or a matching name
// alone is not evidence that these exact character details are stored.
function sameDocument(left:unknown,right:unknown):boolean {
  if(left===right)return true;
  if(!left || !right || typeof left!=="object" || typeof right!=="object")return false;
  if(Array.isArray(left)!==Array.isArray(right))return false;
  const entries=Object.entries(left);
  return entries.length===Object.keys(right).length && entries.every(([key,value])=>
    Object.prototype.hasOwnProperty.call(right,key) && sameDocument(value,(right as Record<string,unknown>)[key]));
}

function matchesCharacter(row:Revision<Person>,id:string,version:number,person:Person) {
  if(row?.id!==id || row.version!==version || !/^[a-f0-9]{64}$/.test(row.sha256))return false;
  // Character and Reference trim text server-side. JSON omits unset optional fields.
  const expected:Person={
    ...person,name:person.name.trim(),
    traits:Object.fromEntries(Object.entries(person.traits).map(([k,v])=>[k,v.trim()])),
    references:person.references.map(ref=>({...ref,evidence:ref.evidence.trim(),exclusions:ref.exclusions.trim()})),
  };
  return sameDocument(JSON.parse(JSON.stringify(expected)),row.payload);
}

export type NewCharacter = {id:string; person:Person; unconfirmed:boolean};
type PeopleProps = {
  root:string; lib:Library; t:Message; onSaved:(p:Summary)=>void;
  refresh:(p:Summary)=>Promise<void>; refsOnly:boolean;
  draft:ReactRef<()=>NewCharacter|null>; initial:NewCharacter|null; textOwner:string|null;
};
export function People({root,lib,t,onSaved,refresh,refsOnly,draft,initial,textOwner}:PeopleProps) {
  const {lang}=useI18n();
  const cache=useQueryClient();
  // People mounts only after this account's library has been read successfully.
  // A new visit can recover a name, never a document ID, version or permission.
  const [name]=useState(()=>!initial && textOwner
    ? cache.getQueryData<string>(["creative-new-name",textOwner,root]) : undefined);
  const [person,setPerson]=useState<Person>(()=>initial?.person ?? {...blank(),name:name??""});
  const [id,setId]=useState<string>(()=>initial?.id ?? crypto.randomUUID());
  const [version,setVersion]=useState(0);
  const [editing,setEditing]=useState(true);
  const [busy,setBusy]=useState(false);
  const unverified=t("Подтверждение не получено. Проверьте версию перед повторным сохранением.",
    "No confirmation received. Check the version before saving again.");
  const [message,setMessage]=useState(initial?.unconfirmed ? unverified : name
    ? t("Восстановлено только имя нового персонажа. Проверьте остальные поля.",
      "Only the new character’s name was restored. Check the remaining fields.") : "");
  const [retry,setRetry]=useState<Summary|null>(null);
  const [unconfirmed,setUnconfirmed]=useState(initial?.unconfirmed ?? false);
  const pendingRead=useRef<AbortController|null>(null);
  useLayoutEffect(()=>()=>pendingRead.current?.abort(),[]);
  const checkButton=useRef<HTMLButtonElement>(null);
  const retryButton=useRef<HTMLButtonElement>(null);
  const picker=useRef<HTMLSelectElement>(null);
  const restoreFocus=useRef(false);
  useLayoutEffect(()=>{
    if(busy || !restoreFocus.current)return;
    restoreFocus.current=false;
    if(document.activeElement===document.body)(checkButton.current??retryButton.current??picker.current)?.focus();
  },[busy]);
  const [depictsReal,setDepictsReal]=useState(false);
  const [expiry,setExpiry]=useState("");
  const [receipt,setReceipt]=useState("");
  const [role,setRole]=useState("front");
  const [rights,setRights]=useState("OWN");
  const [exclusions,setExclusions]=useState("");
  const [consentText,setConsentText]=useState("");
  const [file,setFile]=useState<File|null>(null);
  const fileHint=useId();
  const references=useRef<HTMLElement>(null);
  const [duration,setDuration]=useState("");
  const [fileInput,setFileInput]=useState(0);
  const allowEdit=editing && !busy && !unconfirmed;
  // Pinning a storyboard leaves this character form mounted. Keep updating
  // its original draft until the account-keyed Studio unmounts. A direct
  // visit to a pinned plan has no name owner and cannot restore a draft.
  const draftOwner=useRef(textOwner);
  useLayoutEffect(()=>{
    if(textOwner)draftOwner.current=textOwner;
    if(!draftOwner.current)return;
    const queryKey=["creative-new-name",draftOwner.current,root];
    if(allowEdit && !version && person.person==="fictional" && !person.references.length && !person.consent && person.name)
      cache.setQueryData(queryKey,person.name);
    else cache.removeQueries({queryKey,exact:true});
  },[cache,textOwner,root,allowEdit,version,person]);
  // Only an unsaved new character belongs to the local draft. Never carry a
  // loaded revision, an in-flight edit or a file picker across access denial.
  useImperativeHandle(draft,()=>()=>editing && !busy && version===0 ? {id,person,unconfirmed} : null,
    [editing, busy, version, id, person, unconfirmed]);
  const [basis,setBasis]=useState(blank);
  const [destination,setDestination]=useState<string|null>(null);
  const trigger=useRef<HTMLElement|null>(null);
  function choose(key:string,source:HTMLElement) {
    if(busy || destination!==null)return;
    const dirty=editing && (unconfirmed || JSON.stringify(person)!==JSON.stringify(basis)
      || file || receipt || exclusions || expiry || consentText || duration || depictsReal
      || role!=="front" || rights!=="OWN");
    if(!dirty){if(key)open(key);else fresh();return;}
    trigger.current=source;
    setDestination(key);
  }
  function finishChoice(discard:boolean){
    setDestination(null);
    if(!discard){trigger.current?.focus();return;}
    if(destination){restoreFocus.current=true;open(destination);}
    else {fresh();picker.current?.focus();}
  }
  function fresh(){setUnconfirmed(false);setBasis(blank());setRetry(null);setDepictsReal(false);setExpiry("");setRole("front");setExclusions("");setDuration("");setRights("OWN");setPerson(blank());setVersion(0);setId(crypto.randomUUID());setEditing(true);setReceipt("");setConsentText("");setFile(null);setFileInput(n=>n+1);setMessage("");}
  async function act(work:()=>Promise<void>){if(busy)return;setBusy(true);setMessage("");setRetry(null);try{await work()}catch(error){
    const code=error instanceof ApiError?error.code:null;
    const reason=code==="LOCAL_CONSENT_REQUIRED"?t("Добавьте действующее согласие для этого человека.","Add active consent for this person."):
      code==="LOCAL_CONSENT_EXPIRED"?t("Срок согласия истёк.","Consent has expired."):code==="STALE_VERSION"?t("В другой сессии сохранена новая версия.","Another session saved a new version."):String(error);
    setMessage(t("Черновик сохранён на экране. ","Draft retained. ")+reason)}finally{setBusy(false)}}
  function open(key:string){void act(async()=>{const row=await api<Revision<Person>>(root+"/documents/character/"+key);
    setUnconfirmed(false);setBasis(row.payload);setPerson(row.payload);setRole("front");setRights("OWN");setId(key);setVersion(row.version);setEditing(false);setFile(null);setFileInput(n=>n+1);setReceipt("");setConsentText("");setExpiry("");setDepictsReal(false);setExclusions("");setDuration("")})}
  async function updateList(saved:Summary) {
    const confirmation=t(`Персонаж v${saved.version} сохранён.`,`Character v${saved.version} saved.`);
    setMessage(confirmation);
    try { await refresh(saved); }
    catch {
      setRetry(saved);
      setMessage(confirmation+" "+t("Не удалось обновить список персонажей.","The character list could not be refreshed."));
    }
  }
  async function accept(row:Revision<Person>,checked:boolean) {
    const summary:Summary={id,version:row.version,name:row.payload.name,kind:"character"};
    setUnconfirmed(false);
    setVersion(row.version);setBasis(row.payload);setPerson(row.payload);setEditing(false);
    // A readback may happen after a storyboard change. Never auto-bind it.
    if(!checked)onSaved(summary);
    await updateList(summary);
  }
  function save(button:HTMLButtonElement){
    if(file || !allowEdit || !person.name.trim())return;
    restoreFocus.current=document.activeElement===button;
    void act(async()=>{
      let row:Revision<Person>|undefined;
      try {
        row=await api<Revision<Person>>(root+"/characters/"+id+"?expected="+version,"PUT",person);
      } catch(error) {
        if(error instanceof ApiError && error.status>=400 && error.status<500 && error.status!==408)throw error;
      }
      if(row && matchesCharacter(row,id,version+1,person))return accept(row,false);
      setUnconfirmed(true);
      setMessage(unverified);
    });
  }
  function checkVersion(){
    if(!unconfirmed || busy)return;
    restoreFocus.current=true;
    void act(async()=>{
      const controller=new AbortController();
      pendingRead.current=controller;
      let row:Revision<Person>;
      try {
        row=await api<Revision<Person>>(root+"/documents/character/"+id+"?version="+(version+1),
          "GET",undefined,{signal:controller.signal});
      } catch(error) {
        if(controller.signal.aborted)return;
        if(error instanceof ApiError && error.status===404 && error.code==="DOCUMENT_NOT_FOUND"){
          setUnconfirmed(false);
          setMessage(t("Версия не найдена. Черновик на экране. Можно повторить сохранение.",
            "Version not found. Your draft is still here. You can try saving again."));
        }else setMessage(t("Не удалось проверить версию. Повторите проверку.",
          "Could not check the version. Try checking again."));
        return;
      } finally { pendingRead.current=null; }
      if(controller.signal.aborted)return;
      if(matchesCharacter(row,id,version+1,person))return accept(row,true);
      if(row?.id===id && row.version===version+1 && row.payload?.name){
        setUnconfirmed(false);
        setMessage(t("Эта версия отличается от черновика. Сверьте данные перед сменой персонажа.",
          "This version differs from your draft. Check your changes before switching characters."));
      }else setMessage(t("Не удалось проверить версию. Повторите проверку.",
          "Could not check the version. Try checking again."));
    });
  }
  function consent(revoke:boolean){void act(async()=>{
    const key=person.consent??crypto.randomUUID();
    const old=person.consent ? await api<Revision<unknown>>(root+"/documents/consent/"+key):null;
    await api(root+"/consents/"+key+"?expected="+(old?.version??0),"PUT",{subject:id,evidence:consentText,expires_at:expiry?new Date(expiry).toISOString():null,status:revoke?"REVOKED":"ACTIVE"});
    setPerson(p=>({...p,consent:key}));setMessage(revoke?t("Согласие отозвано","Consent revoked"):t("Согласие записано только для локальной подготовки","Consent recorded for local planning only"));
  })}
  function clearSelection(){
    setFile(null);setFileInput(n=>n+1);setDuration("");setMessage("");
    references.current?.focus();
  }
  function attach(){if(!file || !receipt.trim())return;void act(async()=>{
    const media=file.type.split("/")[0];
    if(!["image","video","audio"].includes(media??"")||file.size>4*1024*1024){
      setMessage(t("PNG, JPEG, MP4 или WAV до 4 МиБ","PNG, JPEG, MP4 or WAV up to 4 MiB"));return;
    }
    const result=await api<{digest:string}>(root+"/references?media="+media+"&rights="+rights,"POST",undefined,{raw:file}).catch(()=>null);
    if(typeof result?.digest!=="string" || !/^[a-f0-9]{64}$/.test(result.digest)){
      setMessage(t("Не удалось привязать файл. Проверьте файл и повторите попытку.","Could not bind the file. Check the file and try again."));return;
    }
    const ref:Ref={role,media:media!,digest:result.digest,rights,evidence:receipt,exclusions,depicts_real_person:depictsReal,duration_s:media==="video"&&duration?Number(duration):null};
    setPerson(p=>({...p,references:[...p.references,ref]}));setFile(null);setFileInput(n=>n+1);setMessage(t("Референс добавлен в черновик. Сохраните версию.","Reference added to draft. Save the version."));
  })}
  return <section className="creative-panel">
    <div className="creative-row"><label>{t("Сохранённые персонажи","Saved characters")}<select ref={picker} value={version?id:""} disabled={busy} onChange={e=>choose(e.target.value,e.currentTarget)}>
      <option value="">{t("Новый персонаж","New character")}</option>
      {lib.documents.filter(d=>d.kind==="character").map(d=><option key={d.id} value={d.id}>
        {d.id===id && !editing ? person.name+" · v"+version : d.name+" · v"+d.version}
      </option>)}</select></label>
      <button disabled={busy} onClick={e=>choose("",e.currentTarget)}>{t("Создать персонажа","Create character")}</button>
      {version>0 && !editing && <button disabled={busy} onClick={()=>{setRole("front");setRights("OWN");setReceipt("");setExclusions("");setDepictsReal(false);setConsentText("");setExpiry("");setDuration("");setEditing(true);setRetry(null);setMessage("");}}>{t("Новая версия персонажа","New character version")}</button>}</div>
    {destination!==null && <DiscardChanges t={t} finish={finishChoice} message={destination
        ? t("Если открыть другого персонажа, изменения в этой карточке пропадут.","Opening another character will discard the changes in this draft.")
        : t("Если создать персонажа, изменения в этой карточке пропадут.","Creating a character will discard the changes in this draft.")} />}
    <p>{version>0 ? "v"+version+" · "+(editing?t("Черновик новой версии","Draft of next version"):t("Версия зафиксирована","Identity Locked")) :t("Постоянные черты сохраняются в версии. Пустое поле означает «не указано».","Identity traits belong to a version. An empty field means not specified.")}</p>
    <fieldset disabled={!allowEdit}><legend>{t("Карточка персонажа","Character Bible")}</legend>
      <div className="creative-row"><label>{t("Имя персонажа","Character name")}<input value={person.name} maxLength={100} onChange={e=>setPerson({...person,name:e.target.value})}/></label>
      <label>{t("Тип персонажа","Identity type")}<select value={person.person} onChange={e => setPerson({
        ...person, person: e.target.value as Person["person"],
        ...(e.target.value === "real" ? { avatar_rig: undefined, avatar_voice: undefined } : {}),
      })}><option value="fictional">{t("Вымышленный","Fictional")}</option><option value="real">{t("Реальный человек","Real person")}</option></select></label></div>
      {person.person==="fictional" && !refsOnly && <label>{t("Риг локального аватара", "Local avatar rig")}
        <select value={person.avatar_rig ?? "mira/1"} onChange={e=>setPerson({...person,avatar_rig:e.target.value as Person["avatar_rig"]})}>
          <option value="mira/1">{t("Мира · v1", "Mira · v1")}</option>
          <option value="tavi/1">{t("Тави · v1", "Tavi · v1")}</option>
        </select></label>}
      {person.person === "fictional" && !refsOnly && <label>{t("Локальный голос", "Local voice")}
        <select value={person.avatar_voice ?? ""} onChange={event => {
          const voice = event.target.value as Person["avatar_voice"];
          setPerson({ ...person, avatar_voice: voice || undefined });
        }}>
          <option value="">{t("Использовать запись WAV", "Use a WAV recording")}</option>
          <option value="espeak-ru/1">{t("Русский · eSpeak NG v1", "Russian · eSpeak NG v1")}</option>
          <option value="espeak-en-us/1">{t("Английский (США) · eSpeak NG v1", "English (US) · eSpeak NG v1")}</option>
          <option value="piper-denis-ru/1">{t("Русский · Денис (Piper)", "Russian · Denis (Piper)")}</option>
          <option value="piper-joe-en-us/1">{t("Английский (США) · Джо (Piper)", "English (US) · Joe (Piper)")}</option>
        </select>
      </label>}
      {!refsOnly && lib.groups.map(g=><details key={g.en}><summary>{g[lang]}</summary><div className="creative-grid">{g.fields.map(f=><label key={f.id}>{f[lang]}<input maxLength={1000} placeholder={t("Не указано","Not specified")} value={person.traits[f.id]??""} onChange={e=>setPerson({...person,traits:{...person.traits,[f.id]:e.target.value}})}/></label>)}</div></details>)}
      <details open={refsOnly || undefined}><summary ref={references}>{t("Референсы и права","References and rights")}</summary>
      <p>{t("Только локально. До 4 МиБ на файл. Права относятся к использованию в этом черновике.","Stored locally. Up to 4 MiB per file. Rights apply to this planning draft.")}</p>
      <div className="creative-grid">
        <label>{t("Локальный файл","Local file")}<input key={fileInput} type="file" aria-describedby={file?fileHint:undefined} accept="image/png,image/jpeg,video/mp4,audio/wav"
          onChange={e=>{setFile(e.target.files?.[0]??null);setDuration("");setMessage("");}}/></label>
        <label>{t("Роль референса","Reference role")}<select value={role} onChange={e=>setRole(e.target.value)}>{Object.entries(referenceRoles(t)).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
        <label>{t("Права","Rights")}<select value={rights} onChange={e=>setRights(e.target.value)}><option>OWN</option><option>LICENSED</option></select></label>
        <label>{t("Основание прав","Rights evidence")}<input value={receipt} maxLength={100} onChange={e=>setReceipt(e.target.value)}/></label>
        <label>{t("Исключения","Exclusions")}<input value={exclusions} onChange={e=>setExclusions(e.target.value)}/></label>
        <label><input type="checkbox" checked={depictsReal} onChange={e=>setDepictsReal(e.target.checked)}/>{t("Изображён реальный человек","Depicts a real person")}</label>
        {file?.type.startsWith("video/")&&<label>{t("Длительность референса, с","Reference duration, s")}<input type="number" min=".01" step=".01" value={duration} onChange={e=>setDuration(e.target.value)}/></label>}
      </div><button disabled={!file||!receipt.trim()} onClick={attach}>{t("Привязать файл","Bind reference")}</button>
      {person.references.length===0?<p>{t("Нет привязанных референсов.","No bound references.")}</p>:person.references.map((r,i)=><p key={i}>{r.role} · {r.rights} · <code>{r.digest.slice(0,12)}</code> <button onClick={()=>setPerson({...person,references:person.references.filter((_,j)=>i!==j)})}>{t("Убрать","Remove")}</button></p>)}</details>
    </fieldset>
    {(needsConsent(person)||person.consent)&&<fieldset><legend>{t("Согласие на локальную подготовку","Local planning consent")}</legend><label>{t("Основание согласия","Consent evidence")}<input value={consentText} onChange={e=>setConsentText(e.target.value)}/></label>
      <label>{t("Согласие действует до (необязательно)","Consent expires at (optional)")}<input type="datetime-local" value={expiry} onChange={e=>setExpiry(e.target.value)}/></label>
      <button disabled={!allowEdit||!consentText.trim()} onClick={()=>consent(false)}>{t("Записать согласие","Record consent")}</button>
      <button disabled={busy||unconfirmed||!person.consent||!consentText.trim()} onClick={()=>consent(true)}>{t("Отозвать","Revoke")}</button></fieldset>}
    {file && <div>
      <p id={fileHint} style={{overflowWrap:"anywhere"}}><bdi>{file.name}</bdi>{" "}
        {t("ещё не привязан. В разделе «Референсы и права» укажите основание прав и нажмите «Привязать файл» или снимите выбор.",
          "hasn’t been bound yet. Under References and rights, enter rights evidence and choose Bind reference, or clear the selection.")}</p>
      <button type="button" disabled={!allowEdit} onClick={clearSelection}>{t("Снять выбор файла","Clear file selection")}</button>
    </div>}
    <button className="creative-primary" onClick={e=>save(e.currentTarget)} disabled={!allowEdit||!!file||!person.name.trim()}
      aria-describedby={file?fileHint:undefined}>{t("Сохранить версию персонажа","Save character version")}</button>
    <p role="status">{message}</p>
    {unconfirmed && <button type="button" ref={checkButton} disabled={busy}
      onKeyDown={e=>{if(e.key==="Enter" && e.repeat)e.preventDefault();}} onClick={checkVersion}>
      {t("Проверить версию","Check version")} · v{version+1}
    </button>}
    {retry && <button ref={retryButton} type="button" onKeyDown={e=>{if(e.key==="Enter" && e.repeat)e.preventDefault();}}
      onClick={e=>{
        restoreFocus.current=document.activeElement===e.currentTarget;
        void act(()=>updateList(retry));
      }}>{t("Обновить список","Refresh list")}</button>}
  </section>
}
