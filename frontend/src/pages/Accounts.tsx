import { useLocation } from "react-router-dom";
import { useControl } from "../layout/control";
import { useEffect, useRef, useState } from "react";
import { DestinationResults, type PreviewSelection } from "../components/DestinationResults";
import { Cpu, Users } from "lucide-react";
import { useAccounts } from "../api/hooks";
import { AccountCard } from "../components/AccountCard";
import { PageHeader } from "../components/PageHeader";
import { ButtonLink, Card, SkeletonRows } from "../components/primitives";
import { EmptyState, QueryView } from "../components/states";
import { useI18n } from "../i18n";

export function Accounts() {
  const { t, lang } = useI18n();
  const accounts = useAccounts();
  const ru = lang === "ru";
  const active = accounts.isSuccess && accounts.data.some(a => a.status === "ACTIVE");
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
            {t.accounts.noneText}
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
        <div className="stack-sm">
          <p>{ru
            ? "При первом запуске с пустой базой Factory.exe создаёт Food и Gaming. Добавить новый аккаунт в приложении пока нельзя. Не меняйте файлы в папке программы."
            : "On first launch with an empty database, Factory.exe creates Food and Gaming. You can’t add an account in the app yet. Leave the program files unchanged."}</p>
          {active ? <>
            <p>{ru
              ? "Для пробного видео выберите Muse или «Мой сервер», затем активный аккаунт. В режиме MOCK модель не запускается."
              : "For a test video, choose Muse or My server and an active account. MOCK mode does not run a model."}</p>
            <div><ButtonLink to="/providers" icon={<Cpu />}>{t.nav.items.providers}</ButtonLink></div>
          </> : accounts.isSuccess && accounts.data.length > 0 &&
            <p>{ru ? "Для проверки видео возобновите один из аккаунтов выше." : "Resume one of the accounts above to test video."}</p>}
          <details>
            <summary>{ru ? "Добавление из исходников" : "Add an account from a source checkout"}</summary>
            <ol>
              <li>{ru ? "В репозитории скопируйте профиль из" : "In the repository, copy a profile from"} {code("configs/accounts/")}
                {ru ? " в новый TOML-файл в той же папке." : " to a new TOML file in the same folder."}</li>
              <li>{ru ? "Укажите новый slug и выполните в корне репозитория" : "Set a unique slug and run this in the repository root"} {code(".\\factory.cmd db seed")}.</li>
              <li>{ru ? "Обновите страницу. Площадки подключаются на вкладке аккаунта" : "Refresh the page. Connect destinations in the account tab"} «{t.account.tabs.platforms}».</li>
            </ol>
          </details>
        </div>
      </details>
    </>
  );
}
