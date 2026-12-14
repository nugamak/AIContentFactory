import { wanDimensions, type WanProfile } from "./wanProfile";
import { useQuery } from "@tanstack/react-query";
import { CalendarDays, Clapperboard, Compass, Radio } from "lucide-react";
import { api } from "../api/client";
import { PageHeader } from "../components/PageHeader";
import { ButtonLink, Card } from "../components/primitives";
import { ErrorState } from "../components/states";
import { useI18n } from "../i18n";
import { accountPath, useCurrentAccount } from "../layout/AccountContext";

type Snapshot = {
  active: boolean;
  timezone: string;
  session: { workers: string[]; paused: boolean; cycle: boolean; simulation: boolean; discovery: boolean };
  searches: { name: string; time: string }[];
  daily: null | { enabled: boolean; automatic: boolean; timezone: string; time: string;
    wan_profile?: WanProfile | null; plan_version: number; next: string | null };
  review: { count: number; run: string | null; item: string | null };
  social: { destinations: number; waiting: number; next: string | null; confirmed: number };
  attention: { id: string; state: string; stage: string }[];
};

export default function Autopilot() {
  const { slug, account } = useCurrentAccount();
  const { lang, locale } = useI18n();
  const t = (ru: string, en: string) => lang === "ru" ? ru : en;
  const query = useQuery({ queryKey: ["autopilot", slug], enabled: Boolean(slug), refetchInterval: 10000,
    queryFn: ({ signal }) => api<Snapshot>("/api/accounts/" + encodeURIComponent(slug!) + "/social/autopilot",
      "GET", undefined, { signal }) });
  if (!slug) return null;
  const data = query.data;
  const queue = "/queue?account=" + encodeURIComponent(slug);
  const title = <PageHeader eyebrow={account?.name} title={t("Автопилот", "Autopilot")}
    actions={<ButtonLink to={queue}>{t("Очередь аккаунта", "Account queue")}</ButtonLink>}
    description={t("Расписания этого аккаунта и доступные этапы текущего запуска.",
      "This account’s schedules and the stages enabled for this session.")} />;
  if (query.isError) return <>{title}<ErrorState error={query.error} onRetry={() => void query.refetch()} /></>;
  if (!data) return <>{title}<p role="status">{t("Проверяем расписания…", "Checking schedules…")}</p></>;
  const { session, daily, review, social } = data;
  const format = (iso: string) => new Intl.DateTimeFormat(locale, {
    timeZone: data.timezone, day: "numeric", month: "short", hour: "2-digit", minute: "2-digit",
  }).format(new Date(iso));
  const mode = (enabled: boolean) => enabled ? t("Включено на сеанс", "Enabled this session")
    : t("Выключено в сеансе", "Off this session");
  const clip = review.run && review.item ? "?run=" + encodeURIComponent(review.run) +
    "&clip=" + encodeURIComponent(review.item) : "";
  return <div className="stack" style={{ overflowWrap: "anywhere" }}>
    {title}
    <Card title={t("Сеанс Factory", "Factory session")}>
      <div className="stack-sm">
        {session.paused && <strong role="status">{t("Общая пауза. Новые задания не запускаются.",
          "Factory paused. No new jobs will start.")}</strong>}
        {!data.active && <strong role="status">{t("Аккаунт неактивен.", "Account inactive.")}</strong>}
        <p>{t("Часовой пояс", "Time zone")} · {data.timezone}</p>
        <p>{t("Исполнители с недавним сигналом", "Recent worker heartbeats")} · {session.workers.join(", ") || "—"}</p>
        <p>{t("В Factory.exe выберите «Автопилот на один запуск», отметьте этапы и оставьте студию открытой. Выбор действует для всех аккаунтов. Ярлык запускает только CPU.",
          "In Factory.exe choose the one-session autopilot, select stages and keep the studio open. This applies to all accounts. The shortcut starts CPU only.")}</p>
      </div>
    </Card>
    <div style={{ display: "grid", gap: 16, gridTemplateColumns: "repeat(auto-fit,minmax(min(100%, 22rem),1fr))" }}>
      <Card title={t("Поиск и нарезка", "Search and clips")} icon={<Compass size={18}/>}
        footer={<ButtonLink to={accountPath(slug,"discovery")}>{t("Профили поиска", "Search profiles")}</ButtonLink>}>
        <div className="stack-sm">
          <strong>{mode(session.discovery)}</strong>
          {data.searches.map((row,i) => <p key={i}>{row.time} · {row.name}</p>)}
          {!data.searches.length && <p>{t("Нет ежедневного поиска для нарезки.", "No daily clip searches.")}</p>}
          <p>{t("Для автоматической нарезки нужны разрешение на конкретный оригинал и модель small.",
            "Automatic clipping requires an exact original grant and the small speech model.")}</p>
        </div>
      </Card>
      <Card title={t("Ежедневные выпуски", "Daily episodes")} icon={<CalendarDays size={18}/>}
        footer={<ButtonLink to={accountPath(slug,"daily")}>{t("Расписание Daily", "Daily schedule")}</ButtonLink>}>
        <div className="stack-sm">
          <strong>{t("Локальная GPU", "Local GPU cycle")} · {mode(session.cycle)}</strong>
          {daily ? <>
            <p>{daily.enabled ? daily.time + " · " + daily.timezone : t("Расписание на паузе", "Schedule paused")}
              {" · v"}{daily.plan_version}</p>
            <p>{daily.automatic ? t("Автоматическое производство", "Automatic production") + " · Wan " + wanDimensions(daily.wan_profile) :
              t("Только задание и превью", "Assignment and preview only")}</p>
            {daily.next && <p>{t("Назначено", "Scheduled")} · {format(daily.next)}</p>}
          </> : <p>{t("Расписание не задано.", "No schedule saved.")}</p>}
        </div>
      </Card>
      <Card title={t("Проверка", "Review")} icon={<Clapperboard size={18}/>}
        footer={<ButtonLink to={accountPath(slug,"review") + clip}>{clip ? t("Открыть последний клип", "Open latest clip") :
          t("Открыть Review", "Open Review")}</ButtonLink>}>
        <strong>{t("Без решения", "Awaiting decision")} · {review.count}</strong>
        <p>{t("Проверьте точную версию мастера. Автопилот не принимает решений за вас.",
          "Inspect the exact master version. Autopilot never approves on your behalf.")}</p>
      </Card>
      <Card title={t("Тестовая отправка", "Simulated delivery")} icon={<Radio size={18}/>}
        footer={<ButtonLink to={accountPath(slug,"social")}>{t("Календарь отправок", "Delivery calendar")}</ButtonLink>}>
        <div className="stack-sm">
          <strong>{mode(session.simulation)}</strong>
          <p>{t("Тестовые назначения", "Test destinations")} · {social.destinations}</p>
          <p>{t("В очереди", "Queued")} · {social.waiting}
            {social.next && " · " + format(social.next)}</p>
          <p>{t("Локальные квитанции", "Local receipts")} · {social.confirmed}</p>
          <p>{t("Только запланированные имитации. В соцсети ничего не отправляется.",
            "Scheduled simulations only. No post is sent to a social network.")}</p>
        </div>
      </Card>
    </div>
    {data.attention.length > 0 && <Card title={t("Требуют внимания", "Needs attention")}>
      <div className="stack">{data.attention.map(row => <div key={row.id} className="row wrap">
        <strong>{row.stage}</strong><span>{row.state}</span>
        <ButtonLink size="sm" to={queue + "&job=" + encodeURIComponent(row.id)}>
          {t("Детали задания", "Job details")}</ButtonLink>
      </div>)}</div>
    </Card>}
  </div>;
}
