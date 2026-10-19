import { type FormEvent, useEffect, useState } from "react";

import { api, type Group, type Invite } from "../../api";
import MultiSelect from "./MultiSelect";

/** Open invites: who may sign up while the app is invite only. Inviting also emails them.
 * Unused invites lapse after two weeks, and sending again renews them (TECH_SPEC D50). A used
 * invite is gone: the account is a member, managed in Users (D51). */
export default function InvitesPanel() {
  const [invites, setInvites] = useState<Invite[]>([]);
  const [groups, setGroups] = useState<Group[]>([]);
  const [email, setEmail] = useState("");
  const [send, setSend] = useState(true);
  const [status, setStatus] = useState<string | null>(null);

  const load = () => api.admin.invites().then(setInvites, (e: Error) => setStatus(e.message));
  useEffect(() => {
    void load();
    api.admin.groups().then(setGroups, () => setGroups([]));
  }, []);

  // Groups they join when the invite is used (TECH_SPEC D55).
  async function setInviteGroups(address: string, ids: string[]) {
    try {
      setInvites(await api.admin.setInviteGroups(address, ids));
    } catch (err) {
      setStatus((err as Error).message);
    }
  }

  async function add(event: FormEvent) {
    event.preventDefault();
    await sendInvite(email, send);
    setEmail("");
  }

  // Sending again is the same call: the invite already exists, so it's renewed and emailed.
  async function sendInvite(address: string, withEmail: boolean) {
    try {
      const saved = await api.admin.invite(address, withEmail);
      setStatus(
        saved.send_failed
          ? `Invited ${address}, but the email couldn't be sent. Email may not be set up yet ` +
              "(Amazon SES's sandbox only reaches verified addresses). Tell them to sign up " +
              "with this address, or send it again later."
          : withEmail
            ? `Invited ${address} and sent the email.`
            : `Added ${address}.`,
      );
      await load();
    } catch (err) {
      setStatus((err as Error).message);
    }
  }

  return (
    <section className="card">
      <form className="admin-toolbar" onSubmit={add}>
        <input
          type="email"
          aria-label="Email to invite"
          placeholder="friend@example.com"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          required
        />
        <label>
          <input type="checkbox" checked={send} onChange={(e) => setSend(e.target.checked)} /> send
          the invite email
        </label>
        <button type="submit">Invite</button>
      </form>
      {status && <p className="muted small">{status}</p>}
      <table className="admin-table">
        <thead>
          <tr>
            <th>Email</th>
            <th>Invited</th>
            <th>By</th>
            <th>Emailed</th>
            <th>Status</th>
            <th>Groups</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {invites.map((invite) => (
            <tr key={invite.email}>
              <td>{invite.email}</td>
              <td>{day(invite.invited_at)}</td>
              <td className="muted small">{invite.invited_by ?? ""}</td>
              <td>
                {invite.sent_at ? (
                  day(invite.sent_at)
                ) : (
                  <button
                    type="button"
                    className="link small"
                    onClick={() => void sendInvite(invite.email, true)}
                  >
                    Send
                  </button>
                )}
              </td>
              <td>
                {expired(invite) ? (
                  <>
                    expired{" "}
                    <button
                      type="button"
                      className="link small"
                      onClick={() => void sendInvite(invite.email, true)}
                    >
                      Send again
                    </button>
                  </>
                ) : (
                  `open until ${day(invite.expires_at)}`
                )}
              </td>
              <td>
                <MultiSelect
                  label="Groups"
                  // Not Admin: admins are made once someone has joined (D55).
                  options={groups.filter((g) => !g.builtin).map((g) => ({ id: g.id, label: g.name }))}
                  chosen={invite.groups}
                  onChange={(ids) => void setInviteGroups(invite.email, ids)}
                  empty="No groups"
                />
              </td>
              <td>
                <button
                  type="button"
                  className="link small"
                  onClick={() => api.admin.revokeInvite(invite.email).then(load)}
                >
                  Revoke
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {invites.length === 0 && <p className="muted small">No open invites.</p>}
    </section>
  );
}

function day(when: string): string {
  return new Date(when).toLocaleDateString();
}

function expired(invite: Invite): boolean {
  return new Date(invite.expires_at) <= new Date();
}
