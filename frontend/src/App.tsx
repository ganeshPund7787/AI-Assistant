import { useMemo, useState } from "react";
import { ChatView } from "./components/ChatView";
import { DocumentsPanel } from "./components/DocumentsPanel";
import { Sidebar, type View } from "./components/Sidebar";
import { useChat } from "./hooks/useChat";
import { useDocuments } from "./hooks/useDocuments";

export default function App() {
  const chat = useChat();
  const docs = useDocuments();
  const [view, setView] = useState<View>("chat");
  const [sidebarOpen, setSidebarOpen] = useState(false);
  // Documents the user picked to search. Empty means all documents.
  const [selectedIds, setSelectedIds] = useState<string[]>([]);

  // Drops picked documents that were deleted or are no longer indexed, so the
  // request never contains an ID the backend would reject.
  const searchIds = useMemo(
    () =>
      selectedIds.filter((id) =>
        docs.documents.some(
          (document) =>
            document.document_id === id &&
            document.processing_status === "processed",
        ),
      ),
    [selectedIds, docs.documents],
  );

  const activeTitle =
    chat.sessions.find((session) => session.session_id === chat.activeId)
      ?.title ?? "New chat";

  return (
    <div className="app">
      <Sidebar
        sessions={chat.sessions}
        sessionsError={chat.sessionsError}
        activeId={chat.activeId}
        view={view}
        creating={chat.creating}
        open={sidebarOpen}
        onNewChat={() => {
          setView("chat");
          setSidebarOpen(false);
          void chat.newChat();
        }}
        onSelect={(id) => {
          setView("chat");
          setSidebarOpen(false);
          void chat.selectSession(id);
        }}
        onDelete={(id) => void chat.removeSession(id)}
        onViewChange={(next) => {
          setView(next);
          setSidebarOpen(false);
        }}
        onClose={() => setSidebarOpen(false)}
      />

      <main className="main">
        <header className="topbar">
          <button
            className="menu-button"
            aria-label="Open menu"
            onClick={() => setSidebarOpen(true)}
          >
            ☰
          </button>
          <h1>
            {view === "documents"
              ? "Documents"
              : chat.activeId
                ? activeTitle
                : "AI Knowledge Assistant"}
          </h1>
        </header>

        {chat.notice && (
          <div className="banner error" role="alert">
            <span>{chat.notice}</span>
            <button className="link" onClick={chat.dismissNotice}>
              Dismiss
            </button>
          </div>
        )}

        {view === "documents" ? (
          <DocumentsPanel
            documents={docs.documents}
            loading={docs.loading}
            error={docs.error}
            uploads={docs.uploads}
            busyIds={docs.busyIds}
            onUpload={(files) => void docs.uploadFiles(files)}
            onIndex={(id) => void docs.indexDocument(id)}
            onDelete={(id) => void docs.removeDocument(id)}
            onDismissUpload={docs.dismissUpload}
          />
        ) : (
          <ChatView
            activeId={chat.activeId}
            thread={chat.activeThread}
            sending={chat.sending}
            creating={chat.creating}
            documents={docs.documents}
            selectedIds={searchIds}
            onSelectionChange={setSelectedIds}
            onNewChat={() => void chat.newChat()}
            onSend={(question) => void chat.send(question, searchIds)}
            onRetryLoad={() =>
              chat.activeId && void chat.selectSession(chat.activeId)
            }
            onOpenDocuments={() => setView("documents")}
          />
        )}
      </main>
    </div>
  );
}
