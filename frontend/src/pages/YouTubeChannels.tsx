import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { api } from "../api/client";
import { Badge, Button, Card } from "../components/primitives";
import { useI18n } from "../i18n";

interface Channel {
  id: string;
  channel_id: string;
  selected: boolean;
  authorization: "AUTH_REQUIRED";
}

type Change = { add: string } | { select: string };

export function YouTubeChannels({ slug }: { slug: string }) {
  const { t } = useI18n();
  const x = t.account.youtubeChannels;
  const client = useQueryClient();
  const path = `/api/accounts/${encodeURIComponent(slug)}/youtube-channels`;
  const key = ["youtube-channels", slug];
  const input = useRef<HTMLInputElement>(null);
  const [draft, setDraft] = useState("");
  const [invalid, setInvalid] = useState(false);
  const query = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => api<{ channels: Channel[] }>(path, "GET", undefined, { signal }),
  });
  const change = useMutation({
    mutationFn: (op: Change) => "add" in op
      ? api<Channel>(path, "POST", { channel_id: op.add })
      : api<Channel>(`${path}/${encodeURIComponent(op.select)}/selection`, "PUT"),
    onSuccess: async (_, op) => {
      if ("add" in op) setDraft("");
      await client.invalidateQueries({ queryKey: key, exact: true });
    },
  });
  return (
    <Card title={x.title}>
      <div className="stack">
        <form aria-label={x.save} className="stack" onSubmit={(event) => {
          event.preventDefault();
          if (change.isPending) return;
          const id = draft.trim();
          if (!/^UC[A-Za-z0-9_-]{22}$/.test(id)) {
            setInvalid(true);
            input.current?.focus();
            return;
          }
          change.mutate({ add: id });
        }}>
          <label htmlFor="yt-channel-id">{x.id}</label>
          <input ref={input} id="yt-channel-id" name="channel_id" className="input input--mono" value={draft}
            required autoComplete="off" spellCheck={false} readOnly={change.isPending}
            aria-invalid={invalid || undefined} aria-describedby={invalid ? "yt-channel-help yt-channel-error" : "yt-channel-help"}
            onChange={(event) => { setDraft(event.target.value); setInvalid(false); }} />
          <small id="yt-channel-help" className="muted">{x.help}</small>
          {invalid && <span id="yt-channel-error" role="alert">{x.invalid}</span>}
          <div><Button type="submit" disabled={change.isPending}>{x.save}</Button></div>
        </form>
        {query.isPending && <p>{t.common.loading}</p>}
        {query.isError && <div role="alert">{x.loadError} <Button onClick={() => void query.refetch()}>{x.retry}</Button></div>}
        {query.data && (query.data.channels.length === 0 ? <p>{x.empty}</p> :
          <ul className="stack" aria-label={x.title}>
            {query.data.channels.map((ch) => <li key={ch.id} className="row wrap">
              <span className="mono" translate="no">{ch.channel_id}</span>
              <Badge tone="neutral">{x.auth}</Badge>
              <Button size="sm" aria-label={`${x.choose} ${ch.channel_id}`} aria-pressed={ch.selected}
                aria-disabled={change.isPending} onClick={() => {
                  if (!change.isPending && !ch.selected) change.mutate({ select: ch.id });
                }}>{ch.selected ? x.selected : x.choose}</Button>
            </li>)}
          </ul>)}
        {change.isError && <span role="alert">{x.failed}</span>}
        <span role="status">{change.isSuccess ? ("add" in change.variables ? x.saved : x.changed) : ""}</span>
      </div>
    </Card>
  );
}
