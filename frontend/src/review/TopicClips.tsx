import { useQueries } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api/client";
import { Button } from "../components/primitives";
import { useI18n } from "../i18n";
import { reviewCopy } from "./messages";
import { time, type EditView, type ReviewItem } from "./types";
import { topicMatches } from "./topicMatches";

export type TopicCue = { id: string; version: number; start: number };

export function TopicClips({ slug, topic, items, onChoose }: {
  slug: string; topic: string; items: ReviewItem[]; onChoose: (cue: TopicCue) => void;
}) {
  const { lang } = useI18n();
  const c = reviewCopy(lang);
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState(topic);
  const clips = open ? items.filter(i => i.reviewable && i.preview.available && i.kind !== "WHOLE_COMPOSITION") : [];
  // Only on demand. A saved edit or decision invalidates the per-version evidence.
  const reads = useQueries({ queries: clips.map(i => ({
    queryKey: ["review", slug, i.id, "topic", i.item_version],
    queryFn: ({ signal }: { signal: AbortSignal }) => api<EditView>(
      "/api/accounts/" + encodeURIComponent(slug) + "/content-items/" + encodeURIComponent(i.id) + "/edit",
      "GET", undefined, { signal }),
    retry: false,
  })) });
  const result = topicMatches(query, clips, reads.map(r => r.isError || r.isFetching ? undefined : r.data));
  const pending = reads.some(r => r.isPending || r.isFetching);
  return <details className="review-topics" onToggle={e => setOpen(e.currentTarget.open)}>
    <summary>{c.discoveryTopic} · {topic}</summary>
    {open && <div className="stack-sm">
      <label>{c.topicWords}
        <input type="search" className="input" value={query} maxLength={160} onChange={e => setQuery(e.currentTarget.value)} />
      </label>
      <p className="review-muted">{c.topicHelp}</p>
      {pending ? <p role="status">{c.topicLoading}</p> : <>
        {result.incomplete && <p role="alert">{c.topicIncomplete}</p>}
        {result.hits.length ? <div className="btn-row">
          {result.hits.map(hit => <Button key={hit.id} onClick={() => onChoose(hit)}>
            #{hit.rank} · {hit.words.join(", ")} · {time(hit.start)}
          </Button>)}
        </div> : !result.incomplete && <p role="status">{c.noTopicWords}</p>}
      </>}
    </div>}
  </details>;
}
