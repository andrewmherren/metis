import { type FormEvent, useCallback, useEffect, useState } from "react";

import { useAccount } from "../../account";
import { api, type AdminUser, type Group, type UserPage } from "../../api";
import MultiSelect from "./MultiSelect";
import { ago } from "../../lib/wording";

type Kind = "account" | "anonymous" | "all";

/** Users (TECH_SPEC D45): search among many, make or unmake admins, delete accounts. New
 * admins still need two-step sign-in before the admin tools open for them (review S18). */
export default function UsersPanel() {
  const account = useAccount();
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState("");
  const [kind, setKind] = useState<Kind>("account");
  const [adminsOnly, setAdminsOnly] = useState(false);
  const [page, setPage] = useState(1);
  const [result, setResult] = useState<UserPage | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [groups, setGroups] = useState<Group[]>([]);

  useEffect(() => {
    api.admin.groups().then(setGroups, () => setGroups([]));
  }, []);

  const load = useCallback(() => {
    api.admin
      .users({ query: search, kind, adminsOnly, page })
      .then(setResult, (e: Error) => setStatus(e.message));
  }, [search, kind, adminsOnly, page]);

  useEffect(load, [load]);

  function submit(event: FormEvent) {
    event.preventDefault();
    setPage(1);
    setSearch(query.trim());
  }

  async function act(run: () => Promise<unknown>, done: string): Promise<boolean> {
    try {
      await run();
      setStatus(done);
      load();
      return true;
    } catch (err) {
      setStatus((err as Error).message);
      return false;
    }
  }

  const pages = result ? Math.max(1, Math.ceil(result.total / result.page_size)) : 1;

  return (
    <section className="card">
      <form className="admin-toolbar" onSubmit={submit}>
        <input
          type="search"
          aria-label="Search by email or id"
          placeholder="Search by email or id"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <button type="submit">Search</button>
        <select
          aria-label="Which learners"
          value={kind}
          onChange={(e) => {
            setKind(e.target.value as Kind);
            setPage(1);
          }}
        >
          <option value="account">Accounts</option>
          <option value="anonymous">Without an account</option>
          <option value="all">Everyone</option>
        </select>
        <label>
          <input
            type="checkbox"
            checked={adminsOnly}
            onChange={(e) => {
              setAdminsOnly(e.target.checked);
              setPage(1);
            }}
          />{" "}
          admins only
        </label>
      </form>
      {status && <p className="muted small">{status}</p>}
      {result && (
        <>
          <p className="muted small">
            {result.total} {result.total === 1 ? "learner" : "learners"}, most recently seen first
          </p>
          <table className="admin-table">
            <thead>
              <tr>
                <th>Who</th>
                <th>Joined</th>
                <th>Last seen</th>
                <th>Maps</th>
                <th>Groups</th>
                <th>AI models</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {result.users.map((user) => (
                <UserRow
                  key={user.id}
                  user={user}
                  groups={groups}
                  me={user.email !== null && user.email === account.me?.email}
                  onGroups={(ids, steppingDown) =>
                    act(
                      () => api.admin.setUserGroups(user.id, ids),
                      `Updated ${user.email ?? "the learner"}'s groups.`,
                    ).then((ok) => {
                      // Not an admin any more: the dashboard is closed to them now.
                      if (ok && steppingDown) window.location.assign("/");
                    })
                  }
                  onProfile={(profile) =>
                    act(
                      () => api.admin.setProfile(user.id, profile),
                      `${user.email ?? "The learner"} now uses ${profile ?? "the default"} models.`,
                    )
                  }
                  onLock={(locked) =>
                    act(
                      () => api.admin.setLocked(user.id, locked),
                      locked
                        ? `Locked ${user.email} and signed them out everywhere.`
                        : `Unlocked ${user.email}.`,
                    )
                  }
                  onDelete={() =>
                    act(
                      () => api.admin.deleteUser(user.id),
                      `Deleted ${user.email ?? "the learner"}.`,
                    )
                  }
                />
              ))}
            </tbody>
          </table>
          {result.users.length === 0 && <p className="muted small">Nobody matches.</p>}
          {pages > 1 && (
            <div className="actions">
              <button
                type="button"
                className="secondary"
                disabled={page <= 1}
                onClick={() => setPage(page - 1)}
              >
                ← Newer
              </button>
              <span className="muted small">
                Page {page} of {pages}
              </span>
              <button
                type="button"
                className="secondary"
                disabled={page >= pages}
                onClick={() => setPage(page + 1)}
              >
                Older →
              </button>
            </div>
          )}
        </>
      )}
    </section>
  );
}

