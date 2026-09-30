import { ShieldCheck, Wallet } from "lucide-react";
import { useCosts } from "../api/hooks";
import { MetricCard } from "../components/MetricCard";
import { PageHeader } from "../components/PageHeader";
import { Callout, Card, SkeletonRows } from "../components/primitives";
import { QueryView } from "../components/states";
import { usd } from "../lib/format";

export function Costs() {
  const costs = useCosts();
  return (
    <>
      <PageHeader title="Costs" description="Spending on paid AI calls against each account's limits." />
      <QueryView query={costs} loading={<Card><SkeletonRows rows={5} /></Card>}>
        {(c) => (
          <div className="stack">
            <Card title="Today" icon={<Wallet />} flush>
              <div className="metric-strip">
                <MetricCard label="Spent today" value={c.spent_today_usd === null ? null : usd(c.spent_today_usd)} hint="Recorded from Phase 5" />
                <MetricCard label="Paid calls" value={null} hint="Recorded from Phase 5" />
                <MetricCard label="Cache hits" value={null} hint="Recorded from Phase 5" />
              </div>
            </Card>
            <Card title="Limits per account" flush>
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Account</th>
                      <th className="col-num">Per job</th>
                      <th className="col-num">Per day</th>
                      <th className="col-num">Per month</th>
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
            </Card>
            <Callout icon={<ShieldCheck />}>
              All limits are <strong>$0</strong>: paid AI calls are blocked until you set real limits (AN-7). {c.reason}
            </Callout>
          </div>
        )}
      </QueryView>
    </>
  );
}
