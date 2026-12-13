export interface HealthResponse {
  status: string;
  app_name: string;
  environment: string;
  database: string;
}

export interface ApiErrorPayload {
  detail?: string;
}

export interface User {
  id: number;
  name: string;
  email: string;
  job_title: string;
  avatar_color: string;
  created_at: string;
}

export interface Channel {
  id: number;
  name: string;
  slug: string;
  visibility: string;
  description?: string | null;
}

export interface ChannelCreatePayload {
  name: string;
  description?: string | null;
}

export interface ChannelRef {
  slug: string;
  name: string;
}

export type MeetingSource = "notetaker" | "upload" | "desktop" | "extension";
export type TranscriptFormat = "plaintext" | "vtt" | "json";
export type SummarySource = "curated" | "extractive" | "llm";

export interface ParticipantSummary {
  id: number;
  name: string;
  avatar_color: string;
}

export interface Participant {
  id: number;
  name: string;
  email: string | null;
  role: "host" | "guest";
  avatar_color: string;
}

export interface ParticipantUpdateInput {
  id?: number | null;
  name: string;
  email?: string | null;
  role: "host" | "guest";
}

export interface MeetingSummary {
  overview: string;
  notes: string;
  source: SummarySource;
}

export interface SummaryPoint {
  id: number;
  text: string;
  position: number;
}

export interface Chapter {
  id: number;
  title: string;
  start_ms: number;
  body: string;
  position: number;
}

export interface ActionItem {
  id: number;
  text: string;
  due_date?: string | null;
  due_date_text?: string | null;
  due_date_status?: "confirmed" | "tentative" | "unresolved" | null;
  commitment_status?: string;
  source_segment_id?: number | null;
  source_start_ms?: number | null;
  completed: boolean;
  completed_at: string | null;
  assignee_id: number | null;
  assignee_label: string | null;
  display_assignee: string | null;
  position: number;
  created_at: string;
}

export interface TranscriptSegment {
  id: number;
  speaker_id: number | null;
  speaker_label: string;
  display_speaker: string;
  avatar_color: string;
  start_ms: number;
  end_ms: number;
  text: string;
  position: number;
}

export interface MeetingListItem {
  id: number;
  title: string;
  started_at: string;
  duration_seconds: number;
  source: MeetingSource;
  channel: ChannelRef;
  created_by: string;
  host_name: string | null;
  hosted_by_me: boolean;
  participants: ParticipantSummary[];
  overview_preview: string;
  topics: string[];
}

export interface MeetingDetail {
  id: number;
  title: string;
  started_at: string;
  duration_seconds: number;
  language: string;
  source: MeetingSource;
  audio_url: string | null;
  channel: ChannelRef;
  created_by: string;
  host_name: string | null;
  hosted_by_me: boolean;
  participants: Participant[];
  summary: MeetingSummary;
  key_points: SummaryPoint[];
  chapters: Chapter[];
  topics: string[];
  action_items: ActionItem[];
  segments: TranscriptSegment[];
  created_at: string;
  updated_at: string;
}

export interface SearchSnippet {
  segment_id: number;
  start_ms: number;
  speaker_label: string;
  text: string;
}

export interface SearchHit {
  id: number;
  title: string;
  started_at: string;
  duration_seconds: number;
  source: MeetingSource;
  channel: ChannelRef;
  created_by: string;
  host_name: string | null;
  hosted_by_me: boolean;
  overview_preview: string;
  topics: string[];
  match_type: "title" | "participant" | "transcript";
  snippet: SearchSnippet | null;
}

export interface MeetingsQueryParams {
  q?: string;
  participant?: string;
  date?: string;
  duration?: string;
  source?: string;
  channel?: string;
  hosted?: string;
  topic?: string;
  sort?: "newest" | "oldest";
}

export interface MeetingCreatePayload {
  title: string;
  started_at?: string;
  channel_slug: string;
  source: MeetingSource;
  language?: string;
  host_name?: string | null;
  participants: string[];
  transcript_format: TranscriptFormat;
  transcript: string;
}

export interface MeetingPatchPayload {
  title?: string;
  language?: string;
  channel_slug?: string;
  host_name?: string | null;
  participants?: ParticipantUpdateInput[];
}

export interface ActionItemCreatePayload {
  text: string;
  assignee_id?: number | null;
  assignee_label?: string | null;
}

export interface ActionItemPatchPayload {
  text?: string;
  assignee_id?: number | null;
  assignee_label?: string | null;
  completed?: boolean;
  position?: number;
}
