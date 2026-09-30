import { FileCode2, Users } from "lucide-react";
import { useAccounts } from "../api/hooks";
import { AccountCard } from "../components/AccountCard";
import { PageHeader } from "../components/PageHeader";
import { Callout, Card, SkeletonRows } from "../components/primitives";
import { EmptyState, QueryView } from "../components/states";

export function Accounts() {
  const accounts = useAccounts();
  return (
    <>
      <PageHeader
        title="Accounts"
        description="Each account is one channel identity with its own niche, discovery, branding and schedule."
      />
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
          <EmptyState icon={<Users />} title="No accounts yet">
            Run <code className="code">.\factory.cmd db seed</code> to load Gaming and Food from <code className="code">configs\accounts</code>.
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
              New accounts are added as files in <code className="code">configs\accounts\</code> and loaded with{" "}
              <code className="code">factory db seed</code>. Creating accounts from this page comes later.
            </Callout>
          </div>
        )}
      </QueryView>
    </>
  );
}
