"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";

import {
  createActionItem,
  deleteActionItem,
  patchActionItem,
} from "@/services/action-items.service";
import type {
  ActionItemCreatePayload,
  ActionItemPatchPayload,
} from "@/types/api";

export function useCreateActionItemMutation(meetingId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: ActionItemCreatePayload) =>
      createActionItem(meetingId, payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["meeting", meetingId] });
    },
  });
}

export function usePatchActionItemMutation(meetingId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      itemId,
      payload,
    }: {
      itemId: number;
      payload: ActionItemPatchPayload;
    }) => patchActionItem(itemId, payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["meeting", meetingId] });
    },
  });
}

export function useDeleteActionItemMutation(meetingId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (itemId: number) => deleteActionItem(itemId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["meeting", meetingId] });
    },
  });
}
