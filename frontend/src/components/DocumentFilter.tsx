import { useEffect, useRef, useState } from "react";
import type { DocumentInfo } from "../api/types";

interface Props {
  documents: DocumentInfo[];
  // Empty means "all documents".
  selectedIds: string[];
  onChange: (ids: string[]) => void;
}

export function DocumentFilter({ documents, selectedIds, onChange }: Props) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);

  // Closes the menu on a click outside it or on Escape.
  useEffect(() => {
    if (!open) return;
    const onMouseDown = (event: MouseEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onMouseDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onMouseDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  const selected = documents.filter((document) =>
    selectedIds.includes(document.document_id),
  );
  const label =
    selected.length === 0
      ? "All documents"
      : selected.length === 1
        ? selected[0].original_filename
        : `${selected.length} documents`;

  function toggle(documentId: string) {
    onChange(
      selectedIds.includes(documentId)
        ? selectedIds.filter((id) => id !== documentId)
        : [...selectedIds, documentId],
    );
  }

  return (
    <div className="scope" ref={rootRef}>
      <button
        className="scope-button"
        aria-haspopup="true"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
      >
        <span className="muted">Searching:</span>
        <span className="scope-label">{label}</span>
        <span aria-hidden="true">▾</span>
      </button>

      {open && (
        <div
          className="scope-menu"
          role="group"
          aria-label="Choose documents to search"
        >
          <label className="scope-option">
            <input
              type="checkbox"
              checked={selectedIds.length === 0}
              onChange={() => onChange([])}
            />
            <span>All documents</span>
          </label>
          {documents.length === 0 && (
            <p className="scope-empty">No documents uploaded yet.</p>
          )}
          {documents.map((document) => {
            const indexed = document.processing_status === "processed";
            return (
              <label
                key={document.document_id}
                className={`scope-option${indexed ? "" : " disabled"}`}
                title={indexed ? document.original_filename : "Not indexed yet"}
              >
                <input
                  type="checkbox"
                  disabled={!indexed}
                  checked={selectedIds.includes(document.document_id)}
                  onChange={() => toggle(document.document_id)}
                />
                <span className="scope-name">{document.original_filename}</span>
                {!indexed && <span className="muted">not indexed</span>}
              </label>
            );
          })}
        </div>
      )}
    </div>
  );
}
