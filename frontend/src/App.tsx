import { Navigate, Route, Routes, useParams, useSearchParams } from "react-router-dom";
import { useAccounts } from "./api/hooks";
import { AppShell } from "./layout/AppShell";
import { accountPath, useCurrentAccount } from "./layout/AccountContext";
import { UPCOMING } from "./layout/nav";
import { AccountDetail } from "./pages/AccountDetail";
import { Accounts } from "./pages/Accounts";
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
import { Queue } from "./pages/Queue";
import { Security } from "./pages/Security";
import { SettingsPage } from "./pages/Settings";
import { Workers } from "./pages/Workers";

/** An old link to an account section: send it to the same section under /a/<slug>/. */
function OldAccountLink({ section }: { section?: string }) {
  const { slug = "", tab, id } = useParams();
  const [params] = useSearchParams();
  const { target } = useCurrentAccount();
  const accounts = useAccounts();
  const account = slug || params.get("account") || target;
  if (!account) return accounts.isPending ? null : <Navigate to="/accounts" replace />;
  const sub = section ?? tab ?? "overview";
  return <Navigate to={`${accountPath(account, sub)}${id ? `/${id}` : ""}`} replace />;
}

export function App() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        {/* whole factory */}
        <Route index element={<Dashboard />} />
        <Route path="accounts" element={<Accounts />} />
        <Route path="queue" element={<Queue />} />
        <Route path="providers" element={<Providers />} />
        <Route path="connections" element={<Connections />} />
        <Route path="workers" element={<Workers />} />
        <Route path="costs" element={<Costs />} />
        <Route path="logs" element={<Logs />} />
        <Route path="security" element={<Security />} />
        <Route path="settings" element={<SettingsPage />} />

        {/* one account */}
        <Route path="a/:slug" element={<Navigate to="overview" replace />} />
        <Route path="a/:slug/discovery" element={<Discovery />} />
        <Route path="a/:slug/content" element={<ContentLibrary />} />
        <Route path="a/:slug/content/:id" element={<ContentInspector />} />
        <Route path="a/:slug/branding" element={<Branding />} />
        {UPCOMING.map(({ to, key }) => (
          <Route key={to} path={`a/:slug/${to}`} element={<ComingSoonPage section={key} />} />
        ))}
        <Route path="a/:slug/:tab" element={<AccountDetail />} />

        {/* links from before the account URLs (Phase 4.2) */}
        <Route path="accounts/:slug" element={<OldAccountLink />} />
        <Route path="accounts/:slug/:tab" element={<OldAccountLink />} />
        <Route path="discovery" element={<OldAccountLink section="discovery" />} />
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
