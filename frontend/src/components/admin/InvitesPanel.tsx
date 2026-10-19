import { type FormEvent, useEffect, useState } from "react";

import { api, type Invite } from "../../api";

/** Who may use the app while it's invite only. Inviting also emails them. Unused invites
 * lapse after two weeks, and sending again renews them (TECH_SPEC D50). Those who joined are
 * hidden unless asked for: they're in Users, but revoking their invite is how access ends. */
export default function InvitesPanel() {
  const [invites, setInvites] = useState<Invite[]>([]);
  const [showJoined, setShowJoined] = useState(false);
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

  const joined = invites.filter((invite) => invite.accepted_at).length;
  const shown = showJoined ? invites : invites.filter((invite) => !invite.accepted_at);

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
      <label className="small">
        <input
          type="checkbox"
          checked={showJoined}
          onChange={(e) => setShowJoined(e.target.checked)}
        />{" "}
        show those who joined ({joined})
      </label>
      <table className="admin-table">
        <thead>
          <tr>
            <th>Email</th>
            <th>Invited</th>
            <th>Emailed</th>
            <th>Status</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {shown.map((invite) => (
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
              <td>
                {invite.accepted_at ? (
                  `joined ${day(invite.accepted_at)}`
                ) : expired(invite) ? (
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
                  `open until ${day(invite.expires_at ?? invite.invited_at)}`
                )}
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
      {shown.length === 0 && (
        <p className="muted small">{invites.length ? "No open invites." : "No invites yet."}</p>
      )}
    </section>
  );
}

function day(when: string): string {
  return new Date(when).toLocaleDateString();
}

function expired(invite: Invite): boolean {
  return invite.expires_at !== null && new Date(invite.expires_at) <= new Date();
}
