"use client";

import { useQuery } from "@tanstack/react-query";

import {
  fetchChannels,
  fetchMe,
  searchMeetingsGlobal,
} from "@/services/meta.service";

export function useMeQuery() {
  return useQuery({
    queryKey: ["me"],
    queryFn: fetchMe,
    staleTime: 5 * 60_000,
  });
}

export function useChannelsQuery() {
  return useQuery({
    queryKey: ["channels"],
    queryFn: fetchChannels,
    staleTime: 5 * 60_000,
  });
}

export function useGlobalSearchQuery(q: string) {
  const trimmed = q.trim();
  return useQuery({
    queryKey: ["global-search", trimmed],
    queryFn: () => searchMeetingsGlobal(trimmed),
    enabled: trimmed.length > 0,
    staleTime: 10_000,
  });
}
