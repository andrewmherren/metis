import { Link, Route, Routes } from "react-router";

import AccountMenu from "./components/AccountMenu";
import FeedbackButton from "./components/FeedbackButton";
import PersonalInfoDialog from "./components/PersonalInfoDialog";
import UpdatingBanner from "./components/UpdatingBanner";
import ThemeSwitch from "./components/ThemeSwitch";
import CurriculumPage from "./pages/CurriculumPage";
import AccountPage from "./pages/AccountPage";
import DevSettingsPage from "./pages/DevSettingsPage";
import AdminPage from "./pages/AdminPage";
import CoursesPage from "./pages/CoursesPage";
import HomePage from "./pages/HomePage";
import VerifyEmailPage from "./pages/VerifyEmailPage";

export default function App() {
  return (
    <div className="app">
      <header className="app-header">
        <Link to="/" className="brand">
          {import.meta.env.VITE_APP_NAME}
        </Link>
        <AccountMenu />
      </header>
      <UpdatingBanner />
      <main className="app-main">
        <Routes>
          <Route path="/" element={<HomePage />} />
          <Route path="/learn/:id" element={<CurriculumPage />} />
          <Route path="/verify-email" element={<VerifyEmailPage />} />
          <Route path="/admin" element={<AdminPage />} />
          <Route path="/courses" element={<CoursesPage />} />
          <Route path="/account" element={<AccountPage />} />
          <Route path="/dev-settings" element={<DevSettingsPage />} />
          {/* The sign-in provider returns here; the account layer finishes and moves on. */}
          <Route path="/auth/callback" element={<p className="muted">Signing you in…</p>} />
          <Route path="*" element={<p>Page not found.</p>} />
        </Routes>
      </main>
      <ThemeSwitch />
      <FeedbackButton />
      <PersonalInfoDialog />
    </div>
  );
}
