"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { FormEvent, useState } from "react";
import type { LibraryItem, LibraryListResponse, UserResponse } from "@nofret/api-types";
import { api } from "@/lib/api";

async function fetchMe(): Promise<UserResponse | null> {
  try {
    return await api<UserResponse>("/auth/me");
  } catch {
    return null;
  }
}

async function fetchLibrary(): Promise<LibraryListResponse> {
  return api<LibraryListResponse>("/users/me/library");
}

export default function LibraryPage() {
  const queryClient = useQueryClient();
  const me = useQuery({ queryKey: ["auth-me"], queryFn: fetchMe });
  const library = useQuery({
    queryKey: ["library"],
    queryFn: fetchLibrary,
    enabled: Boolean(me.data),
  });
  const [title, setTitle] = useState("");
  const [notes, setNotes] = useState("");

  const addItem = useMutation({
    mutationFn: () =>
      api<LibraryItem>("/users/me/library", {
        method: "POST",
        body: JSON.stringify({ title, notes: notes || null }),
      }),
    onSuccess: async () => {
      setTitle("");
      setNotes("");
      await queryClient.invalidateQueries({ queryKey: ["library"] });
    },
  });

  const removeItem = useMutation({
    mutationFn: (id: string) => api<{ status: string }>(`/users/me/library/${id}`, { method: "DELETE" }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["library"] });
    },
  });

  if (me.isLoading) {
    return <main className="mx-auto w-full max-w-5xl flex-1 px-6 py-16 text-muted">Loading library…</main>;
  }
  if (!me.data) {
    return (
      <main className="mx-auto w-full max-w-5xl flex-1 px-6 py-16">
        <h1 className="text-3xl text-text">Library</h1>
        <p className="mt-4 max-w-xl text-muted">
          Sign in to keep a private library. Saved songs and arrangements from later phases will
          appear here.
        </p>
        <Link href="/auth/login" className="mt-6 inline-block text-sm text-accent hover:underline">
          Log in
        </Link>
      </main>
    );
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    addItem.mutate();
  }

  return (
    <main className="mx-auto w-full max-w-5xl flex-1 px-6 py-16">
      <h1 className="text-3xl text-text">Library</h1>
      <p className="mt-3 max-w-xl text-sm text-muted">
        These items belong only to {me.data.display_name}. Other accounts cannot see them.
      </p>
      <form onSubmit={onSubmit} className="mt-8 grid gap-3 md:grid-cols-[1fr_1fr_auto]">
        <input
          required
          placeholder="Title"
          value={title}
          onChange={(event) => setTitle(event.target.value)}
          className="h-12 rounded-md border border-secondary bg-surface px-4 text-text outline-none"
        />
        <input
          placeholder="Notes"
          value={notes}
          onChange={(event) => setNotes(event.target.value)}
          className="h-12 rounded-md border border-secondary bg-surface px-4 text-text outline-none"
        />
        <button type="submit" className="h-12 rounded-md bg-accent px-5 text-sm font-medium text-background">
          Save
        </button>
      </form>
      {addItem.error ? <p className="mt-3 text-sm text-accent">{addItem.error.message}</p> : null}
      <ul className="mt-8 space-y-3">
        {(library.data?.items ?? []).map((item) => (
          <li key={item.id} className="flex items-start justify-between rounded-lg border border-secondary bg-surface p-4">
            <div>
              <p className="text-text">{item.title}</p>
              {item.notes ? <p className="mt-1 text-sm text-muted">{item.notes}</p> : null}
            </div>
            <button
              type="button"
              onClick={() => removeItem.mutate(item.id)}
              className="text-sm text-accent hover:underline"
            >
              Remove
            </button>
          </li>
        ))}
      </ul>
      {library.data && library.data.items.length === 0 ? (
        <p className="mt-8 text-sm text-muted">No saved items yet.</p>
      ) : null}
    </main>
  );
}
