"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { FormEvent, useState } from "react";
import type { Analysis, Tutorial, UploadComplete, UploadCreate, UserResponse } from "@nofret/api-types";
import { api } from "@/lib/api";

async function fetchMe(): Promise<UserResponse | null> {
  try {
    return await api<UserResponse>("/auth/me");
  } catch {
    return null;
  }
}

export default function TutorialPage() {
  const params = useParams<{ id: string }>();
  const tutorial = useQuery({
    queryKey: ["tutorial", params.id],
    queryFn: () => api<Tutorial>(`/tutorials/${params.id}`),
  });
  const me = useQuery({ queryKey: ["auth-me"], queryFn: fetchMe });
  const [file, setFile] = useState<File | null>(null);
  const [rights, setRights] = useState(false);
  const [result, setResult] = useState<string | null>(null);
  const [readyUploadId, setReadyUploadId] = useState<string | null>(null);

  const upload = useMutation({
    mutationFn: async () => {
      if (!file) {
        throw new Error("choose a recording to upload");
      }
      if (!rights) {
        throw new Error("confirm that you have the right to process this recording");
      }
      const created = await api<UploadCreate>("/uploads", {
        method: "POST",
        body: JSON.stringify({
          filename: file.name,
          content_type: file.type || "application/octet-stream",
          size_bytes: file.size,
          rights_attested: true,
          tutorial_id: params.id,
        }),
      });
      const form = new FormData();
      for (const [key, value] of Object.entries(created.upload.fields)) {
        form.append(key, value);
      }
      form.append("file", file);
      const stored = await fetch(created.upload.url, { method: "POST", body: form });
      if (!stored.ok) {
        throw new Error("could not store the uploaded file");
      }
      return api<UploadComplete>(`/uploads/${created.id}/complete`, { method: "POST" });
    },
    onSuccess: (body) => {
      if (body.status === "ready") {
        setReadyUploadId(body.id);
        setResult(`Upload ready. Duration ${Math.round(body.duration_seconds ?? 0)} seconds.`);
      } else {
        setReadyUploadId(null);
        setResult(body.rejection_reason ?? "upload was rejected");
      }
    },
  });

  const analyze = useMutation({
    mutationFn: (mediaAssetId: string) =>
      api<Analysis>("/analyses", {
        method: "POST",
        body: JSON.stringify({ media_asset_id: mediaAssetId }),
      }),
  });

  if (tutorial.isLoading) {
    return <main className="mx-auto w-full max-w-5xl flex-1 px-6 py-16 text-muted">Loading tutorial…</main>;
  }
  if (tutorial.isError || !tutorial.data) {
    return <main className="mx-auto w-full max-w-5xl flex-1 px-6 py-16 text-muted">Tutorial not found.</main>;
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    upload.mutate();
  }

  return (
    <main className="mx-auto w-full max-w-5xl flex-1 px-6 py-16">
      <h1 className="text-3xl text-text">{tutorial.data.title}</h1>
      <p className="mt-2 text-sm text-muted">{tutorial.data.channel_title}</p>
      {tutorial.data.embeddable && tutorial.data.embed_url ? (
        <iframe
          title={tutorial.data.title}
          src={tutorial.data.embed_url}
          className="mt-6 aspect-video w-full rounded-lg border border-secondary"
          allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
          allowFullScreen
        />
      ) : (
        <p className="mt-6 text-sm text-muted">This video cannot be embedded. Open it on YouTube instead.</p>
      )}
      <section className="mt-10 rounded-lg border border-secondary bg-surface p-5">
        <h2 className="text-xl text-text">Upload a recording you can analyze</h2>
        <p className="mt-2 text-sm text-muted">
          NOFRET does not download YouTube audio or video. Upload your own recording of this lesson.
          Timestamps line up only if your recording matches the video.
        </p>
        {!me.data ? (
          <p className="mt-4 text-sm">
            <Link href="/auth/login" className="text-accent hover:underline">
              Log in
            </Link>{" "}
            to upload.
          </p>
        ) : (
          <form onSubmit={onSubmit} className="mt-4 flex flex-col gap-4">
            <input
              type="file"
              accept="video/mp4,video/quicktime,video/webm,audio/mpeg,audio/wav,audio/mp4,audio/flac"
              onChange={(event) => setFile(event.target.files?.[0] ?? null)}
            />
            <label className="flex items-start gap-2 text-sm text-muted">
              <input
                type="checkbox"
                checked={rights}
                onChange={(event) => setRights(event.target.checked)}
              />
              I have the right to upload and process this recording.
            </label>
            {upload.error ? <p className="text-sm text-accent">{upload.error.message}</p> : null}
            {result ? <p className="text-sm text-accent">{result}</p> : null}
            <button type="submit" className="h-12 rounded-md bg-accent px-5 text-sm font-medium text-background">
              Upload recording
            </button>
          </form>
        )}
        {readyUploadId ? (
          <div className="mt-4">
            {analyze.error ? <p className="mb-2 text-sm text-accent">{analyze.error.message}</p> : null}
            <button
              type="button"
              className="h-12 rounded-md border border-accent px-5 text-sm text-accent"
              onClick={() => analyze.mutate(readyUploadId)}
            >
              Analyze recording
            </button>
            {analyze.data ? (
              <p className="mt-3 text-sm">
                <Link href={`/analyses/${analyze.data.id}`} className="text-accent hover:underline">
                  Open analysis
                </Link>
              </p>
            ) : null}
          </div>
        ) : null}
      </section>
    </main>
  );
}
