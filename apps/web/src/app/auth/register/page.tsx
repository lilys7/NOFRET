"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useState } from "react";
import type { UserResponse } from "@nofret/api-types";
import { api } from "@/lib/api";

export default function RegisterPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const register = useMutation({
    mutationFn: () =>
      api<UserResponse>("/auth/register", {
        method: "POST",
        body: JSON.stringify({
          email,
          password,
          display_name: displayName || null,
        }),
      }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["auth-me"] });
      router.push("/library");
    },
  });

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    register.mutate();
  }

  return (
    <main className="mx-auto w-full max-w-md flex-1 px-6 py-16">
      <h1 className="text-3xl text-text">Sign up</h1>
      <p className="mt-3 text-sm text-muted">
        Create an account to keep a private library. Password must be at least 10 characters.
      </p>
      <form onSubmit={onSubmit} className="mt-8 flex flex-col gap-4">
        <label className="text-sm text-muted">
          Display name
          <input
            value={displayName}
            onChange={(event) => setDisplayName(event.target.value)}
            className="mt-2 h-12 w-full rounded-md border border-secondary bg-surface px-4 text-text outline-none"
          />
        </label>
        <label className="text-sm text-muted">
          Email
          <input
            type="email"
            required
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            className="mt-2 h-12 w-full rounded-md border border-secondary bg-surface px-4 text-text outline-none"
          />
        </label>
        <label className="text-sm text-muted">
          Password
          <input
            type="password"
            required
            minLength={10}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            className="mt-2 h-12 w-full rounded-md border border-secondary bg-surface px-4 text-text outline-none"
          />
        </label>
        {register.error ? <p className="text-sm text-accent">{register.error.message}</p> : null}
        <button
          type="submit"
          disabled={register.isPending}
          className="h-12 rounded-md bg-accent px-5 text-sm font-medium text-background"
        >
          {register.isPending ? "Creating account…" : "Create account"}
        </button>
      </form>
      <p className="mt-6 text-sm text-muted">
        Already have an account?{" "}
        <Link href="/auth/login" className="text-accent hover:underline">
          Log in
        </Link>
      </p>
    </main>
  );
}
