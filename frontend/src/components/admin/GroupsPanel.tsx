import { type FormEvent, useEffect, useState } from "react";

import { api, type Group } from "../../api";

/** User groups (TECH_SPEC D55): make, rename and delete them. Who's in which is set in Users
 * and Invites. The Admin group is built in: its members are the admins. */
export default function GroupsPanel() {
  const [groups, setGroups] = useState<Group[]>([]);
  const [name, setName] = useState("");
  const [status, setStatus] = useState<string | null>(null);

  useEffect(() => {
    api.admin.groups().then(setGroups, (e: Error) => setStatus(e.message));
  }, []);

  async function run(change: Promise<Group[]>, done: string) {
    try {
      setGroups(await change);
      setStatus(done);
    } catch (err) {
      setStatus((err as Error).message);
    }
  }

  function create(event: FormEvent) {
    event.preventDefault();
    void run(api.admin.createGroup(name), `Made "${name.trim()}".`);
    setName("");
  }

  return (
    <section className="card">
      <form className="admin-toolbar" onSubmit={create}>
        <input
          aria-label="New group's name"
          placeholder="Beta testers"
          maxLength={60}
          value={name}
          onChange={(e) => setName(e.target.value)}
          required
        />
        <button type="submit">Make a group</button>
      </form>
      {status && <p className="muted small">{status}</p>}
      <table className="admin-table">
        <thead>
          <tr>
            <th>Group</th>
            <th>People</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {groups.map((group) => (
            <GroupRow
              key={group.id}
              group={group}
              onRename={(newName) =>
                void run(api.admin.renameGroup(group.id, newName), `Renamed to "${newName}".`)
              }
              onDelete={() =>
                void run(api.admin.deleteGroup(group.id), `Deleted "${group.name}".`)
              }
            />
          ))}
        </tbody>
      </table>
      <p className="muted small">
        Put people in groups from Users, or from Invites before they join. Features can then be
        turned on for a group.
      </p>
    </section>
  );
}

function GroupRow({
  group,
  onRename,
  onDelete,
}: {
  group: Group;
  onRename: (name: string) => void;
  onDelete: () => void;
}) {
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState(group.name);
  const [confirming, setConfirming] = useState(false);

  return (
    <tr>
      <td>
        {editing ? (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              onRename(name);
              setEditing(false);
            }}
          >
            <input
              aria-label="Group name"
              maxLength={60}
              value={name}
              onChange={(e) => setName(e.target.value)}
              required
            />{" "}
            <button type="submit" className="link small">
              Save
            </button>
          </form>
        ) : (
          <>
            {group.name}
            {group.builtin && <span className="muted small"> (its members are the admins)</span>}
          </>
        )}
      </td>
      <td>{group.members}</td>
      <td>
        {!group.builtin &&
          (confirming ? (
            <span className="user-confirm">
              Delete “{group.name}”? People stay; they just leave the group.{" "}
              <button type="button" className="danger-button" onClick={onDelete}>
                Delete
              </button>{" "}
              <button type="button" className="secondary" onClick={() => setConfirming(false)}>
                Keep
              </button>
            </span>
          ) : (
            <>
              <button type="button" className="link small" onClick={() => setEditing(!editing)}>
                Rename
              </button>{" "}
              <button
                type="button"
                className="link small danger"
                onClick={() => setConfirming(true)}
              >
                Delete
              </button>
            </>
          ))}
      </td>
    </tr>
  );
}
