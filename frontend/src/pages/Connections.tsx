import { ArrowRight, Cpu, ShieldCheck } from "lucide-react";
import { useConnections } from "../api/hooks";
import { ConnectionCard } from "../components/ConnectionCard";
import { PageHeader } from "../components/PageHeader";
import { ButtonLink, Callout, Card, SkeletonRows } from "../components/primitives";
import { QueryView } from "../components/states";
import { useI18n } from "../i18n";
import { SocialAccountPicker } from "./SocialAccountPicker";
import "./socialHub.css";

export function Connections() {
  const { t } = useI18n();
  const x = t.connections;
  const connections = useConnections();
  return (
    <>
      <PageHeader title={x.title} description={x.description} />
      <SocialAccountPicker />
      <QueryView query={connections} loading={<Card><SkeletonRows rows={6} /></Card>}>
        {(items) => (
          <div className="stack-lg">
            <section className="stack">
              <div className="section-title">
                <h2>{x.platforms}</h2>
              </div>
              <div className="grid grid-auto">
                {items.map((c) => (
                  <ConnectionCard key={c.id} connection={c} />
                ))}
              </div>
            </section>
            <Callout icon={<Cpu />}>
              <div className="row-between wrap" style={{ gap: 12 }}>
                <span>{x.aiLink}</span>
                <ButtonLink to="/providers" size="sm" icon={<ArrowRight />}>
                  {x.openProviders}
                </ButtonLink>
              </div>
            </Callout>
            <Callout icon={<ShieldCheck />}>{x.secrets}</Callout>
          </div>
        )}
      </QueryView>
    </>
  );
}
