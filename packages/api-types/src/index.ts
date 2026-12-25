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
