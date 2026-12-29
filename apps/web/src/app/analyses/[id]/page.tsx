"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import type {
  Analysis,
  AudioAnalysis,
  InstructionList,
  Reconciliation,
  SetupTimeline,
  Transcript,
  UserResponse,
  VisionAnalysis,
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
  const audio = useQuery({
    queryKey: ["analysis-audio", params.id],
    enabled: ready,
    queryFn: () => api<AudioAnalysis>(`/analyses/${params.id}/audio`),
  });
  const setup = useQuery({
    queryKey: ["analysis-setup", params.id],
    enabled: ready,
    queryFn: () => api<SetupTimeline>(`/analyses/${params.id}/setup`),
  });
  const vision = useQuery({
    queryKey: ["analysis-vision", params.id],
    enabled: ready,
    queryFn: () => api<VisionAnalysis>(`/analyses/${params.id}/vision`),
  });
  const reconciliation = useQuery({
    queryKey: ["analysis-reconciliation", params.id],
    enabled: ready,
    queryFn: () => api<Reconciliation>(`/analyses/${params.id}/reconciliation`),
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

  const reviewNoteCount = reconciliation.data?.notes.filter((note) => note.needs_review).length ?? 0;

  return (
    <main className="mx-auto w-full max-w-5xl flex-1 px-6 py-16">
      <h1 className="text-3xl text-text">Analysis</h1>
      <p className="mt-3 text-sm text-muted">
        Status: {analysis.data.status}
        {analysis.data.speech_model ? ` · ${analysis.data.speech_provider}/${analysis.data.speech_model}` : ""}
        {analysis.data.audio_model ? ` · ${analysis.data.audio_provider}/${analysis.data.audio_model}` : ""}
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
        <p className="mt-6 text-sm text-muted">
          Transcribing speech, detecting notes, and sampling video frames. This can take a few minutes.
        </p>
      ) : null}

      {reconciliation.data ? (
        <section className="mt-10">
          <h2 className="text-xl text-text">Reconciliation</h2>
          <p className="mt-3 text-sm text-muted">
            {`Uncalibrated confidence ${reconciliation.data.confidence.toFixed(2)}. `}
            {reconciliation.data.needs_review ? "This analysis is marked for review. " : ""}
            {reconciliation.data.validation_ok
              ? "The stored arrangement passed playability checks. "
              : "The stored arrangement failed playability checks. "}
            Tabs are not rendered yet.
          </p>
          <p className="mt-2 text-sm text-muted">
            {reconciliation.data.vision_used_for_ranking
              ? "Vision contributed to fret ranking."
              : "Vision observations were kept and were not used to choose frets."}
          </p>
          {reconciliation.data.conflicts.length > 0 ? (
            <ul className="mt-4 space-y-2 text-sm text-muted">
              {reconciliation.data.conflicts.map((conflict) => (
                <li key={`${conflict.kind}-${conflict.description}`}>{conflict.description}</li>
              ))}
            </ul>
          ) : (
            <p className="mt-3 text-sm text-muted">No contradictory evidence was recorded.</p>
          )}
          {reconciliation.data.missing_evidence.length > 0 ? (
            <ul className="mt-4 space-y-2 text-sm text-muted">
              {reconciliation.data.missing_evidence.map((item) => (
                <li key={`${item.source}-${item.reason}`}>{item.reason}</li>
              ))}
            </ul>
          ) : null}
          {reviewNoteCount > 0 ? (
            <p className="mt-4 text-sm text-muted">
              {`${reviewNoteCount} ${reviewNoteCount === 1 ? "note is" : "notes are"} marked for review because the score is low or two fret positions are close.`}
            </p>
          ) : null}
        </section>
      ) : null}

      {setup.data ? (
        <section className="mt-10">
          <h2 className="text-xl text-text">Tuning and capo</h2>
          {setup.data.changes ? (
            <p className="mt-3 text-sm text-muted">
              The setup changes during this recording. Each stretch follows the last caught
              statement. A missed statement stays visible as carried.
            </p>
          ) : (
            <p className="mt-3 text-sm text-muted">
              {setup.data.tuning_name} · {setup.data.capo ? `capo ${setup.data.capo}` : "no capo"}
            </p>
          )}
          <ul className="mt-4 space-y-3">
            {setup.data.windows.map((window) => (
              <li
                key={`${window.start_seconds}-${window.end_seconds}-${window.capo}`}
                className="rounded-lg border border-secondary bg-surface p-4"
              >
                <p className="text-text">
                  {window.start_seconds.toFixed(1)}s – {window.end_seconds.toFixed(1)}s
                </p>
                <p className="mt-2 text-sm text-muted">
                  {window.tuning_name} ({window.tuning_status}) ·{" "}
                  {window.capo ? `capo ${window.capo}` : "no capo"} ({window.capo_status})
                </p>
                {window.evidence.length > 0 ? (
                  <p className="mt-2 text-sm text-muted">{window.evidence.join(" · ")}</p>
                ) : (
                  <p className="mt-2 text-sm text-muted">
                    No tuning or capo statement was caught for this stretch.
                  </p>
                )}
              </li>
            ))}
          </ul>
          {setup.data.conflicts.length > 0 ? (
            <ul className="mt-4 space-y-2 text-sm text-muted">
              {setup.data.conflicts.map((conflict) => (
                <li key={conflict}>{conflict}</li>
              ))}
            </ul>
          ) : null}
        </section>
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

      {audio.data ? (
        <section className="mt-10">
          <h2 className="text-xl text-text">Detected notes and chords</h2>
          <p className="mt-3 text-sm text-muted">
            {audio.data.notes.length} notes
            {audio.data.tempo_bpm ? ` · about ${Math.round(audio.data.tempo_bpm)} bpm` : ""}
            {` · ${audio.data.onset_times.length} onsets`}
          </p>
          {audio.data.chords.length > 0 ? (
            <ul className="mt-4 space-y-2 text-sm text-muted">
              {audio.data.chords.slice(0, 24).map((chord) => (
                <li key={`${chord.start_seconds}-${chord.label}`}>
                  {chord.label} · {chord.start_seconds.toFixed(1)}s – {chord.end_seconds.toFixed(1)}s
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-3 text-sm text-muted">No confident major or minor chord estimates.</p>
          )}
          <ul className="mt-4 space-y-2">
            {audio.data.notes.slice(0, 40).map((note) => (
              <li
                key={`${note.start_seconds}-${note.pitch_midi}`}
                className="rounded-lg border border-secondary bg-surface p-3 text-sm"
              >
                <span className="text-text">{note.pitch_name}</span>
                <span className="ml-2 text-muted">
                  {note.start_seconds.toFixed(2)}s – {note.end_seconds.toFixed(2)}s
                </span>
              </li>
            ))}
          </ul>
          {audio.data.notes.length > 40 ? (
            <p className="mt-3 text-sm text-muted">Showing the first 40 detected notes.</p>
          ) : null}
          {audio.data.patterns.length > 0 ? (
            <div className="mt-6">
              <h3 className="text-text">Repeated patterns</h3>
              <ul className="mt-3 space-y-2 text-sm text-muted">
                {audio.data.patterns.slice(0, 8).map((pattern) => (
                  <li key={`${pattern.pitch_names.join("-")}-${pattern.starts[0]}`}>
                    {pattern.pitch_names.join(" ")} · {pattern.occurrences} times
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </section>
      ) : null}

      {vision.data ? (
        <section className="mt-10">
          <h2 className="text-xl text-text">Vision observations</h2>
          <p className="mt-3 text-sm text-muted">
            {`${vision.data.frames.length} sampled frames${
              vision.data.vision_model
                ? ` · ${vision.data.vision_provider}/${vision.data.vision_model}`
                : ""
            }. These observations are not used to generate tab.`}
          </p>
          {vision.data.frames.length === 0 ? (
            <p className="mt-3 text-sm text-muted">
              No vision frames were stored. Audio-only uploads skip vision, and a missing local
              detector leaves this pipeline unavailable.
            </p>
          ) : (
            <ul className="mt-4 space-y-3">
              {vision.data.frames.slice(0, 12).map((frame) => {
                const detections = frame.payload.detections ?? [];
                const counts = detections.reduce<Record<string, number>>((acc, item) => {
                  acc[item.class_name] = (acc[item.class_name] ?? 0) + 1;
                  return acc;
                }, {});
                const fingers = frame.payload.fingers ?? [];
                return (
                  <li
                    key={frame.frame_index}
                    className="rounded-lg border border-secondary bg-surface p-4"
                  >
                    <p className="text-text">{frame.frame_time.toFixed(1)}s</p>
                    <p className="mt-2 text-sm text-muted">
                      {Object.entries(counts)
                        .map(([name, count]) => `${count} ${name}`)
                        .join(" · ") || "no detections"}
                    </p>
                    <p className="mt-2 text-sm text-muted">
                      geometry: {frame.payload.geometry?.status ?? "none"}
                      {fingers.length ? ` · ${fingers.length} finger observations` : ""}
                    </p>
                    {frame.payload.capo ? (
                      <p className="mt-2 text-sm text-muted">{frame.payload.capo.reason}</p>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          )}
          {vision.data.frames.length > 12 ? (
            <p className="mt-3 text-sm text-muted">Showing the first 12 sampled frames.</p>
          ) : null}
        </section>
      ) : null}
    </main>
  );
}
