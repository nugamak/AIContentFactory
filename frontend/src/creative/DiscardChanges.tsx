import { useId, useLayoutEffect, useRef } from "react";
import type { Message } from "./types";

export function DiscardChanges({t,message,finish}:{
  t:Message; message:string; finish:(discard:boolean)=>void;
}){
  const dialog=useRef<HTMLDialogElement>(null);
  const title=useId(), description=useId();
  useLayoutEffect(()=>{dialog.current?.showModal();},[]);
  function decide(discard:boolean){
    dialog.current?.close();
    finish(discard);
  }
  return <dialog ref={dialog} className="creative-discard" aria-labelledby={title}
    aria-describedby={description} onCancel={event=>{event.preventDefault();decide(false);}}>
    <strong id={title}>{t("Несохранённые изменения","Unsaved changes")}</strong>
    <p id={description}>{message}</p>
    <div className="creative-row">
      <button type="button" className="creative-primary" onClick={()=>decide(false)}>{t("Продолжить редактирование","Keep editing")}</button>
      <button type="button" onClick={()=>decide(true)}>{t("Отбросить изменения","Discard changes")}</button>
    </div>
  </dialog>;
}
