import { Navigate, Outlet, Route, Routes } from "react-router-dom";

import { RequireAccess } from "./auth";
import InstallHint from "./components/InstallHint";
import DesktopGroupFrame from "./desktop/DesktopGroupFrame";
import DesktopShell from "./desktop/DesktopShell";
import DesktopBalances from "./desktop/screens/DesktopBalances";
import DesktopBankImport from "./desktop/screens/DesktopBankImport";
import DesktopExpenses from "./desktop/screens/DesktopExpenses";
import DesktopRecurring from "./desktop/screens/DesktopRecurring";
import DesktopSplitwiseApiImport from "./desktop/screens/DesktopSplitwiseApiImport";
import DesktopSplitwiseImport from "./desktop/screens/DesktopSplitwiseImport";
import DesktopInsights from "./desktop/screens/DesktopInsights";
import AuthFrame from "./desktop/AuthFrame";
import { CategoryDrillDownRedirect, TripDrillDownRedirect } from "./desktop/insights/DrillDownRedirect";
import DesktopGroups from "./desktop/screens/DesktopGroups";
import DesktopSettings, { DesktopAccount } from "./desktop/screens/DesktopSettings";
import { useIsDesktop } from "./desktop/useIsDesktop";
import Account from "./pages/Account";
import BankImport from "./pages/BankImport";
import Balances from "./pages/Balances";
import ConfirmEmail from "./pages/ConfirmEmail";
import Expenses from "./pages/Expenses";
import ForgotPassword from "./pages/ForgotPassword";
import GroupShell from "./pages/GroupShell";
import Groups from "./pages/Groups";
import Insights from "./pages/Insights";
import InsightsCategory from "./pages/InsightsCategory";
import InsightsTrip from "./pages/InsightsTrip";
import Join from "./pages/Join";
import Login from "./pages/Login";
import Recurring from "./pages/Recurring";
import ResetPassword from "./pages/ResetPassword";
import Settings from "./pages/Settings";
import SplitwiseApiImport from "./pages/SplitwiseApiImport";
import SplitwiseImport from "./pages/SplitwiseImport";
import VerifyEmail from "./pages/VerifyEmail";

// Ticket 052: one route tree for both layouts, so crossing 1024 px keeps the page (the URL);
// only the frame changes. The phone markup is exactly what it was before 052. From 053 a route
// may pick a desktop screen (`desktop/screens/`); the phone element stays the phone page. From 055
// every route has one: `desktop/routeList.ts` lists them all and a guard keeps it complete.
const PHONE_ROOT = "mx-auto min-h-dvh w-full max-w-[480px] bg-ground text-ink";
const DESKTOP_ROOT = "min-h-dvh w-full bg-ground text-ink";

export default function App() {
  const desktop = useIsDesktop();
  return (
    <div className={desktop ? DESKTOP_ROOT : PHONE_ROOT} data-layout={desktop ? "desktop" : "phone"}>
      <InstallHint />
      <Routes>
        <Route element={desktop ? <AuthFrame /> : <Outlet />}>
          <Route path="/login" element={<Login />} />
          <Route path="/join/:token" element={<Join />} />
          <Route path="/forgot" element={<ForgotPassword />} />
          <Route path="/reset/:uid/:token" element={<ResetPassword />} />
          <Route path="/verify/:token" element={<VerifyEmail />} />
          <Route path="/confirm-email/:token" element={<ConfirmEmail />} />
        </Route>
        <Route element={<RequireAccess />}>
          <Route element={desktop ? <DesktopShell /> : <Outlet />}>
            <Route path="/groups" element={desktop ? <DesktopGroups /> : <Groups />} />
            <Route path="/account" element={desktop ? <DesktopAccount /> : <Account />} />
            <Route path="/import/splitwise" element={desktop ? <DesktopSplitwiseApiImport /> : <SplitwiseApiImport />} />
            <Route path="/g/:id" element={desktop ? <DesktopGroupFrame /> : <GroupShell />}>
              <Route index element={<Navigate to="expenses" replace />} />
              <Route path="expenses" element={desktop ? <DesktopExpenses /> : <Expenses />} />
              <Route path="bank-import" element={desktop ? <DesktopBankImport /> : <BankImport />} />
              <Route path="balances" element={desktop ? <DesktopBalances /> : <Balances />} />
              <Route path="insights" element={desktop ? <DesktopInsights /> : <Insights />} />
              <Route path="insights/category/:cat" element={desktop ? <CategoryDrillDownRedirect /> : <InsightsCategory />} />
              <Route path="insights/trip/:trip" element={desktop ? <TripDrillDownRedirect /> : <InsightsTrip />} />
              <Route path="recurring" element={desktop ? <DesktopRecurring /> : <Recurring />} />
              <Route path="settings" element={desktop ? <DesktopSettings /> : <Settings />} />
              <Route path="splitwise-import" element={desktop ? <DesktopSplitwiseImport /> : <SplitwiseImport />} />
            </Route>
          </Route>
        </Route>
        <Route path="*" element={<Navigate to="/groups" replace />} />
      </Routes>
    </div>
  );
}
