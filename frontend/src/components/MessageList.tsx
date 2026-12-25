import { useEffect, useRef } from "react";
import type { Thread } from "../hooks/useChat";
import { Sources } from "./Sources";

interface Props {
  thread: Thread;
  sending: boolean;
  onRetryLoad: () => void;
}

export function MessageList({ thread, sending, onRetryLoad }: Props) {
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ block: "end" });
  }, [thread.messages.length, sending]);

  if (thread.loading)
    return <div className="thread-state">Loading conversation…</div>;

  if (thread.error) {
    return (
      <div className="thread-state">
        <p className="error-text">{thread.error}</p>
        <button className="btn" onClick={onRetryLoad}>
          Try again
        </button>
      </div>
    );
  }

  if (thread.messages.length === 0 && !sending) {
    return (
      <div className="thread-state">
        <p>Ask a question about your documents.</p>
      </div>
    );
  }

  return (
    <div className="messages">
      {thread.messages.map((message) => (
        <div key={message.key} className={`message ${message.role}`}>
          <div className="message-role">
            {message.role === "user"
              ? "You"
              : message.role === "assistant"
                ? "Assistant"
                : "Error"}
          </div>
          <div className="message-body">
            {message.role === "error"
              ? `${message.content} Your question was not saved. Please try again.`
              : message.content}
          </div>
          {message.retrievalQuery && (
            <div className="searched-for">
              Searched for: {message.retrievalQuery}
            </div>
          )}
          {message.sources && <Sources sources={message.sources} />}
        </div>
      ))}
      {sending && (
        <div className="message assistant" role="status" aria-live="polite">
          <div className="message-role">Assistant</div>
          <div className="message-body typing">
            Thinking
            <span className="dots" aria-hidden="true">
              <i />
              <i />
              <i />
            </span>
          </div>
        </div>
      )}
      <div ref={bottomRef} />
    </div>
  );
}
