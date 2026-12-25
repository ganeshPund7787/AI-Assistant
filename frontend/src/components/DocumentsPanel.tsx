import { useRef } from "react";
import type { DocumentInfo, ProcessingStatus } from "../api/types";
import type { UploadItem } from "../hooks/useDocuments";

interface Props {
  documents: DocumentInfo[];
  loading: boolean;
  error: string | null;
  uploads: UploadItem[];
  busyIds: string[];
  onUpload: (files: File[]) => void;
  onIndex: (documentId: string) => void;
  onDelete: (documentId: string) => void;
  onDismissUpload: (id: string) => void;
}

const STATUS_LABEL: Record<ProcessingStatus, string> = {
  processed: "Ready",
  uploaded: "Not indexed",
  failed: "Failed",
};

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatDate(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

export function DocumentsPanel({
  documents,
  loading,
  error,
  uploads,
  busyIds,
  onUpload,
  onIndex,
  onDelete,
  onDismissUpload,
}: Props) {
  const inputRef = useRef<HTMLInputElement>(null);

  return (
    <div className="documents">
      <div className="documents-header">
        <div>
          <h2>Documents</h2>
          <p className="muted">
            PDF or TXT, up to 10 MB. Uploaded files are indexed automatically.
          </p>
        </div>
        <button
          className="btn primary"
          onClick={() => inputRef.current?.click()}
        >
          Upload files
        </button>
        <input
          ref={inputRef}
          type="file"
          accept=".pdf,.txt"
          multiple
          hidden
          onChange={(event) => {
            onUpload(Array.from(event.target.files ?? []));
            event.target.value = ""; // Lets the same file be chosen again.
          }}
        />
      </div>

      {error && <div className="banner error">{error}</div>}

      {uploads.length > 0 && (
        <ul className="uploads">
          {uploads.map((upload) => (
            <li
              key={upload.id}
              className={upload.phase === "error" ? "error" : ""}
            >
              <span className="upload-name">{upload.name}</span>
              {upload.phase === "uploading" && (
                <span className="muted">Uploading…</span>
              )}
              {upload.phase === "indexing" && (
                <span className="muted">Indexing… this can take a moment</span>
              )}
              {upload.phase === "error" && (
                <>
                  <span className="error-text">{upload.error}</span>
                  <button
                    className="link"
                    onClick={() => onDismissUpload(upload.id)}
                  >
                    Dismiss
                  </button>
                </>
              )}
            </li>
          ))}
        </ul>
      )}

      {loading && <p className="muted">Loading documents…</p>}
      {!loading && documents.length === 0 && !error && (
        <div className="empty">
          No documents yet. Upload a PDF or TXT file to get started.
        </div>
      )}

      {documents.length > 0 && (
        <ul className="doc-list">
          {documents.map((document) => {
            const busy = busyIds.includes(document.document_id);
            return (
              <li key={document.document_id}>
                <div className="doc-main">
                  <div className="doc-name" title={document.original_filename}>
                    {document.original_filename}
                  </div>
                  <div className="muted">
                    {document.file_type.toUpperCase()} ·{" "}
                    {formatSize(document.file_size)} ·{" "}
                    {formatDate(document.uploaded_at)}
                  </div>
                </div>
                <span className={`badge ${document.processing_status}`}>
                  {busy ? "Working…" : STATUS_LABEL[document.processing_status]}
                </span>
                {document.processing_status !== "processed" && (
                  <button
                    className="btn"
                    disabled={busy}
                    onClick={() => onIndex(document.document_id)}
                  >
                    {document.processing_status === "failed"
                      ? "Retry"
                      : "Index"}
                  </button>
                )}
                <button
                  className="btn danger"
                  disabled={busy}
                  onClick={() => {
                    if (
                      window.confirm(
                        `Delete "${document.original_filename}"? Its indexed data is deleted too.`,
                      )
                    ) {
                      onDelete(document.document_id);
                    }
                  }}
                >
                  Delete
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
