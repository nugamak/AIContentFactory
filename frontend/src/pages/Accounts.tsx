import { FileCode2, Users } from "lucide-react";
import { useAccounts } from "../api/hooks";
import { AccountCard } from "../components/AccountCard";
import { PageHeader } from "../components/PageHeader";
import { Callout, Card, SkeletonRows } from "../components/primitives";
import { EmptyState, Fill, QueryView } from "../components/states";
import { useI18n } from "../i18n";

export function Accounts() {
  const { t } = useI18n();
  const accounts = useAccounts();
  const code = (s: string) => <code className="code" translate="no">{s}</code>;
  return (
    <>
      <PageHeader title={t.accounts.title} description={t.accounts.description} />
      <QueryView
        query={accounts}
        loading={
          <div className="grid grid-auto">
            {[0, 1].map((i) => (
              <Card key={i}>
                <SkeletonRows rows={6} />
              </Card>
            ))}
          </div>
        }
        isEmpty={(list) => list.length === 0}
        empty={
          <EmptyState icon={<Users />} title={t.accounts.none}>
            <Fill text={t.accounts.noneText} values={{ cmd: code(".\\factory.cmd db seed"), dir: code("configs\\accounts") }} />
          </EmptyState>
        }
      >
        {(list) => (
          <div className="stack">
            <div className="grid grid-auto">
              {list.map((a) => (
                <AccountCard key={a.slug} account={a} />
              ))}
            </div>
            <Callout icon={<FileCode2 />}>
              <Fill text={t.accounts.addHint} values={{ dir: code("configs\\accounts\\"), cmd: code("factory db seed") }} />
            </Callout>
          </div>
        )}
      </QueryView>
    </>
  );
}
