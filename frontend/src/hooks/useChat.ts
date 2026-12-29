import { useCallback, useEffect, useRef, useState } from "react";
import * as api from "../api/client";
import { ApiError, errorText } from "../api/client";
import type { HistoryMessage, SessionSummary, Source } from "../api/types";

export interface UiMessage {
  key: string;
  role: "user" | "assistant" | "error";
  content: string;
  // Sources are not stored by the backend, so only answers received in this
  // browser session have them.
  sources?: Source[];
  // The standalone question used for searching, shown when it differs.
  retrievalQuery?: string;
}

export interface Thread {
  messages: UiMessage[];
  loading: boolean;
  error: string | null;
}

const EMPTY_THREAD: Thread = { messages: [], loading: false, error: null };

let keyCounter = 0;
const nextKey = () => `m${++keyCounter}`;

const isNotFound = (error: unknown) =>
  error instanceof ApiError && error.status === 404;

const toUiMessage = (message: HistoryMessage): UiMessage => ({
  key: `h${message.message_id}`,
  role: message.role,
  content: message.content,
});

export function useChat() {
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [sessionsError, setSessionsError] = useState<string | null>(null);
  const [activeId, setActiveId] = useState<string | null>(null);
  // Messages are kept per session, so one conversation can never show in another.
  const [threads, setThreads] = useState<Record<string, Thread>>({});
  const [sendingIds, setSendingIds] = useState<string[]>([]);
  const [creating, setCreating] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const loadedRef = useRef(new Set<string>());
  const loadingRef = useRef(new Set<string>());

  const updateThread = useCallback(
    (id: string, change: (thread: Thread) => Thread) => {
      setThreads((previous) => ({
        ...previous,
        [id]: change(previous[id] ?? EMPTY_THREAD),
      }));
    },
    [],
  );

  const refreshSessions = useCallback(async () => {
    try {
      const response = await api.listSessions();
      setSessions(response.sessions);
      setSessionsError(null);
    } catch (error) {
      setSessionsError(errorText(error));
    }
  }, []);

  useEffect(() => {
    void refreshSessions();
  }, [refreshSessions]);

  const dropSession = useCallback((id: string) => {
    loadedRef.current.delete(id);
    setSessions((previous) =>
      previous.filter((session) => session.session_id !== id),
    );
    setThreads((previous) => {
      const next = { ...previous };
      delete next[id];
      return next;
    });
    setActiveId((current) => (current === id ? null : current));
  }, []);

  const selectSession = useCallback(
    async (id: string) => {
      setActiveId(id);
      setNotice(null);
      if (loadedRef.current.has(id) || loadingRef.current.has(id)) return;

      loadingRef.current.add(id);
      updateThread(id, (thread) => ({ ...thread, loading: true, error: null }));
      try {
        const response = await api.getMessages(id);
        loadedRef.current.add(id);
        updateThread(id, () => ({
          messages: response.messages.map(toUiMessage),
          loading: false,
          error: null,
        }));
      } catch (error) {
        if (isNotFound(error)) {
          dropSession(id);
          setNotice("That conversation no longer exists.");
        } else {
          updateThread(id, (thread) => ({
            ...thread,
            loading: false,
            error: errorText(error),
          }));
        }
      } finally {
        loadingRef.current.delete(id);
      }
    },
    [dropSession, updateThread],
  );

  const newChat = useCallback(async () => {
    setNotice(null);
    if (creating) return;
    // Already on an empty chat: no need to create another one.
    const current = activeId ? threads[activeId] : undefined;
    if (
      activeId &&
      current &&
      loadedRef.current.has(activeId) &&
      current.messages.length === 0
    ) {
      return;
    }

    setCreating(true);
    try {
      const response = await api.createSession();
      loadedRef.current.add(response.session_id);
      setThreads((previous) => ({
        ...previous,
        [response.session_id]: EMPTY_THREAD,
      }));
      setSessions((previous) => [
        {
          session_id: response.session_id,
          title: "New chat",
          created_at: new Date().toISOString(),
          message_count: 0,
        },
        ...previous,
      ]);
      setActiveId(response.session_id);
    } catch (error) {
      setNotice(errorText(error));
    } finally {
      setCreating(false);
    }
  }, [activeId, creating, threads]);

  const send = useCallback(
    async (question: string, documentIds: string[] = []) => {
      const id = activeId;
      if (!id) return;

      setNotice(null);
      updateThread(id, (thread) => ({
        ...thread,
        messages: [
          ...thread.messages,
          { key: nextKey(), role: "user", content: question },
        ],
      }));
      setSendingIds((previous) => [...previous, id]);

      try {
        const response = await api.sendMessage(id, question, documentIds);
        updateThread(id, (thread) => ({
          ...thread,
          messages: [
            ...thread.messages,
            {
              key: nextKey(),
              role: "assistant",
              content: response.answer,
              sources: response.sources,
              retrievalQuery:
                response.retrieval_query !== question
                  ? response.retrieval_query
                  : undefined,
            },
          ],
        }));
      } catch (error) {
        if (isNotFound(error)) {
          dropSession(id);
          setNotice(
            "That conversation no longer exists. It may have been deleted.",
          );
        } else {
          updateThread(id, (thread) => ({
            ...thread,
            messages: [
              ...thread.messages,
              { key: nextKey(), role: "error", content: errorText(error) },
            ],
          }));
        }
      } finally {
        setSendingIds((previous) =>
          previous.filter((sendingId) => sendingId !== id),
        );
        void refreshSessions();
      }
    },
    [activeId, dropSession, refreshSessions, updateThread],
  );

  const removeSession = useCallback(
    async (id: string) => {
      try {
        await api.deleteSession(id);
      } catch (error) {
        if (!isNotFound(error)) {
          setNotice(errorText(error));
          return;
        }
      }
      dropSession(id);
      void refreshSessions();
    },
    [dropSession, refreshSessions],
  );

  const activeThread = activeId ? (threads[activeId] ?? EMPTY_THREAD) : null;

  return {
    sessions,
    sessionsError,
    activeId,
    activeThread,
    sending: activeId !== null && sendingIds.includes(activeId),
    creating,
    notice,
    dismissNotice: () => setNotice(null),
    newChat,
    selectSession,
    removeSession,
    send,
  };
}
