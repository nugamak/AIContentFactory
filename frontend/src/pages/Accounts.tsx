import { useLocation } from "react-router-dom";
import { useControl } from "../layout/control";
import { useEffect, useRef, useState } from "react";
import { DestinationResults, type PreviewSelection } from "../components/DestinationResults";
import { Cpu, Users } from "lucide-react";
import { useAccounts } from "../api/hooks";
import { AccountCard } from "../components/AccountCard";
import { PageHeader } from "../components/PageHeader";
import { ButtonLink, Card, SkeletonRows } from "../components/primitives";
import { EmptyState, Fill, QueryView } from "../components/states";
import { useI18n } from "../i18n";

export function Accounts() {
  const { t, lang } = useI18n();
  const accounts = useAccounts();
  const control = useControl(!!accounts.data?.length);
  const [preview, select] = useState<PreviewSelection | null>(null);
  const { hash, key } = useLocation();
  const setup = useRef<HTMLElement>(null);
  useEffect(() => {
    if (hash !== "#setup" || accounts.isPending) return;
    // The shell restores main focus on navigation. Reveal the guide after that and the initial list.
    const frame = requestAnimationFrame(() => {
      setup.current?.focus({ preventScroll: true });
      setup.current?.scrollIntoView({ block: "center" });
    });
    return () => cancelAnimationFrame(frame);
  }, [key, hash, accounts.isPending]);
  const code = (s: string) => <code className="code" translate="no">{s}</code>;
  return (
    <>
      <PageHeader title={t.accounts.title} description={t.accounts.description}
        actions={<ButtonLink to="/providers" icon={<Cpu />}>{t.nav.items.providers}</ButtonLink>} />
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
          <div className="stack account-list">
            {list.map((a) => (
              <div key={a.slug} className="account-group">
                <AccountCard account={a} />
                <DestinationResults account={a} selection={preview} select={select}
                  profile={control.isError ? undefined : control.data?.items.get(a.slug)} />
              </div>
            ))}
          </div>
        )}
      </QueryView>
      <details id="setup" className="studio-setup-guide" open={hash === "#setup" || accounts.isSuccess && accounts.data.length === 0 ? true : undefined}>
        <summary ref={setup}>{lang === "ru" ? "Как добавить аккаунт" : "How to add an account"}</summary>
        <ol>
          <li>{lang === "ru" ? "Возьмите один из файлов в" : "Use an existing profile in"} {code("configs/accounts/")}
            {" "}{lang === "ru" ? "как шаблон для нового канала." : "as the template for the new channel."}</li>
          <li>{lang === "ru" ? "Сохраните профиль с новым slug и выполните" : "Save the profile with a new slug and run"} {code(".\\factory.cmd db seed")}.</li>
          <li>{lang === "ru" ? "Обновите страницу. Подключения площадок находятся в настройках аккаунта." : "Refresh the page. Destination connections are under the new account’s settings."}</li>
        </ol>
      </details>
    </>
  );
}
