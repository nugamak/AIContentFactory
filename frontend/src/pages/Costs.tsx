import { Info, ShieldCheck, Wallet } from "lucide-react";
import { useCosts } from "../api/hooks";
import { MetricCard } from "../components/MetricCard";
import { PageHeader } from "../components/PageHeader";
import { Callout, Card, SkeletonRows } from "../components/primitives";
import { QueryView } from "../components/states";
import { useI18n } from "../i18n";
import { money, useFmt, usd } from "../lib/format";

export function Costs() {
  const { t, f } = useI18n();
  const fmt = useFmt();
  const x = t.costs;
  const costs = useCosts();
  const n = (v: number | null) => (v === null ? null : fmt.number(v));
  return (
    <>
      <PageHeader title={x.title} description={x.description} />
      <QueryView query={costs} loading={<Card><SkeletonRows rows={5} /></Card>}>
        {(c) => {
          const d = c.today;
          return (
            <div className="stack">
              <Card title={x.today} icon={<Wallet />} meta={f(x.tz, { tz: d.time_zone })} flush>
                <div className="metric-strip">
                  <MetricCard label={x.spent} value={d.spent === null ? null : money(d.spent)} hint={d.calls === 0 ? x.noCalls : d.unknown_cost_calls ? f(x.partial, { n: d.unknown_cost_calls }) : undefined} />
                  <MetricCard label={x.calls} value={d.calls} />
                  <MetricCard label={x.failedCalls} value={d.calls ? d.failed_calls : null} />
                  <MetricCard label={x.unknownCost} value={d.calls ? d.unknown_cost_calls : null} />
                </div>
              </Card>
              {d.by_role.length > 0 && (
                <Card title={x.byRole} flush>
                  <div className="table-wrap">
                    <table className="table">
                      <thead>
                        <tr>
                          <th>{x.role}</th>
                          <th>{x.model}</th>
                          <th className="col-num">{x.calls}</th>
                          <th className="col-num">{x.tokensIn}</th>
                          <th className="col-num">{x.tokensOut}</th>
                          <th className="col-num">{x.spent}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {d.by_role.map((r) => (
                          <tr key={r.role}>
                            <td>{t.enums.role[r.role] ?? r.role}</td>
                            <td className="mono" translate="no">{r.model}</td>
                            <td className="col-num">{r.calls}</td>
                            <td className="col-num">{n(r.input_tokens) ?? "—"}</td>
                            <td className="col-num">{n(r.output_tokens) ?? "—"}</td>
                            <td className="col-num">{money(r.spent)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </Card>
              )}
              <Card title={x.limits} flush>
                <div className="table-wrap">
                  <table className="table">
                    <thead>
                      <tr>
                        <th>{x.account}</th>
                        <th className="col-num">{x.perJob}</th>
                        <th className="col-num">{x.perDay}</th>
                        <th className="col-num">{x.perMonth}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {c.accounts.map((a) => (
                        <tr key={a.slug}>
                          <td>{a.name}</td>
                          <td className="col-num">{usd(a.budgets.per_job_usd)}</td>
                          <td className="col-num">{usd(a.budgets.daily_usd)}</td>
                          <td className="col-num">{usd(a.budgets.monthly_usd)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <p className="faint" style={{ fontSize: "var(--fs-xs)", padding: "var(--s-3) var(--s-4)" }}>{x.limitsNote}</p>
              </Card>
              <Callout icon={<ShieldCheck />}>{c.paid_calls_enabled ? x.paidOn : x.paidOff}</Callout>
              <Callout icon={<Info />}>{x.rule}</Callout>
            </div>
          );
        }}
      </QueryView>
    </>
  );
}
