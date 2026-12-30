import { useQuery } from "@tanstack/react-query";
import { useNavigate, useSearchParams } from "react-router-dom";
import { EpisodeBinding, EpisodeStudio } from "./EpisodeStudio";
import { MuseStudio } from "./MuseStudio";
import { VideoBinding, SavedVideo } from "./VideoWorkflow";
import { ExportStudio } from "./ExportStudio";
import { api } from "../api/client";
import { useJobs, useProviders } from "../api/hooks";
import { useCurrentAccount, accountSwitchPath } from "../layout/AccountContext";
import { useI18n } from "../i18n";
import type { Hub } from "../pages/socialTypes";
import { useReviewInbox } from "../review/hooks";
import { StoryBinding } from "./StoryBinding";
import { WorkflowStudio } from "./WorkflowStudio";
import type { Feed } from "./feed";

type Session = {
  daily: { enabled: boolean; automatic: boolean; time: string; timezone: string } | null;
  session: { workers: string[]; paused: boolean; cycle: boolean };
};
import { GraphBinding } from "./GraphBinding";

export default function Live() {
  const [params] = useSearchParams();
  const { account } = useCurrentAccount();
  if (params.get("view") === "video") {
    const id = params.get("workflow");
    return <SavedVideo key={account!.id + ":" + id} account={account!} id={id} />;
  }
  if (params.get("view") === "muse") {
    const server = params.get("server") === "1";
    const doc = params.get("doc");
    return <MuseStudio key={account!.id + ":" + server + ":" + doc} slug={account!.slug} name={account!.name}
      doc={doc} serverMode={server} />;
  }
  if (params.get("view") === "episodes")
    return <EpisodeStudio key={account!.id} account={account!} />;
  if (params.get("view") === "exports")
    return <ExportStudio key={account!.id} account={account!} />;
  return <GraphStudio />;
}

function GraphStudio() {
  const { account, accounts } = useCurrentAccount();
  const { lang } = useI18n();
  const navigate = useNavigate();
  const slug = account!.slug;
  const root = "/api/accounts/" + encodeURIComponent(slug);
  const own = useJobs(50, slug);
  const others = useQuery({
    queryKey: ["workflow", "activity"],
    refetchInterval: 15000,
    queryFn: async ({ signal }) => {
      const response = await api<{ jobs: { account_id: string | null; state: string }[] }>(
        "/api/queue/jobs?limit=100",
        "GET",
        undefined,
        { signal },
      );
      const counts: Record<string, number> = {};
      for (const j of response.jobs)
        if (j.account_id && ["RUNNING", "LEASED"].includes(j.state))
          counts[j.account_id] = (counts[j.account_id] ?? 0) + 1;
      return counts;
    },
  });
  const hub = useQuery({
    queryKey: ["workflow", "destinations", slug],
    retry: false,
    refetchInterval: 30000,
    queryFn: ({ signal }) => api<Hub>(root + "/social", "GET", undefined, { signal }),
  });
  const session = useQuery({
    queryKey: ["workflow", "autopilot", slug],
    retry: false,
    refetchInterval: 15000,
    queryFn: ({ signal }) => api<Session>(root + "/social/autopilot", "GET", undefined, { signal }),
  });
  const inbox = useReviewInbox(slug);
  const providers = useProviders();
  const feed: Feed = {
    accounts,
    account: account!,
    live: true,
    counts: others.isError ? undefined : others.data,
    jobs: own.isError ? undefined : own.data?.jobs.filter((j) => j.account_id === account!.id),
    runs: inbox.isError ? undefined : inbox.data?.runs,
    hub: hub.isError ? undefined : hub.data,
    session: session.isError ? undefined : session.data,
    providers: providers.isError ? undefined : providers.data,
  };
  return (
    <WorkflowStudio
      key={account!.id}
      initialLanguage={lang}
      videoBinding={props => <VideoBinding key={props.flowId+":"+props.revision} account={account!} {...props} />}
      episodeBinding={props => <EpisodeBinding key={props.flowId+":"+props.revision} account={account!} {...props} />}
      graphBinding={props => <GraphBinding key={props.flowId+":"+props.revision} account={account!} {...props} />}
      storyBinding={props => <StoryBinding key={props.revision} account={account!} {...props} />}
      feed={feed}
      switchTo={(target) => navigate(accountSwitchPath(target, "workflow-studio", window.location.search))}
    />
  );
}
