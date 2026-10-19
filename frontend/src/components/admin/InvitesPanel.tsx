import { type FormEvent, useEffect, useState } from "react";

import { api, type Invite } from "../../api";

/** Who may use the app while it's invite only. Inviting also emails them. */
export default function InvitesPanel() {
  const [invites, setInvites] = useState<Invite[]>([]);
  const [email, setEmail] = useState("");
  const [send, setSend] = useState(true);
  const [status, setStatus] = useState<string | null>(null);

  const load = () => api.admin.invites().then(setInvites, (e: Error) => setStatus(e.message));
  useEffect(() => {
    void load();
  }, []);

  async function add(event: FormEvent) {
    event.preventDefault();
    await sendInvite(email, send);
    setEmail("");
  }

  // Sending again is the same call: the invite already exists, and it's only emailed.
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
            <th>Emailed</th>
            <th>Joined</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {invites.map((invite) => (
            <tr key={invite.email}>
              <td>{invite.email}</td>
              <td>{day(invite.invited_at)}</td>
              <td>
                {invite.sent_at ? (
                  day(invite.sent_at)
                ) : invite.accepted_at ? (
                  "no"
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
              <td>{invite.accepted_at ? day(invite.accepted_at) : "not yet"}</td>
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
      {invites.length === 0 && <p className="muted small">No invites yet.</p>}
    </section>
  );
}

function day(when: string): string {
  return new Date(when).toLocaleDateString();
}
