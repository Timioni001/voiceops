/** Typed client for every /api/* endpoint. Throws ApiError with the
 *  server's message so the UI can show what happened and how to fix it. */
import type {
  AuditEvent,
  ChatResponse,
  CitationDetail,
  Conversation,
  GitHubSyncResult,
  OpsEvent,
  SamplesResult,
  StatusResponse,
  SystemsResponse,
  TranscriptExport,
} from "./types";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

interface ApiErrorBody {
  error?: { code?: string; message?: string };
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, init);
  } catch {
    throw new ApiError(
      0,
      "network_error",
      "Could not reach VoiceOps. Check your connection and try again.",
    );
  }
  let body: unknown = null;
  try {
    body = await res.json();
  } catch {
    body = null;
  }
  if (!res.ok) {
    const err = (body as ApiErrorBody | null)?.error;
    throw new ApiError(
      res.status,
      err?.code ?? "request_failed",
      err?.message ?? `Request failed (${res.status}).`,
    );
  }
  return body as T;
}

function jsonInit(method: string, payload?: unknown): RequestInit {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: payload === undefined ? undefined : JSON.stringify(payload),
  };
}

export const api = {
  status(): Promise<StatusResponse> {
    return request<StatusResponse>("/api/status");
  },
  systems(): Promise<SystemsResponse> {
    return request<SystemsResponse>("/api/systems");
  },
  events(limit = 50): Promise<{ events: OpsEvent[]; count: number }> {
    return request<{ events: OpsEvent[]; count: number }>(
      `/api/events?limit=${limit}`,
    );
  },
  deleteEvent(
    eventId: string,
  ): Promise<{ deleted: string; events_indexed: number }> {
    return request(
      `/api/events/${encodeURIComponent(eventId)}`,
      jsonInit("DELETE"),
    );
  },
  chat(
    question: string,
    opts: {
      conversationId?: string | null;
      inputType?: "text" | "voice";
      speak?: boolean;
    },
  ): Promise<ChatResponse> {
    return request<ChatResponse>(
      "/api/chat",
      jsonInit("POST", {
        question,
        conversation_id: opts.conversationId ?? null,
        input_type: opts.inputType ?? "text",
        speak: opts.speak ?? false,
      }),
    );
  },
  conversations(search?: string): Promise<{ conversations: Conversation[] }> {
    const q = search ? `?search=${encodeURIComponent(search)}` : "";
    return request<{ conversations: Conversation[] }>(
      `/api/conversations?limit=50${q}`,
    );
  },
  conversation(id: string): Promise<Conversation> {
    return request<Conversation>(
      `/api/conversations/${encodeURIComponent(id)}`,
    );
  },
  deleteConversation(id: string): Promise<{ deleted: string }> {
    return request(
      `/api/conversations/${encodeURIComponent(id)}`,
      jsonInit("DELETE"),
    );
  },
  citation(id: string): Promise<CitationDetail> {
    return request<CitationDetail>(`/api/citations/${encodeURIComponent(id)}`);
  },
  transcribe(blob: Blob): Promise<{ transcript: string }> {
    return fetch("/api/voice/transcribe", {
      method: "POST",
      headers: { "Content-Type": blob.type || "audio/webm" },
      body: blob,
    }).then(async (res) => {
      const body = (await res.json().catch(() => null)) as ApiErrorBody | null;
      if (!res.ok) {
        throw new ApiError(
          res.status,
          body?.error?.code ?? "transcription_error",
          body?.error?.message ?? "Transcription failed.",
        );
      }
      return body as unknown as { transcript: string };
    });
  },
  speak(text: string): Promise<Blob> {
    return fetch("/api/voice/speak", jsonInit("POST", { text })).then(
      async (res) => {
        if (!res.ok) {
          const body = (await res
            .json()
            .catch(() => null)) as ApiErrorBody | null;
          throw new ApiError(
            res.status,
            body?.error?.code ?? "tts_error",
            body?.error?.message ?? "Could not speak that answer.",
          );
        }
        return res.blob();
      },
    );
  },
  activity(limit = 100): Promise<{ events: AuditEvent[] }> {
    return request<{ events: AuditEvent[] }>(`/api/activity?limit=${limit}`);
  },
  transcripts(limit = 50): Promise<{ exports: TranscriptExport[] }> {
    return request<{ exports: TranscriptExport[] }>(
      `/api/transcripts?limit=${limit}`,
    );
  },
  retryTranscripts(): Promise<{ results: unknown }> {
    return request("/api/transcripts/sync", jsonInit("POST"));
  },
  loadSamples(): Promise<SamplesResult> {
    return request<SamplesResult>("/api/samples", jsonInit("POST"));
  },
  removeSamples(): Promise<SamplesResult> {
    return request<SamplesResult>("/api/samples", jsonInit("DELETE"));
  },
  syncGitHub(): Promise<GitHubSyncResult> {
    return request<GitHubSyncResult>("/api/github/sync", jsonInit("POST"));
  },
  login(password: string): Promise<{ authenticated: boolean }> {
    return request("/api/auth/login", jsonInit("POST", { password }));
  },
  logout(): Promise<{ authenticated: boolean }> {
    return request("/api/auth/logout", jsonInit("POST"));
  },
};

export function formatTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString();
  } catch {
    return iso;
  }
}
