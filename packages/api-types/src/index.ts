/** shared api contracts. generated openapi types arrive later. */

export type LiveResponse = {
  status: "ok";
  service: string;
};

export type CheckResult = {
  status: "ok" | "error";
  detail: string | null;
};

export type ReadyResponse = {
  status: "ok" | "error";
  checks: Record<string, CheckResult>;
};

export type UserResponse = {
  id: string;
  email: string;
  display_name: string;
  created_at: string;
};

export type LibraryItem = {
  id: string;
  title: string;
  notes: string | null;
  created_at: string;
  updated_at: string;
};

export type LibraryListResponse = {
  items: LibraryItem[];
};

export type Tutorial = {
  id: string;
  youtube_video_id: string;
  song_id: string | null;
  title: string;
  channel_id: string;
  channel_title: string;
  description: string | null;
  thumbnail_url: string | null;
  duration_seconds: number | null;
  embeddable: boolean;
  published_at: string | null;
  embed_url: string | null;
};

export type SearchResponse = {
  query: string;
  kind: "song" | "artist" | "creator";
  items: Tutorial[];
  next_page_token: string | null;
  prev_page_token: string | null;
};

export type UploadCreate = {
  id: string;
  status: string;
  upload: { url: string; fields: Record<string, string> };
  expires_in: number;
};

export type UploadComplete = {
  id: string;
  status: string;
  duration_seconds: number | null;
  rejection_reason: string | null;
};

export type Analysis = {
  id: string;
  media_asset_id: string;
  tutorial_id: string | null;
  status: string;
  error: string | null;
  ir_schema_version: string;
  speech_provider: string | null;
  speech_model: string | null;
  llm_provider: string | null;
  llm_model: string | null;
  audio_provider: string | null;
  audio_model: string | null;
  tempo_bpm: number | null;
  warnings: string[];
  rejected_extractions: string[];
  pipelines: Array<{
    name: string;
    status: string;
    provider: string | null;
    model: string | null;
    error: string | null;
    notes: string[];
    duration_seconds: number | null;
  }>;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
};

export type Transcript = {
  analysis_id: string;
  speech_provider: string | null;
  speech_model: string | null;
  segments: Array<{
    segment_index: number;
    start_seconds: number;
    end_seconds: number;
    text: string;
    words: Array<{ start: number; end: number; text: string; probability: number | null }>;
  }>;
};

export type InstructionList = {
  analysis_id: string;
  items: Array<{
    observation_key: string;
    type: string;
    source: string;
    method: string;
    extractor_model: string | null;
    segment_index: number;
    t_start: number;
    t_end: number;
    evidence: string;
    payload: Record<string, unknown>;
  }>;
  rejected_extractions: string[];
};

export type SetupTimeline = {
  analysis_id: string;
  duration_seconds: number;
  tuning_name: string;
  tuning_status: string;
  capo: number;
  capo_status: string;
  changes: boolean;
  windows: Array<{
    start_seconds: number;
    end_seconds: number;
    tuning_name: string;
    tuning_open_midi: number[];
    capo: number;
    tuning_status: string;
    capo_status: string;
    instruction_ids: string[];
    evidence: string[];
  }>;
  conflicts: string[];
};

export type AudioAnalysis = {
  analysis_id: string;
  audio_provider: string | null;
  audio_model: string | null;
  tempo_bpm: number | null;
  beat_times: number[];
  onset_times: number[];
  notes: Array<{
    start_seconds: number;
    end_seconds: number;
    pitch_midi: number;
    pitch_name: string;
    amplitude: number;
  }>;
  chords: Array<{
    start_seconds: number;
    end_seconds: number;
    label: string;
    score: number;
  }>;
  patterns: Array<{
    pitches: number[];
    pitch_names: string[];
    starts: number[];
    occurrences: number;
  }>;
};

export type VisionAnalysis = {
  analysis_id: string;
  vision_provider: string | null;
  vision_model: string | null;
  suitable_for_tab: boolean;
  frames: Array<{
    frame_index: number;
    frame_time: number;
    suitable_for_tab: boolean;
    payload: {
      t?: number;
      detections?: Array<{ class_name: string; confidence: number }>;
      geometry?: { status?: string; geometry_confidence?: number; notes?: string[] } | null;
      fingers?: Array<{
        status: string;
        lane: number | null;
        string_number: number | null;
        visible_fret_index: number | null;
        contact: string;
      }>;
      capo?: { available: boolean; detected: boolean; reason: string };
      suitable_for_tab?: boolean;
    };
  }>;
};

export type Reconciliation = {
  analysis_id: string;
  schema_version: string;
  ir_schema_version: string;
  confidence: number;
  confidence_calibrated: boolean;
  needs_review: boolean;
  review_reasons: string[];
  validation_ok: boolean;
  vision_used_for_ranking: boolean;
  conflicts: Array<{ kind: string; description: string; t: number | null }>;
  missing_evidence: Array<{ source: string; reason: string; t: number | null }>;
  notes: Array<{
    start: number;
    pitch_midi: number;
    chosen_string: number | null;
    chosen_fret: number | null;
    margin: number | null;
    confidence: number;
    needs_review: boolean;
    review_reasons: string[];
    candidates: Array<{ string: number; fret: number; rank: number; score: number }>;
  }>;
  evidence_count: number;
  user_correction_ids: string[];
  arrangement_stored: boolean;
  warnings: string[];
};
