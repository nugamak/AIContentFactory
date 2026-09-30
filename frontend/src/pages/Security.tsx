import { CheckCircle2, ShieldCheck } from "lucide-react";
import { useSecurity } from "../api/hooks";
import { PageHeader } from "../components/PageHeader";
import { Card, SkeletonRows } from "../components/primitives";
import { QueryView } from "../components/states";

export function Security() {
  const security = useSecurity();
  return (
    <>
      <PageHeader title="Security" description="How the Control Center protects your machine, keys and channels." />
      <QueryView query={security} loading={<Card><SkeletonRows rows={6} /></Card>}>
        {(s) => {
          const rows: [string, string, string][] = [
            ["Local only", `Listens on ${String(s.bind_host)}`, "Other devices on the network cannot reach it. Opening it up is blocked until authentication and TLS exist."],
            ["Request protection", `Header ${String(s.csrf_header)} required`, "Other websites open in your browser cannot change factory state, even on localhost."],
            ["Keys and tokens", `Stored in ${String(s.credential_store)}`, "Never in files, logs, or this web page."],
            ["Logs", "Secrets masked", "Values that look like keys, tokens or passwords are replaced before logs are written."],
            ["Unknown rights", "Never auto-published", "Clips with UNKNOWN rights wait for your approval (AN-5). No setting can change this."],
            ["External text", "Treated as data", "Titles, comments and AI output are never executed as commands, paths or URLs."],
          ];
          return (
            <Card flush title="Protections in place" icon={<ShieldCheck />}>
              {rows.map(([title, value, text]) => (
                <div key={title} className="list-row" style={{ alignItems: "flex-start" }}>
                  <CheckCircle2 size={16} style={{ color: "var(--ok)", marginTop: 2, flex: "none" }} />
                  <div className="grow">
                    <div className="row-between wrap">
                      <span style={{ fontWeight: 600 }}>{title}</span>
                      <span className="mono faint" style={{ fontSize: "var(--fs-xs)" }}>{value}</span>
                    </div>
                    <p className="muted" style={{ fontSize: "var(--fs-sm)", marginTop: 2 }}>{text}</p>
                  </div>
                </div>
              ))}
            </Card>
          );
        }}
      </QueryView>
    </>
  );
}
