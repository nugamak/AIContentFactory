import { useState } from "react";
import { ButtonLink, Card, Field } from "../components/primitives";
import { useI18n } from "../i18n";
import { accountPath, useCurrentAccount } from "../layout/AccountContext";
import { socialCopy } from "./socialCopy";

export function SocialAccountPicker() {
  const {lang}=useI18n(), x=socialCopy[lang], {accounts,target}=useCurrentAccount();
  const [picked,setPicked]=useState("");
  const slug=accounts.some(a=>a.slug===picked)?picked:(target??"");
  return <Card title={x.hub}><div className="social-controls">
    <Field htmlFor="social-account" label={x.account}><select className="input" id="social-account" value={slug}
      onChange={e=>setPicked(e.target.value)}>
      {!slug && <option value="">{x.selectAccount}</option>}
      {accounts.map(a=><option key={a.slug} value={a.slug}>{a.name}</option>)}
    </select></Field>
    {slug && <ButtonLink to={accountPath(slug,"social")}>{x.open}</ButtonLink>}
    <ButtonLink to="/connections/batch">{lang==="ru"?"Сводное планирование":"Plan across accounts"}</ButtonLink>
  </div></Card>;
}
