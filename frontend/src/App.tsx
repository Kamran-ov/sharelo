import { Navigate, Route, Routes } from "react-router-dom";

import { RequireAccess } from "./auth";
import InstallHint from "./components/InstallHint";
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

export default function App() {
  return (
    <div className="mx-auto min-h-dvh w-full max-w-[480px] bg-ground text-ink">
      <InstallHint />
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/join/:token" element={<Join />} />
        <Route path="/forgot" element={<ForgotPassword />} />
        <Route path="/reset/:uid/:token" element={<ResetPassword />} />
        <Route path="/verify/:token" element={<VerifyEmail />} />
        <Route path="/confirm-email/:token" element={<ConfirmEmail />} />
        <Route element={<RequireAccess />}>
          <Route path="/groups" element={<Groups />} />
          <Route path="/account" element={<Account />} />
          <Route path="/import/splitwise" element={<SplitwiseApiImport />} />
          <Route path="/g/:id" element={<GroupShell />}>
            <Route index element={<Navigate to="expenses" replace />} />
            <Route path="expenses" element={<Expenses />} />
            <Route path="bank-import" element={<BankImport />} />
            <Route path="balances" element={<Balances />} />
            <Route path="insights" element={<Insights />} />
            <Route path="insights/category/:cat" element={<InsightsCategory />} />
            <Route path="insights/trip/:trip" element={<InsightsTrip />} />
            <Route path="recurring" element={<Recurring />} />
            <Route path="settings" element={<Settings />} />
            <Route path="splitwise-import" element={<SplitwiseImport />} />
          </Route>
        </Route>
        <Route path="*" element={<Navigate to="/groups" replace />} />
      </Routes>
    </div>
  );
}
