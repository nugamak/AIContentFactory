import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { api } from "../api/client";
import { accountPath } from "../layout/AccountContext";
import type { Text, StoryLane } from "./graph";
import type { Profile } from "./feed";

type Pin = { id: string; version: number; sha256: string };
type Offer = {
  document: {
    schema: string; account_id: string; profile_version: number; steps: string[]; topics: string[];
    output: string; max_external_cost_usd_micros: number; plan: Pin & { name: string };
    times: string[]; timezone: string; video: string; voice: string; product_sha256: string;
    banner: { start_s: number; end_s: number };
  };
  current: Pin | null;
  quote_sha256: string;
};

export type CheckedStory = { lane: StoryLane; revision: number; fresh: () => boolean; t: Text };

// Mounted only by the installed route. The offline Copilot has no binding capability.
export function StoryBinding({ account, lane, revision, fresh, t }: CheckedStory & { account: Profile }) {
  const url = "/api/accounts/" + encodeURIComponent(account.slug) + "/social/daily/story-workflow";
  const [stale, setStale] = useState(false);
  const check = useMutation({
    retry: false,
    mutationFn: async () => {
      const offer = await api<Offer>(url, "GET");
      const d = offer.document;
      if (d.schema !== "daily-story/1" || d.output !== "LOCAL_REVIEW" ||
          d.account_id !== account.id || d.max_external_cost_usd_micros !== 0 ||
          JSON.stringify(d.steps) !== JSON.stringify(lane.steps) ||
          JSON.stringify(d.topics) !== JSON.stringify(lane.topics)) return null;
      return offer;
    },
  });
  const bind = useMutation({
    retry: false,
    mutationFn: (quote: Offer) => api<Pin>(url, "POST", {
      confirmed: true, steps: lane.steps, quote_sha256: quote.quote_sha256, max_external_cost_usd_micros: 0,
    }),
  });
  const doc = check.data?.document;
  const pin = bind.data ?? check.data?.current;
  const busy = check.isPending || bind.isPending;
  return <section className="wf-stack" aria-label={t("Привязка Daily", "Daily binding")}>
    <strong>{t("Свой продукт", "Own artwork")} · {account.name} · Studio v{revision}</strong>
    {stale ? <p role="alert">{t("Схема изменилась. Откройте её заново.", "The layout changed. Reopen it.")}</p> : <>
      {!pin && <button disabled={busy} onClick={() => {
        if (!fresh()) return setStale(true);
        bind.reset();
        check.mutate();
      }}>{t("Сравнить с профилем Daily", "Compare with Daily profile")}</button>}
      {busy && <p role="status">{t("Проверяем…", "Checking…")}</p>}
      {check.isError && <p role="alert">{t(
        "Привязка недоступна. Проверьте версию приложения, права и включённый профиль «Свой продукт» с двумя выпусками.",
        "Binding unavailable. Check the app version, rights and enabled two-slot owned artwork profile.")}</p>}
      {check.data === null && <p role="alert">{t(
        "Схема или темы не совпадают. Укажите темы сохранённого профиля по порядку, каждую с новой строки.",
        "The lane or topics differ. Enter the saved profile topics in order, one per line.")}</p>}
      {doc && <div>
        <p>{doc.plan.name} · v{doc.plan.version} · Daily v{doc.profile_version}</p>
        <ol>{doc.topics.map(topic => <li key={topic}>{topic}</li>)}</ol>
        <p>{doc.times.join(" / ")} · {doc.timezone}</p>
        <p>PNG {doc.product_sha256.slice(0,12)}… · {doc.banner.start_s}–{doc.banner.end_s} s</p>
        <p>Qwen · {doc.video} · {doc.voice} · 3 × 5 s · 0 USD</p>
        <p>{t("Действующее расписание. Только Review и экспорт. Закрепление не создаёт задание.",
          "Existing schedule. Review and export only. Binding does not create a job.")}</p>
      </div>}
      {bind.isError ? <p role="alert">{t("Сверьте профиль ещё раз.", "Check the profile again.")}</p>
        : pin ? <p role="status">{t("Шаблон Daily", "Daily template")} v{pin.version} · {pin.sha256.slice(0,16)}</p>
        : check.data && <button disabled={busy} onClick={() => {
          if (!fresh()) return setStale(true);
          bind.mutate(check.data!);
        }}>{t("Закрепить за расписанием", "Bind to schedule")}</button>}
    </>}
    {(check.isSuccess || check.isError) && <a className="wf-ext" href={accountPath(account.slug,"daily")}>
      {pin ? t("К запуску в Daily", "Open Daily to run") : t("Настроить Daily", "Configure Daily")}
    </a>}
  </section>;
}
