// Shapes of the JSON returned by the FastAPI backend.

export type ProcessingStatus = "uploaded" | "processed" | "failed";

export interface DocumentInfo {
  document_id: string;
  original_filename: string;
  stored_filename: string;
  file_type: string;
  file_size: number;
  uploaded_at: string;
  processing_status: ProcessingStatus;
}

export interface DocumentListResponse {
  success: boolean;
  total: number;
  documents: DocumentInfo[];
}

export interface UploadResponse {
  success: boolean;
  document_id: string;
  filename: string;
  file_size: number;
  file_type: string;
  message: string;
}

export interface Source {
  document_id: string;
  source_filename: string;
  chunk_index: number;
  similarity_score: number | null;
}

export interface SessionSummary {
  session_id: string;
  title: string;
  created_at: string;
  message_count: number;
}

export interface SessionListResponse {
  success: boolean;
  total: number;
  sessions: SessionSummary[];
}

export interface CreateSessionResponse {
  success: boolean;
  session_id: string;
  message: string;
}

export interface SendMessageResponse {
  success: boolean;
  session_id: string;
  question: string;
  retrieval_query: string;
  answer: string;
  sources: Source[];
  total_sources: number;
}

export interface HistoryMessage {
  message_id: number;
  role: "user" | "assistant";
  content: string;
  created_at: string;
}

export interface HistoryResponse {
  success: boolean;
  session_id: string;
  total_messages: number;
  messages: HistoryMessage[];
}
