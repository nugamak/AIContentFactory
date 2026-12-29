import { ArrowLeft, Users } from "lucide-react";
import { Navigate, Outlet, Route, Routes, useParams, useSearchParams } from "react-router-dom";
import { ApiError } from "./api/client";
import { useAccounts } from "./api/hooks";
import { PageHeader } from "./components/PageHeader";
import { ButtonLink, Card, SkeletonRows } from "./components/primitives";
import { EmptyState, ErrorState } from "./components/states";
import { useI18n } from "./i18n";
import { AppShell } from "./layout/AppShell";
import { AccountNavigation } from "./layout/AccountNavigation";
import { accountPath, useCurrentAccount } from "./layout/AccountContext";
import { UPCOMING } from "./layout/nav";
import { AccountDetail } from "./pages/AccountDetail";
import { Accounts } from "./pages/Accounts";
import { lazy, Suspense } from "react";
import { Branding } from "./pages/Branding";
import { ComingSoonPage } from "./pages/ComingSoonPage";
import { Connections } from "./pages/Connections";
import { ContentInspector } from "./pages/ContentInspector";
import { ContentLibrary } from "./pages/ContentLibrary";
import { Costs } from "./pages/Costs";
import { Dashboard } from "./pages/Dashboard";
import { Discovery } from "./pages/Discovery";
import { Logs } from "./pages/Logs";
import { NotFound } from "./pages/NotFound";
import { Providers } from "./pages/Providers";
import { Review } from "./pages/Review";
import { Queue } from "./pages/Queue";
import { Security } from "./pages/Security";
import { SettingsPage } from "./pages/Settings";
import { Workers } from "./pages/Workers";

const WorkflowStudio = lazy(() => import("./workflow/Live"));
const Access = lazy(() => import("./workspace/Access"));
const Workspace = lazy(() => import("./workspace/Workspace"));
const CreativeLibrary = lazy(() => import("./creative/CreativeLibrary").then(m => ({default: m.CreativeLibrary})));
const AvatarStudio = lazy(() => import("./pages/AvatarStudio"));
const SocialBatch = lazy(() => import("./pages/SocialBatch"));
const Autopilot = lazy(() => import("./pages/Autopilot"));
const SocialHub = lazy(() => import("./pages/SocialHub").then(m=>({default:m.SocialHub})));
const DailyProduction = lazy(() => import("./pages/SocialHub").then(m => ({ default: m.DailyProduction })));

/**
 * Every /a/<slug>/ page: the account must be one the factory lists, so an
 * unknown slug gets one clear answer instead of each page guessing.
 */
function AccountScope() {
  const { t, f, lang } = useI18n();
  const { slug, account } = useCurrentAccount();
  const accounts = useAccounts();
  if (accounts.isPending) return <Card><SkeletonRows rows={6} /></Card>;
  if (accounts.isError && accounts.error instanceof ApiError && [401, 403].includes(accounts.error.status)) {
    // Account lookup failed before the route was authorized. Do not echo server details.
    const hint = lang === "ru" ? "Список аккаунтов недоступен. Проверьте права доступа."
      : "Account list unavailable. Check your access.";
    return <ErrorState error={new ApiError(accounts.error.status, hint)}
      onRetry={() => void accounts.refetch({ cancelRefetch: false })} />;
  }
  if (accounts.isError) return <ErrorState error={accounts.error} onRetry={() => void accounts.refetch()} />;
  if (!account) {
    return (
      <>
        <PageHeader title={t.notFound.title} />
        <EmptyState icon={<Users />} title={f(t.account.unknown, { slug: slug ?? "" })} action={<ButtonLink to="/accounts" icon={<ArrowLeft />}>{t.nav.items.accounts}</ButtonLink>}>
          {t.account.unknownText}
        </EmptyState>
      </>
    );
  }
  return (
    <>
      <AccountNavigation key={account.id} account={account} />
      <Outlet />
    </>
  );
}

