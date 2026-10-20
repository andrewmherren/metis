import { useState } from "react";

import { useAccount } from "../account";
import EngagementPanel from "../components/admin/EngagementPanel";
import FeaturesPanel from "../components/admin/FeaturesPanel";
import FeedbackReview from "../components/admin/FeedbackReview";
import GroupsPanel from "../components/admin/GroupsPanel";
import InvitesPanel from "../components/admin/InvitesPanel";
import ModelKeysPanel from "../components/admin/ModelKeysPanel";
import SettingsPanel from "../components/admin/SettingsPanel";
import UsagePanel from "../components/admin/UsagePanel";
import UsersPanel from "../components/admin/UsersPanel";
import "../styles/admin.css";

const TABS = {
  feedback: "Feedback",
  invites: "Invites",
  users: "Users",
  groups: "Groups",
  features: "Features",
  engagement: "Engagement",
  usage: "Usage and cost",
  settings: "Settings",
  keys: "Model keys",
} as const;
type Tab = keyof typeof TABS;

/** The admin dashboard (TECH_SPEC D38). The API checks admin rights; this only hides it. */
export default function AdminPage() {
  const account = useAccount();
  const [tab, setTab] = useState<Tab>("feedback");
  if (!account.me) return <p className="muted">Loading…</p>;
  if (!account.me.is_admin) return <p className="card">This page is for admins.</p>;

  return (
    <div className="admin">
      <h1>Admin</h1>
      <div className="mode-switch admin-tabs" role="tablist" aria-label="Admin sections">
        {(Object.keys(TABS) as Tab[]).map((key) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={tab === key}
            className={tab === key ? "active" : ""}
            onClick={() => setTab(key)}
          >
            {TABS[key]}
          </button>
        ))}
      </div>
      {tab === "feedback" && <FeedbackReview />}
      {tab === "invites" && <InvitesPanel />}
      {tab === "users" && <UsersPanel />}
      {tab === "groups" && <GroupsPanel />}
      {tab === "features" && <FeaturesPanel />}
      {tab === "engagement" && <EngagementPanel />}
      {tab === "usage" && <UsagePanel />}
      {tab === "settings" && <SettingsPanel />}
      {tab === "keys" && <ModelKeysPanel />}
    </div>
  );
}
