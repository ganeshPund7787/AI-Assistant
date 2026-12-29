import type { DocumentInfo } from "../api/types";
import type { Thread } from "../hooks/useChat";
import { Composer } from "./Composer";
import { DocumentFilter } from "./DocumentFilter";
import { MessageList } from "./MessageList";

interface Props {
  activeId: string | null;
  thread: Thread | null;
  sending: boolean;
  creating: boolean;
  documents: DocumentInfo[];
  selectedIds: string[];
  onSelectionChange: (ids: string[]) => void;
  onNewChat: () => void;
  onSend: (question: string) => void;
  onRetryLoad: () => void;
  onOpenDocuments: () => void;
}

export function ChatView({
  activeId,
  thread,
  sending,
  creating,
  documents,
  selectedIds,
  onSelectionChange,
  onNewChat,
  onSend,
  onRetryLoad,
  onOpenDocuments,
}: Props) {
  if (!activeId || !thread) {
    const hasIndexed = documents.some(
      (document) => document.processing_status === "processed",
    );
    return (
      <div className="welcome">
        <h2>Ask your documents</h2>
        <p>
          Upload PDF or TXT files, then ask questions. Answers come only from
          your documents, with the sources listed under each answer.
        </p>
        {!hasIndexed && (
          <p className="hint">
            You have no indexed documents yet.{" "}
            <button className="link" onClick={onOpenDocuments}>
              Upload one first
            </button>
            .
          </p>
        )}
        <button className="btn primary" onClick={onNewChat} disabled={creating}>
          Start a new chat
        </button>
      </div>
    );
  }

  return (
    <>
      <div className="thread">
        <MessageList
          thread={thread}
          sending={sending}
          onRetryLoad={onRetryLoad}
        />
      </div>
      <div className="scope-bar">
        <DocumentFilter
          documents={documents}
          selectedIds={selectedIds}
          onChange={onSelectionChange}
        />
      </div>
      {/* The key gives every conversation its own draft. */}
      <Composer
        key={activeId}
        disabled={sending || thread.loading}
        onSend={onSend}
      />
    </>
  );
}
