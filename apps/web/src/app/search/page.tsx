"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { FormEvent, Suspense, useState } from "react";
import Image from "next/image";
import type { SearchResponse } from "@nofret/api-types";
import { api } from "@/lib/api";

function formatDuration(seconds: number | null): string {
  if (seconds == null) {
    return "unknown length";
  }
  const minutes = Math.floor(seconds / 60);
  const rest = seconds % 60;
  return `${minutes}:${rest.toString().padStart(2, "0")}`;
}

function SearchResults() {
  const params = useSearchParams();
  const initial = params.get("q") ?? "";
  const [query, setQuery] = useState(initial);
  const [kind, setKind] = useState(params.get("kind") ?? "song");
  const [submitted, setSubmitted] = useState(initial);
  const [pageToken, setPageToken] = useState<string | null>(null);

  const search = useQuery({
    queryKey: ["tutorial-search", submitted, kind, pageToken],
    enabled: submitted.trim().length > 0,
    queryFn: () => {
      const searchParams = new URLSearchParams({ q: submitted, kind });
      if (pageToken) {
        searchParams.set("page_token", pageToken);
      }
      return api<SearchResponse>(`/tutorials/search?${searchParams.toString()}`);
    },
  });

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    setPageToken(null);
    setSubmitted(query.trim());
  }

  return (
    <main className="mx-auto w-full max-w-5xl flex-1 px-6 py-16">
      <h1 className="text-3xl text-text">Search</h1>
      <p className="mt-3 max-w-2xl text-sm text-muted">
        Find guitar tutorials on YouTube. Playback uses the official embed player. Analysis needs
        a recording you upload and have the right to process.
      </p>
      <form onSubmit={onSubmit} className="mt-8 flex flex-col gap-3 md:flex-row">
        <input
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Search a song, artist, or creator"
          className="h-12 flex-1 rounded-md border border-secondary bg-surface px-4 text-text outline-none"
        />
        <select
          value={kind}
          onChange={(event) => setKind(event.target.value)}
          className="h-12 rounded-md border border-secondary bg-surface px-4 text-text"
        >
          <option value="song">Song</option>
          <option value="artist">Artist</option>
          <option value="creator">Creator</option>
        </select>
        <button type="submit" className="h-12 rounded-md bg-accent px-5 text-sm font-medium text-background">
          Search
        </button>
      </form>
      {search.isError ? <p className="mt-6 text-sm text-accent">{search.error.message}</p> : null}
      <ul className="mt-8 space-y-4">
        {(search.data?.items ?? []).map((item) => (
          <li key={item.id} className="flex gap-4 rounded-lg border border-secondary bg-surface p-4">
            {item.thumbnail_url ? (
              <Image
                src={item.thumbnail_url}
                alt=""
                width={128}
                height={80}
                className="h-20 w-32 rounded object-cover"
              />
            ) : null}
            <div>
              <Link href={`/tutorials/${item.id}`} className="text-text hover:text-accent">
                {item.title}
              </Link>
              <p className="mt-1 text-sm text-muted">
                {item.channel_title} · {formatDuration(item.duration_seconds)}
              </p>
            </div>
          </li>
        ))}
      </ul>
      {search.data?.next_page_token ? (
        <button
          type="button"
          onClick={() => setPageToken(search.data?.next_page_token ?? null)}
          className="mt-6 text-sm text-accent hover:underline"
        >
          Next page
        </button>
      ) : null}
    </main>
  );
}

export default function SearchPage() {
  return (
    <Suspense fallback={<main className="px-6 py-16 text-muted">Loading search…</main>}>
      <SearchResults />
    </Suspense>
  );
}
