/** Typed shapes for every /api/* endpoint. No `any` anywhere. */

type Evidence = "strong" | "partial" | "conflicting" | "missing" | "cited";

export interface StatusResponse {
  service: string;
  read_only: boolean;
  auth_enabled: boolean;
  retrieval: string;
  local_index: boolean;
  indexed_events: number;
  sample_events: number;
  latest_event_time: string | null;
  monitored_sites: string[];
  github_connected: boolean;
}

export interface SystemCheck {
  name: string;
  url: string;
  status_code: number | null;
  ok: boolean;
  latency_ms: number;
  checked_at: string;
  error: string | null;
  event_id: string;
  summary: string;
  is_sample: boolean;
}

export interface SystemsResponse {
  systems: SystemCheck[];
  checked_at: string;
}

export interface OpsEvent {
  event_id: string;
  source: "github" | "fly" | "health";
  kind: "commit" | "deploy" | "status" | "health";
  repo: string | null;
  service: string | null;
  title: string;
  event_text: string;
  url: string | null;
  event_time: string;
  trace_id: string;
  synced_at: string;
  status: "live" | "deleted";
  is_sample: number | boolean;
}

export interface Citation {
  n: number;
  event_id: string;
  source: string;
  kind: string;
  title: string;
  url: string | null;
  event_time: string;
  trace_id: string;
  citation_id: string;
}

export interface CitationDetail extends Citation {
  message_id: string;
  event_text: string | null;
  event_available: boolean;
  warning?: string;
}

export interface ChatResponse {
  trace_id: string;
  conversation_id: string;
  message_id: string;
  answer: string;
  citations: Citation[];
  evidence: Evidence;
  grounded: boolean;
  events_indexed: number;
  transcript_export_id: string;
  guidance?: string;
  audio_base64?: string;
  audio_mime?: string;
  audio_error?: string;
}

export interface ConversationMessage {
  message_id: string;
  conversation_id: string;
  role: "user" | "assistant";
  content: string;
  input_type: "text" | "voice";
  created_at: string;
  citations: Citation[];
}

export interface Conversation {
  conversation_id: string;
  created_at: string;
  updated_at: string;
  status: string;
  title: string;
  message_count: number;
  messages?: ConversationMessage[];
}

export interface AuditEvent {
  event_id: string;
  trace_id: string;
  event_type: string;
  operation_status: string;
  source_id: string | null;
  timestamp: string;
  safe_metadata: Record<string, unknown>;
}

export interface TranscriptExport {
  export_id: string;
  conversation_id: string;
  message_id: string;
  trace_id: string;
  box_file_id: string | null;
  status: "pending" | "uploaded" | "failed";
  attempts: number;
  last_error: string | null;
  created_at: string;
  updated_at: string;
}

export interface SamplesResult {
  stored?: number;
  indexed?: number;
  errors?: Array<{ event_id: string; error: string }>;
  events_removed?: number;
  sites_removed?: number;
  events_indexed: number;
  sample_events: number;
  sample_site?: { name: string; url: string; kind: string };
}

export interface GitHubSyncResult {
  trace_id: string;
  repos_synced: number;
  commits_found: number;
  stored: number;
  indexed: number;
  errors: Array<{ event_id: string; error: string }>;
  events_indexed: number;
}

/** One chat message in the Ask thread. Assistant messages carry the full
 *  chat response so citations and audio stay attached. */
export interface ThreadMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations: Citation[];
  evidence: Evidence;
  grounded: boolean;
  audioBase64?: string;
  audioMime?: string;
  isError?: boolean;
}
