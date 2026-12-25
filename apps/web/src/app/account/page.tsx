"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useState } from "react";
import type { UserResponse } from "@nofret/api-types";
import { api } from "@/lib/api";

async function fetchMe(): Promise<UserResponse> {
  return api<UserResponse>("/auth/me");
}

export default function AccountPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const me = useQuery({ queryKey: ["auth-me"], queryFn: fetchMe, retry: false });
  const [displayName, setDisplayName] = useState<string | null>(null);
  const [password, setPassword] = useState("");
  const profileName = displayName ?? me.data?.display_name ?? "";

  const save = useMutation({
    mutationFn: () =>
      api<UserResponse>("/auth/me", {
        method: "PATCH",
        body: JSON.stringify({ display_name: profileName }),
      }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["auth-me"] });
    },
  });

  const logout = useMutation({
    mutationFn: () => api<{ status: string }>("/auth/logout", { method: "POST" }),
    onSuccess: async () => {
      queryClient.setQueryData(["auth-me"], null);
      await queryClient.invalidateQueries({ queryKey: ["auth-me"] });
      router.push("/");
    },
  });

  const remove = useMutation({
    mutationFn: () =>
      api<{ status: string }>("/auth/me", {
        method: "DELETE",
        body: JSON.stringify({ password }),
      }),
    onSuccess: async () => {
      queryClient.setQueryData(["auth-me"], null);
      await queryClient.invalidateQueries({ queryKey: ["auth-me"] });
      router.push("/");
    },
  });

  if (me.isLoading) {
    return <main className="mx-auto w-full max-w-md flex-1 px-6 py-16 text-muted">Loading account…</main>;
  }
  if (me.isError || !me.data) {
    return (
      <main className="mx-auto w-full max-w-md flex-1 px-6 py-16">
        <h1 className="text-3xl text-text">Account</h1>
        <p className="mt-4 text-muted">
          <Link href="/auth/login" className="text-accent hover:underline">
            Log in
          </Link>{" "}
          to manage your account.
        </p>
      </main>
    );
  }

  function onSave(event: FormEvent) {
    event.preventDefault();
    save.mutate();
  }

  function onDelete(event: FormEvent) {
    event.preventDefault();
    remove.mutate();
  }

  return (
    <main className="mx-auto w-full max-w-md flex-1 px-6 py-16">
      <h1 className="text-3xl text-text">Account</h1>
      <p className="mt-3 text-sm text-muted">{me.data.email}</p>
      <form onSubmit={onSave} className="mt-8 flex flex-col gap-4">
        <label className="text-sm text-muted">
          Display name
          <input
            value={profileName}
            onChange={(event) => setDisplayName(event.target.value)}
            className="mt-2 h-12 w-full rounded-md border border-secondary bg-surface px-4 text-text outline-none"
          />
        </label>
        {save.error ? <p className="text-sm text-accent">{save.error.message}</p> : null}
        {save.isSuccess ? <p className="text-sm text-accent">Profile saved.</p> : null}
        <button type="submit" className="h-12 rounded-md bg-accent px-5 text-sm font-medium text-background">
          Save profile
        </button>
      </form>
      <button
        type="button"
        onClick={() => logout.mutate()}
        className="mt-6 text-sm text-accent hover:underline"
      >
        Log out
      </button>
      <form onSubmit={onDelete} className="mt-12 flex flex-col gap-4 border-t border-secondary/60 pt-8">
        <h2 className="text-lg text-text">Delete account</h2>
        <p className="text-sm text-muted">This removes your account, sessions, and library.</p>
        <input
          type="password"
          required
          placeholder="Confirm password"
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          className="h-12 rounded-md border border-secondary bg-surface px-4 text-text outline-none"
        />
        {remove.error ? <p className="text-sm text-accent">{remove.error.message}</p> : null}
        <button type="submit" className="h-12 rounded-md border border-secondary px-5 text-sm text-text">
          Delete account
        </button>
      </form>
    </main>
  );
}
