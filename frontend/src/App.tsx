import { Link, Route, Routes } from "react-router";

import { useAccount } from "./account";

import AccountMenu from "./components/AccountMenu";
import FeedbackButton from "./components/FeedbackButton";
import { AgreementGate } from "./components/legal/AgreementScreen";
import PersonalInfoDialog from "./components/PersonalInfoDialog";
import SignedOutBanner from "./components/SignedOutBanner";
import UpdatingBanner from "./components/UpdatingBanner";
import ThemeSwitch from "./components/ThemeSwitch";
import CurriculumPage from "./pages/CurriculumPage";
import AccountPage from "./pages/AccountPage";
import DevSettingsPage from "./pages/DevSettingsPage";
import AdminPage from "./pages/AdminPage";
import CoursesPage from "./pages/CoursesPage";
import HomePage from "./pages/HomePage";
import JoinPage from "./pages/JoinPage";
import { LegalDocumentPage, LegalIndexPage } from "./pages/LegalPage";
import VerifyEmailPage from "./pages/VerifyEmailPage";
import { useActivityHeartbeat } from "./hooks/useActivityHeartbeat";

export default function App() {
  const me = useAccount().me;
  // Minutes of use, once there's a learner who has agreed to the terms (D70).
  useActivityHeartbeat(!!me?.saved && me.may_use && me.agreements_needed.length === 0);
  return (
    <div className="app">
      <header className="app-header">
        <Link to="/" className="brand">
          {import.meta.env.VITE_APP_NAME}
        </Link>
        <AccountMenu />
      </header>
      <UpdatingBanner />
      <SignedOutBanner />
      <main className="app-main">
        <AgreementGate>
          <Routes>
            <Route path="/" element={<HomePage />} />
            <Route path="/learn/:id" element={<CurriculumPage />} />
            <Route path="/verify-email" element={<VerifyEmailPage />} />
            <Route path="/join" element={<JoinPage />} />
            <Route path="/admin" element={<AdminPage />} />
            <Route path="/courses" element={<CoursesPage />} />
            <Route path="/account" element={<AccountPage />} />
            <Route path="/dev-settings" element={<DevSettingsPage />} />
            <Route path="/legal" element={<LegalIndexPage />} />
            <Route path="/legal/:kind" element={<LegalDocumentPage />} />
            {/* The sign-in provider returns here; the account layer finishes and moves on. */}
            <Route path="/auth/callback" element={<p className="muted">Signing you in…</p>} />
            <Route path="*" element={<p>Page not found.</p>} />
          </Routes>
        </AgreementGate>
      </main>
      <footer className="app-footer small">
        <Link to="/legal/terms">Terms</Link>
        <Link to="/legal/privacy">Privacy</Link>
      </footer>
      <ThemeSwitch />
      <FeedbackButton />
      <PersonalInfoDialog />
    </div>
  );
}
