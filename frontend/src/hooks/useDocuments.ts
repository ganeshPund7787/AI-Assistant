import { useCallback, useEffect, useState } from "react";
import * as api from "../api/client";
import { errorText } from "../api/client";
import type { DocumentInfo } from "../api/types";

export interface UploadItem {
  id: string;
  name: string;
  phase: "uploading" | "indexing" | "error";
  error?: string;
}

const MAX_BYTES = 10 * 1024 * 1024;
let uploadCounter = 0;

// Quick checks so obvious mistakes fail before uploading. The backend checks again.
function validateFile(file: File): string | null {
  const name = file.name.toLowerCase();
  if (!name.endsWith(".pdf") && !name.endsWith(".txt"))
    return "Only PDF and TXT files are allowed.";
  if (file.size === 0) return "The file is empty.";
  if (file.size > MAX_BYTES) return "The file is larger than 10 MB.";
  return null;
}

export function useDocuments() {
  const [documents, setDocuments] = useState<DocumentInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [uploads, setUploads] = useState<UploadItem[]>([]);
  const [busyIds, setBusyIds] = useState<string[]>([]);

  const refresh = useCallback(async () => {
    try {
      const response = await api.listDocuments();
      setDocuments(response.documents);
      setError(null);
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const patchUpload = useCallback((id: string, change: Partial<UploadItem>) => {
    setUploads((previous) =>
      previous.map((item) => (item.id === id ? { ...item, ...change } : item)),
    );
  }, []);

  const processFile = useCallback(
    async (file: File) => {
      const id = `u${++uploadCounter}`;
      const problem = validateFile(file);
      if (problem) {
        setUploads((previous) => [
          ...previous,
          { id, name: file.name, phase: "error", error: problem },
        ]);
        return;
      }

      setUploads((previous) => [
        ...previous,
        { id, name: file.name, phase: "uploading" },
      ]);
      let uploaded;
      try {
        uploaded = await api.uploadDocument(file);
      } catch (caught) {
        patchUpload(id, { phase: "error", error: errorText(caught) });
        return;
      }

      patchUpload(id, { phase: "indexing" });
      await refresh();
      try {
        await api.embedDocument(uploaded.document_id);
        setUploads((previous) => previous.filter((item) => item.id !== id));
      } catch (caught) {
        patchUpload(id, {
          phase: "error",
          error: `Uploaded, but indexing failed: ${errorText(caught)} Use Retry in the list below.`,
        });
      }
      await refresh();
    },
    [patchUpload, refresh],
  );

  // One file at a time, so the Gemini rate limit is not hit by parallel requests.
  const uploadFiles = useCallback(
    async (files: File[]) => {
      for (const file of files) await processFile(file);
    },
    [processFile],
  );

  const runOnDocument = useCallback(
    async (documentId: string, action: () => Promise<unknown>) => {
      setBusyIds((previous) => [...previous, documentId]);
      try {
        await action();
        setError(null);
      } catch (caught) {
        setError(errorText(caught));
      } finally {
        setBusyIds((previous) => previous.filter((id) => id !== documentId));
        await refresh();
      }
    },
    [refresh],
  );

  return {
    documents,
    loading,
    error,
    uploads,
    busyIds,
    uploadFiles,
    indexDocument: (documentId: string) =>
      runOnDocument(documentId, () => api.embedDocument(documentId)),
    removeDocument: (documentId: string) =>
      runOnDocument(documentId, () => api.deleteDocument(documentId)),
    dismissUpload: (id: string) =>
      setUploads((previous) => previous.filter((item) => item.id !== id)),
  };
}
