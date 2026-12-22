"use client";

import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { splitTasks } from "@/lib/work";

/**
 * Open tasks, split into the reader's own and everyone else's. Some roles may not read tasks at all,
 * so polling stops on an error and each page decides whether that error matters.
 */
export function useTasks(refreshMs = 15_000) {
  const { session } = useAuth();
  const roles = session?.user.roles ?? [];
  const query = useQuery({
    queryKey: ["tasks"],
    queryFn: () => api.tasks(),
    enabled: Boolean(session),
    refetchInterval: ({ state }) => (state.status === "error" ? false : refreshMs),
  });
  const all = query.data ?? [];
  return { query, all, roles, ...splitTasks(all, roles) };
}
