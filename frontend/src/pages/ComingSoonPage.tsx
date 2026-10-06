import { PageHeader } from "../components/PageHeader";
import { ComingSoon } from "../components/states";
import { useI18n } from "../i18n";
import { UPCOMING, type UpcomingKey } from "../layout/nav";

export function ComingSoonPage({ section }: { section: UpcomingKey }) {
  const { t, f } = useI18n();
  const s = t.soon.sections[section];
  const n = UPCOMING.find((i) => i.key === section)?.soon ?? 0;
  const phase = n === 0 ? t.common.aLaterPhase : f(t.common.phase, { n });
  return (
    <>
      <PageHeader title={s.title} description={s.text} />
      <ComingSoon title={f(t.soon.notBuilt, { title: s.title })} phase={phase}>
        {s.what}
      </ComingSoon>
    </>
  );
}
