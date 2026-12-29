import { useQuery } from "@tanstack/react-query";
import { Clapperboard, Film, Images, Lightbulb, Mic, NotebookPen, Scissors } from "lucide-react";
import { api } from "../api/client";
import type { StoryOffer } from "../api/storyWorkflow";
import type { Account } from "../api/types";
import { socialPath } from "../pages/socialTypes";
import { templates, titles, type Text } from "../workflow/graph";
import type { ControlItem } from "./control";

const icons = { idea: Lightbulb, script: NotebookPen, frames: Images, video: Film,
  voice: Mic, edit: Scissors, review: Clapperboard };

const revision = (v: unknown) => typeof v === "number" && Number.isSafeInteger(v) && v > 0;
export function hasStory(row: ControlItem) {
  return !!row.workflow_id && revision(row.profile_version) && revision(row.version_id) &&
    typeof row.workflow_sha256 === "string" && /^[a-f0-9]{64}$/.test(row.workflow_sha256);
}

// A proposal can exist without a binding. Never substitute its document for a
// different version, or derive a live node from the account's latest queue job.
async function savedStory(account: Account, row: ControlItem, signal: AbortSignal) {
  const { current, document: doc } = await api<StoryOffer>(
    socialPath(account.slug) + "/daily/story-workflow", "GET", undefined, {signal});
  if (!current || current.id !== row.workflow_id || current.version !== row.version_id ||
      current.sha256 !== row.workflow_sha256 || doc?.schema !== "daily-story/1" ||
      doc.account_id !== account.id || doc.profile_version !== row.profile_version ||
      doc.plan?.id !== current.id || !revision(doc.plan.version) ||
      typeof doc.plan.name !== "string" || !doc.plan.name.trim() ||
      doc.output !== "LOCAL_REVIEW" || doc.max_external_cost_usd_micros !== 0 ||
      !Array.isArray(doc.steps) || doc.steps.length !== templates.story.length ||
      doc.steps.some((step, i) => step !== templates.story[i]) ||
      typeof doc.video !== "string" || !doc.video.startsWith("wan-") ||
      typeof doc.voice !== "string" || !doc.voice.startsWith("piper-")) return null;

  // Keep topics, asset references and other proposal fields out of the monitor cache.
  return { name: doc.plan.name, version: doc.plan.version, video: doc.video, voice: doc.voice };
}

export function ControlStory({account, row, t}: {account: Account; row: ControlItem; t: Text}) {
  const story = useQuery({
    queryKey: ["control-story", account.id, row.slug, row.profile_version, row.workflow_id, row.version_id, row.workflow_sha256],
    queryFn: ({signal}) => savedStory(account, row, signal),
    retry: false, gcTime: 0, refetchOnWindowFocus: false,
  });
  const doc = story.data;
  if (story.isPending) return <p role="status">{t("Сверяем схему Daily…", "Checking the Daily workflow…")}</p>;
  if (story.isError || !doc) return <p role="status">
    {story.isError ? t("Не удалось проверить схему. Откройте Daily для проверки профиля.",
      "Could not verify the workflow. Open Daily to check the profile.")
      : t("Привязка не совпадает. Обновите диспетчерскую.", "Binding mismatch. Refresh the control center.")}
  </p>;

  const names = titles(t);
  const notes = { idea: "RU", script: "Qwen", frames: "3 × 5 " + t("с","s"), video: "Wan",
    voice: "Piper", edit: "FFmpeg", review: t("Локально", "Local") };
  const label = t("Сохранённая схема", "Saved workflow");
  return <section className="kd-story" aria-label={label + " · " + account.name}>
    <div className="kd-story-heading">
      <strong>{account.name} · Daily v{row.version_id}</strong>
      <span>{label}</span>
    </div>
    <small>{t("Раскадровка", "Storyboard")} · {doc.name} v{doc.version} · {t("Профиль", "Profile")} v{row.profile_version}</small>
    <ol aria-label={t("Этапы схемы", "Workflow steps")}>
      {templates.story.map(step => {
        const Icon = icons[step];
        return <li key={step}><Icon size={17} aria-hidden/>{names[step]}<small>{notes[step]}</small></li>;
      })}
    </ol>
    <details>
      <summary>{t("Параметры схемы", "Workflow details")} · {row.workflow_sha256?.slice(0,12)}</summary>
      <small>{doc.video} · {doc.voice}</small>
      <small>{row.slug} · {row.workflow_id}</small>
      <small>SHA-256 · {row.workflow_sha256}</small>
    </details>
  </section>;
}
