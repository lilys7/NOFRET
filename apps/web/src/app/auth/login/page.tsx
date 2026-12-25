"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useState } from "react";
import type { UserResponse } from "@nofret/api-types";
import { api } from "@/lib/api";

export default function LoginPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const login = useMutation({
    mutationFn: () =>
      api<UserResponse>("/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["auth-me"] });
      router.push("/library");
    },
  });

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    login.mutate();
  }

  return (
    <main className="mx-auto w-full max-w-md flex-1 px-6 py-16">
      <h1 className="text-3xl text-text">Log in</h1>
      <p className="mt-3 text-sm text-muted">Use the email and password for your NOFRET account.</p>
      <form onSubmit={onSubmit} className="mt-8 flex flex-col gap-4">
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
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            className="mt-2 h-12 w-full rounded-md border border-secondary bg-surface px-4 text-text outline-none"
          />
        </label>
        {login.error ? <p className="text-sm text-accent">{login.error.message}</p> : null}
        <button
          type="submit"
          disabled={login.isPending}
          className="h-12 rounded-md bg-accent px-5 text-sm font-medium text-background"
        >
          {login.isPending ? "Signing in…" : "Log in"}
        </button>
      </form>
      <p className="mt-6 text-sm text-muted">
        Need an account?{" "}
        <Link href="/auth/register" className="text-accent hover:underline">
          Sign up
        </Link>
      </p>
    </main>
  );
}