/** An old link to an account section: send it to the same section under /a/<slug>/. */
function OldAccountLink({ section }: { section?: string }) {
  const { slug = "", tab, id } = useParams();
  const [params] = useSearchParams();
  const { target } = useCurrentAccount();
  const accounts = useAccounts();
  const account = slug || params.get("account") || target;
  if (!account) return accounts.isPending ? <Card><SkeletonRows rows={6} /></Card> : <Navigate to="/accounts" replace />;
  const sub = section ?? tab ?? "overview";
  return <Navigate to={`${accountPath(account, sub)}${id ? `/${id}` : ""}`} replace />;
}

export function App() {
  return (
    <Routes>
      <Route path="workflow-studio" element={<OldAccountLink section="workflow-studio" />} />
      <Route element={<AccountScope />}>
        <Route path="a/:slug/workflow-studio" element={<Suspense fallback={<SkeletonRows rows={3} />}><WorkflowStudio /></Suspense>} />
      </Route>
      <Route element={<AppShell />}>
        {/* whole factory */}
        <Route index element={<Dashboard />} />
        <Route path="accounts" element={<Accounts />} />
        <Route path="queue" element={<Queue />} />
        <Route path="providers" element={<Providers />} />
        <Route path="connections" element={<Connections />} />
        <Route path="connections/batch" element={<Suspense fallback={<SkeletonRows rows={2} />}><SocialBatch /></Suspense>} />
        <Route path="workers" element={<Workers />} />
        <Route path="access" element={<Suspense fallback={<SkeletonRows rows={3} />}><Access /></Suspense>} />
        <Route path="costs" element={<Costs />} />
        <Route path="logs" element={<Logs />} />
        <Route path="security" element={<Security />} />
        <Route path="settings" element={<SettingsPage />} />

        {/* one account */}
        <Route path="a/:slug" element={<AccountScope />}>
          <Route index element={<Navigate to="overview" replace />} />
          <Route path="discovery" element={<Discovery />} />
          <Route path="autopilot" element={<Suspense fallback={<SkeletonRows rows={3} />}><Autopilot /></Suspense>} />
          <Route path="workspace" element={<Suspense fallback={<SkeletonRows rows={3} />}><Workspace /></Suspense>} />
          <Route path="daily" element={<Suspense fallback={<SkeletonRows rows={3} />}><DailyProduction /></Suspense>} />
          <Route path="review" element={<Review />} />
          <Route path="social" element={<Suspense fallback={<SkeletonRows rows={3} />}><SocialHub /></Suspense>} />
          <Route path="content" element={<ContentLibrary />} />
          <Route path="avatar" element={<Suspense fallback={<SkeletonRows rows={3} />}><AvatarStudio /></Suspense>} />
          <Route path="creative-library" element={<Suspense fallback={<SkeletonRows rows={3} />}><CreativeLibrary /></Suspense>} />
          <Route path="content/:id" element={<ContentInspector />} />
          <Route path="branding" element={<Branding />} />
          {UPCOMING.map(({ to, key }) => (
            <Route key={to} path={to} element={<ComingSoonPage section={key} />} />
          ))}
          <Route path=":tab" element={<AccountDetail />} />
        </Route>

        {/* links from before the account URLs (Phase 4.2) */}
        <Route path="accounts/:slug" element={<OldAccountLink />} />
        <Route path="accounts/:slug/:tab" element={<OldAccountLink />} />
        <Route path="discovery" element={<OldAccountLink section="discovery" />} />
        <Route path="autopilot" element={<OldAccountLink section="autopilot" />} />
        <Route path="content" element={<OldAccountLink section="content" />} />
        <Route path="content/:id" element={<OldAccountLink section="content" />} />
        <Route path="branding" element={<OldAccountLink section="branding" />} />
        {UPCOMING.map(({ to }) => (
          <Route key={`old-${to}`} path={to} element={<OldAccountLink section={to} />} />
        ))}

        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
