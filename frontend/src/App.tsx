import { Route, Routes } from "react-router-dom";
import { AppShell } from "./layout/AppShell";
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

export function App() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<Dashboard />} />
        <Route path="accounts" element={<Accounts />} />
        <Route path="accounts/:slug" element={<AccountDetail />} />
        <Route path="accounts/:slug/:tab" element={<AccountDetail />} />
        <Route path="discovery" element={<Discovery />} />
        <Route path="content" element={<ContentLibrary />} />
        <Route path="content/:id" element={<ContentInspector />} />
        <Route path="queue" element={<Queue />} />
        <Route path="workers" element={<Workers />} />
        <Route path="branding" element={<Branding />} />
        <Route path="connections" element={<Connections />} />
        <Route path="providers" element={<Providers />} />
        <Route path="costs" element={<Costs />} />
        <Route path="logs" element={<Logs />} />
        <Route path="security" element={<Security />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="planner" element={<ComingSoonPage section="planner" />} />
        <Route path="autopilot" element={<ComingSoonPage section="autopilot" />} />
        <Route path="generators" element={<ComingSoonPage section="generators" />} />
        <Route path="analytics" element={<ComingSoonPage section="analytics" />} />
        <Route path="experiments" element={<ComingSoonPage section="experiments" />} />
        <Route path="learning" element={<ComingSoonPage section="learning" />} />
        <Route path="templates" element={<ComingSoonPage section="templates" />} />
        <Route path="community" element={<ComingSoonPage section="community" />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