function UserRow({
  user,
  groups,
  me,
  onGroups,
  onProfile,
  onLock,
  onDelete,
}: {
  user: AdminUser;
  groups: Group[];
  me: boolean; // the admin looking at this
  onGroups: (ids: string[], steppingDown: boolean) => void;
  onLock: (locked: boolean) => void;
  onProfile: (profile: string | null) => void;
  onDelete: () => void;
}) {
  const [confirming, setConfirming] = useState(false);
  const account = user.kind === "account";
  const adminGroup = groups.find((g) => g.builtin)?.id;

  // The Admin group is one of the groups. Leaving it yourself closes the dashboard to you,
  // so it asks first; the ADMIN_EMAIL account can't leave it at all (the API says so).
  function changeGroups(ids: string[]) {
    const steppingDown = me && user.is_admin && !!adminGroup && !ids.includes(adminGroup);
    if (
      steppingDown &&
      !window.confirm(
        "Remove yourself from Admin? You'll lose the admin dashboard, including assigning " +
          "groups, so you won't be able to undo this yourself.",
      )
    ) {
      return;
    }
    onGroups(ids, steppingDown);
  }
  const name = user.email ?? (account ? "an account" : "without an account");

  return (
    <tr>
      <td>
        {name}
        {user.locked_at && <span className="locked-tag small"> locked</span>}
        {account && !user.email_verified && (
          <span className="muted small"> (email not proven)</span>
        )}
        <div className="muted small user-id">{user.id}</div>
      </td>
      <td>{new Date(user.created_at).toLocaleDateString()}</td>
      <td>{ago(user.last_seen_at)}</td>
      <td>{user.maps}</td>
      <td>
        {account && (
          <MultiSelect
            label="Groups"
            options={groups.map((g) => ({ id: g.id, label: g.name }))}
            chosen={user.groups}
            onChange={changeGroups}
            empty="No groups"
          />
        )}
      </td>
      <td>
        {account && (
          <select
            aria-label="AI models"
            title="Which AI models teach them (TECH_SPEC D57)"
            value={user.model_profile ?? ""}
            onChange={(e) => onProfile(e.target.value || null)}
          >
            <option value="">default</option>
            <option value="mixed">mixed</option>
            <option value="smart">smart</option>
            <option value="fast">fast</option>
          </select>
        )}
      </td>
      <td>
        {confirming ? (
          <span className="user-confirm">
            Delete {name} and everything they made?{" "}
            <button type="button" className="danger-button" onClick={onDelete}>
              Delete
            </button>{" "}
            <button type="button" className="secondary" onClick={() => setConfirming(false)}>
              Keep
            </button>
          </span>
        ) : (
          <>
            {account && (
              <button
                type="button"
                className="link small"
                onClick={() => onLock(!user.locked_at)}
                title={
                  user.locked_at
                    ? `Locked ${new Date(user.locked_at).toLocaleString()}`
                    : "Stop them using the app (abuse, leaked password); signs them out everywhere"
                }
              >
                {user.locked_at ? "Unlock" : "Lock"}
              </button>
            )}{" "}
            <button
              type="button"
              className="link small danger"
              onClick={() => setConfirming(true)}
            >
              Delete
            </button>
          </>
        )}
      </td>
    </tr>
  );
}
