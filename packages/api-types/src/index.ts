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
