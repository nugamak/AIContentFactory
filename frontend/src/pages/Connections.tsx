import { KeyRound, ShieldCheck } from "lucide-react";
import { useConnections } from "../api/hooks";
import { ConnectionCard } from "../components/ConnectionCard";
import { PageHeader } from "../components/PageHeader";
import { Callout, Card, SkeletonRows } from "../components/primitives";
import { QueryView } from "../components/states";

export function Connections() {
  const connections = useConnections();
  return (
    <>
      <PageHeader
        title="Connections"
        description="Publishing platforms and AI providers. Nothing is connected yet; each integration arrives with its phase."
      />
      <QueryView query={connections} loading={<Card><SkeletonRows rows={6} /></Card>}>
        {(items) => (
          <div className="stack-lg">
            <section className="stack">
              <div className="section-title">
                <h2>Publishing platforms</h2>
              </div>
              <div className="grid grid-auto">
                {items.filter((c) => c.kind === "platform").map((c) => <ConnectionCard key={c.id} connection={c} />)}
              </div>
            </section>
            <section className="stack">
              <div className="section-title">
                <h2>AI providers</h2>
              </div>
              <div className="grid grid-auto">
                {items.filter((c) => c.kind === "ai").map((c) => <ConnectionCard key={c.id} connection={c} />)}
              </div>
            </section>
            <Callout icon={<ShieldCheck />}>
              Tokens and API keys are kept in <strong>Windows Credential Manager</strong>, never in files, logs or this page. This page
              only shows whether a key exists. <KeyRound size={13} style={{ verticalAlign: "-2px" }} /> Keys are added when each
              integration is built.
            </Callout>
          </div>
        )}
      </QueryView>
    </>
  );
}
