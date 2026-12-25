/** health contract shared by the web app. generated openapi types arrive later. */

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
