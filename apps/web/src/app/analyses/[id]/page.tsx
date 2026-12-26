"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import type {
  Analysis,
  InstructionList,
  Transcript,
  UserResponse,
} from "@nofret/api-types";
import { api } from "@/lib/api";

const ACTIVE = new Set(["pending", "queued", "preprocessing", "analyzing"]);

async function fetchMe(): Promise<UserResponse | null> {
  try {
    return await api<UserResponse>("/auth/me");
  } catch {
    return null;
  }
}

export default function AnalysisPage() {
  const params = useParams<{ id: string }>();
  const me = useQuery({ queryKey: ["auth-me"], queryFn: fetchMe });
  const analysis = useQuery({
    queryKey: ["analysis", params.id],
    enabled: Boolean(me.data),
    queryFn: () => api<Analysis>(`/analyses/${params.id}`),
    refetchInterval: (query) => (ACTIVE.has(query.state.data?.status ?? "") ? 2000 : false),
  });
  const ready = Boolean(
    analysis.data && (analysis.data.status === "completed" || analysis.data.status === "completed_with_warnings"),
  );
  const transcript = useQuery({
    queryKey: ["analysis-transcript", params.id],
    enabled: ready,
    queryFn: () => api<Transcript>(`/analyses/${params.id}/transcript`),
  });
  const instructions = useQuery({
    queryKey: ["analysis-instructions", params.id],
    enabled: ready,
    queryFn: () => api<InstructionList>(`/analyses/${params.id}/instructions`),
  });

  if (me.isLoading || analysis.isLoading) {
    return <main className="mx-auto w-full max-w-5xl flex-1 px-6 py-16 text-muted">Loading analysis…</main>;
  }
  if (!me.data) {
    return (
      <main className="mx-auto w-full max-w-5xl flex-1 px-6 py-16">
        <h1 className="text-3xl text-text">Analysis</h1>
        <p className="mt-4 text-muted">
          <Link href="/auth/login" className="text-accent hover:underline">
            Log in
          </Link>{" "}
          to view this analysis.
        </p>
      </main>
    );
  }
  if (analysis.isError || !analysis.data) {
    return <main className="mx-auto w-full max-w-5xl flex-1 px-6 py-16 text-muted">Analysis not found.</main>;
  }

  return (
    <main className="mx-auto w-full max-w-5xl flex-1 px-6 py-16">
      <h1 className="text-3xl text-text">Speech analysis</h1>
      <p className="mt-3 text-sm text-muted">
        Status: {analysis.data.status}
        {analysis.data.speech_model ? ` · ${analysis.data.speech_provider}/${analysis.data.speech_model}` : ""}
      </p>
      {analysis.data.error ? <p className="mt-3 text-sm text-accent">{analysis.data.error}</p> : null}
      {analysis.data.warnings.length > 0 ? (
        <ul className="mt-4 space-y-2 text-sm text-muted">
          {analysis.data.warnings.map((warning) => (
            <li key={warning}>{warning}</li>
          ))}
        </ul>
      ) : null}
      <ul className="mt-6 space-y-2 text-sm text-muted">
        {analysis.data.pipelines.map((pipeline) => (
          <li key={pipeline.name}>
            {pipeline.name}: {pipeline.status}
            {pipeline.error ? ` · ${pipeline.error}` : ""}
          </li>
        ))}
      </ul>
      {ACTIVE.has(analysis.data.status) ? (
        <p className="mt-6 text-sm text-muted">Transcribing the uploaded recording. This can take a few minutes.</p>
      ) : null}

      {transcript.data ? (
        <section className="mt-10">
          <h2 className="text-xl text-text">Transcript</h2>
          <ul className="mt-4 space-y-3">
            {transcript.data.segments.map((segment) => (
              <li key={segment.segment_index} className="rounded-lg border border-secondary bg-surface p-4">
                <p className="text-xs text-muted">
                  {segment.start_seconds.toFixed(1)}s – {segment.end_seconds.toFixed(1)}s
                </p>
                <p className="mt-2 text-text">{segment.text}</p>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      {instructions.data ? (
        <section className="mt-10">
          <h2 className="text-xl text-text">Extracted instructions</h2>
          {instructions.data.items.length === 0 ? (
            <p className="mt-3 text-sm text-muted">No grounded instructions were found in this transcript.</p>
          ) : (
            <ul className="mt-4 space-y-3">
              {instructions.data.items.map((item) => (
                <li key={item.observation_key} className="rounded-lg border border-secondary bg-surface p-4">
                  <p className="text-text">
                    {item.type} · {item.t_start.toFixed(1)}s
                  </p>
                  <p className="mt-2 text-sm text-muted">{item.evidence}</p>
                </li>
              ))}
            </ul>
          )}
          {instructions.data.rejected_extractions.length > 0 ? (
            <p className="mt-4 text-sm text-muted">
              {instructions.data.rejected_extractions.length} extracted items were rejected because the quote was
              not in the transcript.
            </p>
          ) : null}
        </section>
      ) : null}
    </main>
  );
}
