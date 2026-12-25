"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import type { UserResponse } from "@nofret/api-types";
import { api } from "@/lib/api";

const links = [
  { href: "/", label: "Home" },
  { href: "/search", label: "Search" },
  { href: "/library", label: "Library" },
  { href: "/upload", label: "Upload" },
];

async function fetchMe(): Promise<UserResponse | null> {
  try {
    return await api<UserResponse>("/auth/me");
  } catch {
    return null;
  }
}

export function Nav() {
  const me = useQuery({ queryKey: ["auth-me"], queryFn: fetchMe });
  const user = me.data ?? null;

  return (
    <header className="border-b border-secondary/60">
      <div className="mx-auto flex w-full max-w-5xl items-center justify-between px-6 py-4">
        <Link href="/" className="text-lg tracking-[0.2em] text-accent">
          NOFRET
        </Link>
        <nav className="flex items-center gap-6 text-sm text-muted">
          {links.map((link) => (
            <Link key={link.href} href={link.href} className="hover:text-text">
              {link.label}
            </Link>
          ))}
          {user ? (
            <Link href="/account" className="text-accent hover:underline">
              {user.display_name}
            </Link>
          ) : (
            <>
              <Link href="/auth/login" className="hover:text-text">
                Log in
              </Link>
              <Link href="/auth/register" className="text-accent hover:underline">
                Sign up
              </Link>
            </>
          )}
        </nav>
      </div>
    </header>
  );
}
