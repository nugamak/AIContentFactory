import { PageHeader } from "../components/PageHeader";
import { ComingSoon } from "../components/states";
import { useI18n } from "../i18n";

const PHASE = { planner: 13, autopilot: 5, generators: 16, analytics: 13, experiments: 14, learning: 14, templates: 11, community: 0 } as const;

export function ComingSoonPage({ section }: { section: keyof typeof PHASE }) {
  const { t, f } = useI18n();
  const s = t.soon.sections[section];
  const phase = PHASE[section] === 0 ? t.common.aLaterPhase : f(t.common.phase, { n: PHASE[section] });
  return (
    <>
      <PageHeader title={s.title} description={s.text} />
      <ComingSoon title={f(t.soon.notBuilt, { title: s.title })} phase={phase}>
        {s.what}
      </ComingSoon>
    </>
  );
}
