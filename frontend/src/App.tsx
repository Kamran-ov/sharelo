import type { ReactNode } from "react";
import { Navigate, Outlet, Route, Routes, useOutletContext } from "react-router-dom";

import type { GroupDetail } from "./api";
import { RequireAccess, useMe } from "./auth";
import { DemoBar, DemoEnded, NoImportInDemo, useDemoEnded } from "./components/Demo";
import InstallHint from "./components/InstallHint";
import { ConnectionWatch, LastKnown, OfflineBar, OnlineOnly } from "./components/Offline";
import { PayQuestions } from "./components/PayQuestion";
import { UploadNotices } from "./components/Receipts";
import MealsPage from "./components/Meals";
import PantryPage from "./components/Pantry";
import ShoppingPage from "./components/ShoppingList";
import DesktopGroupFrame from "./desktop/DesktopGroupFrame";
import DesktopShell from "./desktop/DesktopShell";
import DesktopBalances from "./desktop/screens/DesktopBalances";
import DesktopBankImport from "./desktop/screens/DesktopBankImport";
import DesktopExpenses from "./desktop/screens/DesktopExpenses";
import DesktopRecurring from "./desktop/screens/DesktopRecurring";
import DesktopInsights from "./desktop/screens/DesktopInsights";
import DesktopYearReview from "./desktop/screens/DesktopYearReview";
import DesktopTripCompare from "./desktop/screens/DesktopTripCompare";
import DesktopTripSummary from "./desktop/screens/DesktopTripSummary";
import AuthFrame from "./desktop/AuthFrame";
import { CategoryDrillDownRedirect, TripDrillDownRedirect } from "./desktop/insights/DrillDownRedirect";
import DesktopGroups from "./desktop/screens/DesktopGroups";
import DesktopSettings, { DesktopAccount } from "./desktop/screens/DesktopSettings";
import { useIsDesktop } from "./desktop/useIsDesktop";
import { inDemo } from "./lib/demo";
import Account from "./pages/Account";
import AddShortcut from "./pages/AddShortcut";
import AppSettings from "./pages/AppSettings";
import BankFormatEditPage from "./pages/BankFormatEditPage";
import BankFormatsSettings from "./pages/BankFormatsSettings";
import BankImport from "./pages/BankImport";
import CategorySettings from "./pages/CategorySettings";
import Balances from "./pages/Balances";
import ConfirmEmail from "./pages/ConfirmEmail";
import Expenses from "./pages/Expenses";
import FinishSignUp from "./pages/FinishSignUp";
import ForgotPassword from "./pages/ForgotPassword";
import GroupShell from "./pages/GroupShell";
import Groups from "./pages/Groups";
import ImportPage, { LegacyImportRedirect } from "./pages/ImportPage";
import Insights from "./pages/Insights";
import InsightsCategory from "./pages/InsightsCategory";
import InsightsTrip from "./pages/InsightsTrip";
import Join from "./pages/Join";
import Legal from "./pages/Legal";
import Login from "./pages/Login";
import Recurring from "./pages/Recurring";
import ResetPassword from "./pages/ResetPassword";
import Settings from "./pages/Settings";
import TripCompare from "./pages/TripCompare";
import TripSummary from "./pages/TripSummary";
import VerifyEmail from "./pages/VerifyEmail";
import YearReview from "./pages/YearReview";

// Ticket 052: one route tree for both layouts, so crossing 1024 px keeps the page (the URL);
// only the frame changes. The phone markup is exactly what it was before 052. From 053 a route
// may pick a desktop screen (`desktop/screens/`); the phone element stays the phone page. From 055
// every route has one: `desktop/routeList.ts` lists them all and a guard keeps it complete.
const PHONE_ROOT = "mx-auto min-h-dvh w-full max-w-[480px] bg-ground text-ink";
const DESKTOP_ROOT = "min-h-dvh w-full bg-ground text-ink";

/** 073: every Insights page says how old its figures are and what is not in them. The main group's page can show Home, so there
 *  the waiting expenses of all groups count. */
function WithInsightsNote({ children }: { children: ReactNode }) {
  const group = useOutletContext<GroupDetail>();
  const main = useMe().data?.profile?.main_group_id === group.id;
  return (
    <>
      <LastKnown className="px-6 pb-2" groupId={main ? null : group.id} reads={[`/groups/${group.id}/analytics/`, "/home/analytics/"]} />
      {children}
    </>
  );
}

