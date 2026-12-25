import { useEffect, useRef, useState } from "react";

interface Props {
  disabled: boolean;
  onSend: (question: string) => void;
}

const MAX_LENGTH = 2000; // Same limit as the backend.

export function Composer({ disabled, onSend }: Props) {
  const [text, setText] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const canSend = !disabled && text.trim().length > 0;

  // Grows with the text, up to a limit.
  useEffect(() => {
    const element = textareaRef.current;
    if (!element) return;
    element.style.height = "auto";
    element.style.height = `${Math.min(element.scrollHeight, 160)}px`;
  }, [text]);

  function submit() {
    if (!canSend) return;
    onSend(text.trim());
    setText("");
    textareaRef.current?.focus();
  }

  return (
    <div className="composer">
      <textarea
        ref={textareaRef}
        value={text}
        rows={1}
        maxLength={MAX_LENGTH}
        placeholder="Ask a question about your documents…"
        aria-label="Your question"
        onChange={(event) => setText(event.target.value)}
        onKeyDown={(event) => {
          if (
            event.key === "Enter" &&
            !event.shiftKey &&
            !event.nativeEvent.isComposing
          ) {
            event.preventDefault();
            submit();
          }
        }}
      />
      <button className="btn primary" onClick={submit} disabled={!canSend}>
        Send
      </button>
    </div>
  );
}
