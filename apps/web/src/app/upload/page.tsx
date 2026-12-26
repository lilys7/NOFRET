"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { FormEvent, useState } from "react";
import type { Analysis, UploadComplete, UploadCreate, UserResponse } from "@nofret/api-types";
import { api } from "@/lib/api";

type UploadList = {
  items: Array<{
    id: string;
    original_filename: string;
    status: string;
    rejection_reason: string | null;
  }>;
};

type AnalysisList = {
  items: Analysis[];
};

async function fetchMe(): Promise<UserResponse | null> {
  try {
    return await api<UserResponse>("/auth/me");
  } catch {
    return null;
  }
}

export default function UploadPage() {
  const queryClient = useQueryClient();
  const me = useQuery({ queryKey: ["auth-me"], queryFn: fetchMe });
  const uploads = useQuery({
    queryKey: ["uploads"],
    enabled: Boolean(me.data),
    queryFn: () => api<UploadList>("/users/me/uploads"),
  });
  const analyses = useQuery({
    queryKey: ["analyses"],
    enabled: Boolean(me.data),
    queryFn: () => api<AnalysisList>("/users/me/analyses"),
  });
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
    onSuccess: async (body) => {
      if (body.status === "ready") {
        setReadyUploadId(body.id);
        setResult(`Upload ready. Duration ${Math.round(body.duration_seconds ?? 0)} seconds.`);
      } else {
        setReadyUploadId(null);
        setResult(body.rejection_reason ?? "upload was rejected");
      }
      await queryClient.invalidateQueries({ queryKey: ["uploads"] });
    },
  });

  const analyze = useMutation({
    mutationFn: (mediaAssetId: string) =>
      api<Analysis>("/analyses", {
        method: "POST",
        body: JSON.stringify({ media_asset_id: mediaAssetId }),
      }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["analyses"] });
    },
  });

  if (me.isLoading) {
    return <main className="mx-auto w-full max-w-5xl flex-1 px-6 py-16 text-muted">Loading…</main>;
  }
  if (!me.data) {
    return (
      <main className="mx-auto w-full max-w-5xl flex-1 px-6 py-16">
        <h1 className="text-3xl text-text">Upload</h1>
        <p className="mt-4 text-muted">
          <Link href="/auth/login" className="text-accent hover:underline">
            Log in
          </Link>{" "}
          to upload a recording you have the right to process.
        </p>
      </main>
    );
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    upload.mutate();
  }

  return (
    <main className="mx-auto w-full max-w-5xl flex-1 px-6 py-16">
      <h1 className="text-3xl text-text">Upload</h1>
      <p className="mt-3 max-w-2xl text-sm text-muted">
        Analysis uses only media you upload. YouTube is for finding and watching tutorials, not for
        downloading lesson audio or video.
      </p>
      <form onSubmit={onSubmit} className="mt-8 flex flex-col gap-4">
        <input
          type="file"
          accept="video/mp4,video/quicktime,video/webm,audio/mpeg,audio/wav,audio/mp4,audio/flac"
          onChange={(event) => setFile(event.target.files?.[0] ?? null)}
        />
        <label className="flex items-start gap-2 text-sm text-muted">
          <input type="checkbox" checked={rights} onChange={(event) => setRights(event.target.checked)} />
          I have the right to upload and process this recording.
        </label>
        {upload.error ? <p className="text-sm text-accent">{upload.error.message}</p> : null}
        {result ? <p className="text-sm text-accent">{result}</p> : null}
        <button type="submit" className="h-12 w-fit rounded-md bg-accent px-5 text-sm font-medium text-background">
          Upload recording
        </button>
      </form>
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
      <ul className="mt-10 space-y-3">
        {(uploads.data?.items ?? []).map((item) => (
          <li key={item.id} className="rounded-lg border border-secondary bg-surface p-4">
            <p className="text-text">{item.original_filename}</p>
            <p className="mt-1 text-sm text-muted">
              {item.status}
              {item.rejection_reason ? ` · ${item.rejection_reason}` : ""}
            </p>
            {item.status === "ready" ? (
              <button
                type="button"
                className="mt-3 text-sm text-accent hover:underline"
                onClick={() => analyze.mutate(item.id)}
              >
                Analyze recording
              </button>
            ) : null}
          </li>
        ))}
      </ul>
      <ul className="mt-10 space-y-3">
        {(analyses.data?.items ?? []).map((item) => (
          <li key={item.id} className="rounded-lg border border-secondary bg-surface p-4">
            <Link href={`/analyses/${item.id}`} className="text-accent hover:underline">
              Analysis {item.status}
            </Link>
          </li>
        ))}
      </ul>
    </main>
  );
}
