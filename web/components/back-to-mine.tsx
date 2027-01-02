"use client";

import Link from "next/link";

import { useAuth } from "@/lib/auth";

/** The way back from a link's page, for a joiner who is signed in. */
export function BackToMine() {
  const { session } = useAuth();
  if (!session) return null;
  return (
    <Link href="/" className="mt-2 text-sm font-semibold text-accent hover:underline">
      Back to my page
    </Link>
  );
}
