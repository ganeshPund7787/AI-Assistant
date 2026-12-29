import type {
  CreateSessionResponse,
  DocumentListResponse,
  HistoryResponse,
  SendMessageResponse,
  SessionListResponse,
  UploadResponse,
} from "./types";

// The only place that knows the backend address. Set VITE_API_BASE_URL in
// frontend/.env to change it.
const BASE_URL = (
  (import.meta.env.VITE_API_BASE_URL as string | undefined) ??
  "http://127.0.0.1:8000"
).replace(/\/+$/, "");

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export function errorText(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong.";
}

// FastAPI sends errors as {"detail": "text"} or, for invalid input,
// {"detail": [{"msg": "...", "loc": [...]}]}.
function readDetail(body: unknown): string | null {
  if (typeof body !== "object" || body === null || !("detail" in body))
    return null;
  const detail = (body as { detail: unknown }).detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) =>
        typeof item === "object" && item !== null && "msg" in item
          ? String((item as { msg: unknown }).msg)
          : "",
      )
      .filter(Boolean);
    return messages.length > 0 ? messages.join(" ") : null;
  }
  return null;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${BASE_URL}${path}`, init);
  } catch {
    throw new ApiError(0, "Cannot reach the server. Is the backend running?");
  }

  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    // The response had no JSON body.
  }

  if (!response.ok) {
    throw new ApiError(
      response.status,
      readDetail(body) ?? `Request failed (${response.status}).`,
    );
  }
  return body as T;
}

function post<T>(path: string, body?: unknown): Promise<T> {
  return request<T>(path, {
    method: "POST",
    headers:
      body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

// Documents

export const listDocuments = () =>
  request<DocumentListResponse>("/api/documents");

export function uploadDocument(file: File) {
  const form = new FormData();
  form.append("file", file);
  return request<UploadResponse>("/api/documents/upload", {
    method: "POST",
    body: form,
  });
}

// Extracts, splits and embeds the document, then stores its vectors.
export const embedDocument = (documentId: string) =>
  post<unknown>(`/api/documents/${documentId}/embeddings`);

export const deleteDocument = (documentId: string) =>
  request<unknown>(`/api/documents/${documentId}`, { method: "DELETE" });

// Chat

export const listSessions = () =>
  request<SessionListResponse>("/api/chat/sessions");

export const createSession = () =>
  post<CreateSessionResponse>("/api/chat/sessions");

export const getMessages = (sessionId: string) =>
  request<HistoryResponse>(`/api/chat/sessions/${sessionId}/messages`);

// documentIds limits the search to those documents. Empty means all documents.
export const sendMessage = (
  sessionId: string,
  question: string,
  documentIds: string[] = [],
) =>
  post<SendMessageResponse>(
    `/api/chat/sessions/${sessionId}/messages`,
    documentIds.length > 0
      ? { question, document_ids: documentIds }
      : { question },
  );

export const deleteSession = (sessionId: string) =>
  request<unknown>(`/api/chat/sessions/${sessionId}`, { method: "DELETE" });
