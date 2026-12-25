import type { SessionSummary } from "../api/types";

export type View = "chat" | "documents";

interface Props {
  sessions: SessionSummary[];
  sessionsError: string | null;
  activeId: string | null;
  view: View;
  creating: boolean;
  open: boolean;
  onNewChat: () => void;
  onSelect: (id: string) => void;
  onDelete: (id: string) => void;
  onViewChange: (view: View) => void;
  onClose: () => void;
}

export function Sidebar({
  sessions,
  sessionsError,
  activeId,
  view,
  creating,
  open,
  onNewChat,
  onSelect,
  onDelete,
  onViewChange,
  onClose,
}: Props) {
  return (
    <>
      {open && <div className="backdrop" onClick={onClose} />}
      <aside className={`sidebar${open ? " open" : ""}`}>
        <div className="brand">
          <span className="logo" aria-hidden="true">
            ◆
          </span>
          Knowledge Assistant
        </div>

        <button
          className="btn primary new-chat"
          onClick={onNewChat}
          disabled={creating}
        >
          + New chat
        </button>

        <nav className="nav" aria-label="Main">
          <button
            className={view === "chat" ? "active" : ""}
            onClick={() => onViewChange("chat")}
          >
            Chat
          </button>
          <button
            className={view === "documents" ? "active" : ""}
            onClick={() => onViewChange("documents")}
          >
            Documents
          </button>
        </nav>

        <div className="sidebar-label">Conversations</div>
        {sessionsError && (
          <p className="sidebar-note error-text">{sessionsError}</p>
        )}
        {!sessionsError && sessions.length === 0 && (
          <p className="sidebar-note">No conversations yet.</p>
        )}
        <ul className="sessions">
          {sessions.map((session) => (
            <li
              key={session.session_id}
              className={
                view === "chat" && session.session_id === activeId
                  ? "active"
                  : ""
              }
            >
              <button
                className="session-title"
                onClick={() => onSelect(session.session_id)}
                title={session.title}
              >
                {session.title}
              </button>
              <button
                className="session-delete"
                aria-label={`Delete conversation: ${session.title}`}
                title="Delete conversation"
                onClick={() => {
                  if (
                    window.confirm(
                      "Delete this conversation? This cannot be undone.",
                    )
                  ) {
                    onDelete(session.session_id);
                  }
                }}
              >
                ×
              </button>
            </li>
          ))}
        </ul>
      </aside>
    </>
  );
}
