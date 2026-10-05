import { CheckCircle2, ShieldCheck } from "lucide-react";
import { useSecurity } from "../api/hooks";
import { PageHeader } from "../components/PageHeader";
import { Card, SkeletonRows } from "../components/primitives";
import { QueryView } from "../components/states";
import { useI18n } from "../i18n";

export function Security() {
  const { t, f } = useI18n();
  const x = t.security;
  const security = useSecurity();
  return (
    <>
      <PageHeader title={x.title} description={x.description} />
      <QueryView query={security} loading={<Card><SkeletonRows rows={6} /></Card>}>
        {(s) => {
          const r = x.rows;
          const rows: [string, string, string][] = [
            [r.local.title, f(r.local.value, { host: String(s.bind_host) }), r.local.text],
            [r.csrf.title, f(r.csrf.value, { header: String(s.csrf_header) }), r.csrf.text],
            [r.keys.title, f(r.keys.value, { store: String(s.credential_store) }), r.keys.text],
            [r.logs.title, r.logs.value, r.logs.text],
            [r.rights.title, r.rights.value, r.rights.text],
            [r.external.title, r.external.value, r.external.text],
          ];
          return (
            <Card flush title={x.protections} icon={<ShieldCheck />}>
              {rows.map(([title, value, text]) => (
                <div key={title} className="list-row" style={{ alignItems: "flex-start" }}>
                  <CheckCircle2 size={16} style={{ color: "var(--ok)", marginTop: 2, flex: "none" }} />
                  <div className="grow">
                    <div className="sec-row__head">
                      <span style={{ fontWeight: 600 }}>{title}</span>
                      <span className="mono faint sec-row__value">{value}</span>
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
