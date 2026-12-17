import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { Button } from "../components/primitives";
import { useLocalCopy } from "./socialTools";

type Pin = { id: string; version: number; sha256: string };
type Offer = {
  quote_sha256: string;
  previous_version: number;
  current: Pin | null;
  document: {
    profile_version: number; steps: string[]; topics: string[]; timezone: string; times: string[];
    plan: Pin & { name: string }; video: string; voice: string; product_sha256: string;
    banner: { start_s: number; end_s: number }; captions: boolean; writer_seed: number | null;
  };
};
type Props = {
  root: string; profileVersion: number; day: string; busy: boolean;
  onLaunch: (digest: string) => void;
};

export function DailyStoryWorkflow({root, profileVersion, day, busy, onLaunch}: Props) {
  const t = useLocalCopy();
  const [opened, setOpened] = useState(false);
  const cache = useQueryClient();
  const url = root + "/story-workflow";
  const key = ["story-workflow", url, profileVersion];
  const check = useQuery({
    queryKey: key, enabled: opened, retry: false,
    queryFn: ({signal}) => api<Offer>(url, "GET", undefined, {signal}),
  });
  const bind = useMutation({
    retry: false,
    mutationFn: (offer: Offer) => api<Pin>(url, "POST", {
      steps: offer.document.steps, quote_sha256: offer.quote_sha256,
      max_external_cost_usd_micros: 0, confirmed: true,
    }),
    onSuccess: () => cache.invalidateQueries({queryKey: key}),
  });
  const offer = check.data;
  const doc = offer?.document;
  const locked = busy || check.isFetching || bind.isPending;
  return <details onToggle={e => setOpened(e.currentTarget.open)} className="daily-profile-fields">
    <summary>{t("Шаблон выпуска · свой продукт", "Episode template · own product")}</summary>
    {opened && <div className="stack-sm">
      {check.isFetching && <span role="status">{t("Проверяем профиль и права…", "Checking profile and rights…")}</span>}
      {check.isError || bind.isError || (doc && doc.profile_version !== profileVersion)
        ? <p role="alert">{t("Проверьте сохранённый профиль, права на PNG и раскадровку. Обновите страницу, если настройки менялись.",
            "Check the saved profile, PNG rights and storyboard. Reload if settings changed.")}
          <Button disabled={locked} onClick={() => {bind.reset(); void check.refetch();}}>{t("Проверить ещё раз", "Check again")}</Button></p>
        : doc && offer && <>
          <strong>{doc.plan.name} · v{doc.plan.version} · 9:16 · 3 × 5 {t("с", "s")}</strong>
          <p>{t("Тема → Qwen → сцены → Wan → Piper → монтаж → Review",
            "Brief → Qwen → shots → Wan → Piper → edit → Review")}</p>
          <ol>{doc.topics.map(topic => <li key={topic}>{topic}</li>)}</ol>
          <p>{doc.times.join(" / ")} · {doc.timezone} · {doc.voice} · {doc.video}</p>
          <p>PNG {doc.product_sha256.slice(0,12)}… · {doc.banner.start_s}–{doc.banner.end_s} {t("с", "s")}
            {" · "}{doc.captions ? t("С субтитрами","Captions on") : t("Без субтитров","Captions off")}</p>
          <p className="muted">{t("Профиль", "Profile")} v{profileVersion} · {t(
            "Локально, внешние расходы 0 USD. Нужна активная GPU-сессия. Только Review и экспорт. После изменения профиля закрепите новую версию.",
            "Local, external cost USD 0. Requires an active GPU session. Review and export only. Bind a new version after changing the profile.")}</p>
          {offer.current ? <>
            <span className="mono" data-testid="bound-story">{t("Закреплено", "Bound")} · v{offer.current.version} · {offer.current.sha256.slice(0,16)}</span>
            <Button disabled={locked || !day} onClick={() => onLaunch(offer.current!.sha256)}>
              {t("Запустить по шаблону", "Run template")} · {day} · {t("слот 1","slot 1")}</Button>
          </> : <>
            <p>{t("Оба времени уже включены в Daily. Закрепление сохранит эту схему для новых заданий. Оно не запустит выпуск сейчас.",
              "Both times are already enabled in Daily. Binding saves this workflow for future jobs. It does not start an episode now.")}</p>
            <Button disabled={locked} onClick={() => bind.mutate(offer)}>
              {t("Сохранить и закрепить за расписанием", "Save and bind to schedule")} · v{offer.previous_version+1}</Button>
          </>}
        </>}
    </div>}
  </details>;
}
