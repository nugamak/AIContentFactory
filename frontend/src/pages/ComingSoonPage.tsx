import { PageHeader } from "../components/PageHeader";
import { ComingSoon } from "../components/states";

const SECTIONS = {
  planner: { title: "Content Planner", phase: "Phase 13", text: "A calendar of upcoming clips per account and platform, built on the publishing schedule.", what: "Plan by slot, move clips between days, see gaps before they happen." },
  autopilot: { title: "Autopilot", phase: "Phase 5", text: "Runs discovery and production on each account's schedule without you pressing a button.", what: "Start and pause per account, with the kill switch always one click away." },
  generators: { title: "Generators", phase: "Phase 16", text: "Plug-in content generators beyond Shorts from long videos.", what: "Each generator declares its inputs, costs and outputs." },
  analytics: { title: "Analytics", phase: "Phase 13", text: "Views, retention and follower growth collected from each platform after publishing.", what: "Per clip, per account and per discovery mode." },
  experiments: { title: "Experiments", phase: "Phase 14", text: "A/B tests on hooks, titles, thumbnails and posting times.", what: "Variants, sample sizes and results with confidence intervals." },
  learning: { title: "Learning", phase: "Phase 14", text: "Suggestions drawn from what performed well. Suggestions only: nothing changes without your approval.", what: "Each suggestion shows the evidence behind it." },
  templates: { title: "Templates", phase: "Phase 11", text: "Reusable hook, subtitle and layout templates per account.", what: "Preview on a 9:16 frame before you apply one." },
  community: { title: "Community", phase: "a later phase", text: "Reads comments and drafts replies for you to approve. It never posts on its own and never fakes engagement.", what: "Classification and reply drafts with manual approval." },
} as const;

export function ComingSoonPage({ section }: { section: keyof typeof SECTIONS }) {
  const s = SECTIONS[section];
  return (
    <>
      <PageHeader title={s.title} description={s.text} />
      <ComingSoon title={`${s.title} is not built yet`} phase={s.phase}>
        {s.what}
      </ComingSoon>
    </>
  );
}
