import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import { Badge, Button, Card } from "../components/primitives";
import { useI18n } from "../i18n";

interface Channel {
  id: string;
  channel_id: string;
  selected: boolean;
  authorization: "AUTH_REQUIRED" | "IDENTITY_VERIFIED" | "STORE_UNAVAILABLE";
}

function VerifyChannel({ slug, path, channel, listAvailable }: {
  slug: string; path: string; channel: Channel; listAvailable: boolean;
}) {
  const x = useI18n().t.account.youtubeChannels;
  const client = useQueryClient();
  const busy = useRef(false);
  const check = useMutation({
    mutationFn: async () => {
      const result = await api<Channel>(`${path}/${encodeURIComponent(channel.id)}/verification`, "POST");
      if (result?.id !== channel.id || result.channel_id !== channel.channel_id ||
          result.selected !== true || result.authorization !== "IDENTITY_VERIFIED") {
        throw new Error("Channel verification response did not match the selection");
      }
    },
    retry: false,
    onSettled: async () => {
      try {
        await client.invalidateQueries({ queryKey: ["youtube-channels", slug], exact: true });
      } finally { busy.current = false; }
    },
  });
  const code = check.error instanceof ApiError ? check.error.code : null;
  const problem = code && Object.prototype.hasOwnProperty.call(x.problems, code)
    ? x.problems[code as keyof typeof x.problems] : x.checkFailed;
  const confirmed = check.isSuccess && listAvailable && channel.authorization === "IDENTITY_VERIFIED";
  return <>
    <Button size="sm" aria-disabled={check.isPending} aria-describedby="yt-verify-help"
      onClick={() => {
        if (busy.current) return;
        busy.current = true;
        check.mutate();
      }}>{channel.authorization === "IDENTITY_VERIFIED" ? x.recheck : x.verify}</Button>
    <small id="yt-verify-help">{x.verifyHelp}</small>
    <span role="status">{check.isPending ? x.checking : confirmed ? x.checked : ""}</span>
    {(check.isError || (check.isSuccess && !confirmed)) && <span role="alert">{problem}</span>}
  </>;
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
              <Badge tone={ch.authorization === "IDENTITY_VERIFIED" ? "ok" : "neutral"}>
                {ch.authorization === "IDENTITY_VERIFIED" ? x.verified
                  : ch.authorization === "STORE_UNAVAILABLE" ? x.problems.STORE_UNAVAILABLE : x.auth}
              </Badge>
              <Button size="sm" aria-label={`${x.choose} ${ch.channel_id}`} aria-pressed={ch.selected}
                aria-disabled={change.isPending} onClick={() => {
                  if (!change.isPending && !ch.selected) change.mutate({ select: ch.id });
                }}>{ch.selected ? x.selected : x.choose}</Button>
              {ch.selected && <VerifyChannel slug={slug} path={path} channel={ch} listAvailable={query.isSuccess} />}
            </li>)}
          </ul>)}
        {change.isError && <span role="alert">{x.failed}</span>}
        <span role="status">{change.isSuccess ? ("add" in change.variables ? x.saved : x.changed) : ""}</span>
      </div>
    </Card>
  );
}
