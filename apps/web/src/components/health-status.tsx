"use client";

import { useQuery } from "@tanstack/react-query";
import type { ReadyResponse } from "@nofret/api-types";

async function fetchReady(): Promise<ReadyResponse> {
  const response = await fetch("/api/health/ready");
  const body = (await response.json()) as ReadyResponse;
  return body;
}

export function HealthStatus() {
  const query = useQuery({
    queryKey: ["health-ready"],
    queryFn: fetchReady,
    refetchInterval: 15000,
  });

  if (query.isLoading) {
    return <p className="text-sm text-muted">Checking API readiness…</p>;
  }
  if (query.isError || !query.data) {
    return <p className="text-sm text-muted">API is unreachable.</p>;
  }

  const checks = Object.entries(query.data.checks);
  return (
    <div className="rounded-lg border border-secondary bg-surface p-4">
      <p className="text-sm text-text">
        API status: <span className="text-accent">{query.data.status}</span>
      </p>
      <ul className="mt-3 space-y-1 text-sm text-muted">
        {checks.map(([name, check]) => (
          <li key={name}>
            {name}: {check.status}
            {check.detail ? ` (${check.detail})` : ""}
          </li>
        ))}
      </ul>
    </div>
  );
}