export default function App() {
  const desktop = useIsDesktop();
  const demo = inDemo();
  if (useDemoEnded()) return <DemoEnded />;
  return (
    <div className={desktop ? DESKTOP_ROOT : PHONE_ROOT} data-layout={desktop ? "desktop" : "phone"}>
      {demo ? <DemoBar /> : <InstallHint />}
      <UploadNotices />
      <ConnectionWatch />
      <PayQuestions />
      <OfflineBar />
      <Routes>
        {/* 085: a demo has nobody to sign in; these addresses of a demo lead to its groups. */}
        <Route element={demo ? <Navigate to="/groups" replace /> : desktop ? <AuthFrame /> : <Outlet />}>
          <Route path="/login" element={<Login />} />
          <Route path="/join/:token" element={<Join />} />
          <Route path="/forgot" element={<ForgotPassword />} />
          <Route path="/reset/:uid/:token" element={<ResetPassword />} />
          <Route path="/verify/:token" element={<VerifyEmail />} />
          <Route path="/confirm-email/:token" element={<ConfirmEmail />} />
          <Route path="/sign-up/:token" element={<FinishSignUp />} />
        </Route>
        <Route path="/privacy" element={<Legal page="privacy" />} />
        <Route path="/terms" element={<Legal page="terms" />} />
        <Route element={<RequireAccess />}>
          <Route path="/add" element={<AddShortcut />} />
          <Route element={desktop ? <DesktopShell /> : <Outlet />}>
            <Route path="/groups" element={desktop ? <DesktopGroups /> : <Groups />} />
            <Route path="/trips" element={desktop ? <DesktopTripCompare /> : <TripCompare />} />
            <Route path="/account" element={desktop ? <Navigate to="/settings?section=account" replace /> : <Account />} />
            <Route path="/settings" element={desktop ? <DesktopAccount /> : <AppSettings />} />
            <Route path="/settings/categories" element={desktop ? <Navigate to="/settings?section=categories" replace /> : <CategorySettings />} />
            <Route path="/settings/bank-formats" element={desktop ? <Navigate to="/settings?section=bank-formats" replace /> : <BankFormatsSettings />} />
            <Route path="/settings/bank-formats/new" element={demo ? <NoImportInDemo /> : <BankFormatEditPage />} />
            <Route path="/settings/bank-formats/:fid" element={demo ? <NoImportInDemo /> : <BankFormatEditPage />} />
            <Route path="/import" element={demo ? <NoImportInDemo /> : <OnlineOnly what="Importing"><ImportPage desktop={desktop} /></OnlineOnly>} />
            <Route path="/import/splitwise" element={<LegacyImportRedirect kind="splitwise-api" />} />
            <Route path="/g/:id" element={desktop ? <DesktopGroupFrame /> : <GroupShell />}>
              <Route index element={<Navigate to="expenses" replace />} />
              <Route path="expenses" element={desktop ? <DesktopExpenses /> : <Expenses />} />
              <Route path="shopping" element={<ShoppingPage />} />
              <Route path="pantry" element={<PantryPage />} />
              <Route path="meals" element={<MealsPage />} />
              <Route path="bank-import" element={demo ? <NoImportInDemo /> : <OnlineOnly what="Importing">{desktop ? <DesktopBankImport /> : <BankImport />}</OnlineOnly>} />
              <Route path="balances" element={desktop ? <DesktopBalances /> : <Balances />} />
              <Route path="insights" element={<WithInsightsNote>{desktop ? <DesktopInsights /> : <Insights />}</WithInsightsNote>} />
              <Route path="insights/year" element={<WithInsightsNote>{desktop ? <DesktopYearReview /> : <YearReview />}</WithInsightsNote>} />
              <Route path="insights/category/:cat" element={desktop ? <CategoryDrillDownRedirect /> : <WithInsightsNote><InsightsCategory /></WithInsightsNote>} />
              <Route path="insights/trip/:trip" element={desktop ? <TripDrillDownRedirect /> : <WithInsightsNote><InsightsTrip /></WithInsightsNote>} />
              <Route path="trip" element={desktop ? <DesktopTripSummary /> : <TripSummary />} />
              <Route path="recurring" element={desktop ? <DesktopRecurring /> : <Recurring />} />
              <Route path="settings" element={desktop ? <DesktopSettings /> : <Settings />} />
              <Route path="splitwise-import" element={<LegacyImportRedirect kind="splitwise-csv" />} />
            </Route>
          </Route>
        </Route>
        <Route path="*" element={<Navigate to="/groups" replace />} />
      </Routes>
    </div>
  );
}
