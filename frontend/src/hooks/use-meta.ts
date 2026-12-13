"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  createChannel,
  fetchChannels,
  fetchMe,
  searchMeetingsGlobal,
} from "@/services/meta.service";
import type { Channel, ChannelCreatePayload } from "@/types/api";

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

export function useCreateChannelMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: ChannelCreatePayload) => createChannel(payload),
    onSuccess: (created) => {
      queryClient.setQueryData<Channel[]>(["channels"], (prev) =>
        prev ? [...prev, created] : [created],
      );
      void queryClient.invalidateQueries({ queryKey: ["channels"] });
    },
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
