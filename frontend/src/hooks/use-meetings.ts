"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  createMeeting,
  deleteMeeting,
  fetchMeetingDetail,
  fetchMeetings,
  patchMeeting,
  regenerateMeetingNotes,
  uploadMeeting,
} from "@/services/meetings.service";
import type {
  MeetingCreatePayload,
  MeetingPatchPayload,
  MeetingsQueryParams,
} from "@/types/api";

export function useMeetingsQuery(params: MeetingsQueryParams) {
  return useQuery({
    queryKey: ["meetings", params],
    queryFn: () => fetchMeetings(params),
  });
}

export function useMeetingDetailQuery(id: number) {
  return useQuery({
    queryKey: ["meeting", id],
    queryFn: () => fetchMeetingDetail(id),
    enabled: Number.isFinite(id) && id > 0,
    retry: false,
  });
}

export function useCreateMeetingMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: MeetingCreatePayload) => createMeeting(payload),
    onSuccess: (created) => {
      queryClient.invalidateQueries({ queryKey: ["meetings"] });
      queryClient.setQueryData(["meeting", created.id], created);
    },
  });
}

export function useUploadMeetingMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (formData: FormData) => uploadMeeting(formData),
    onSuccess: (created) => {
      queryClient.invalidateQueries({ queryKey: ["meetings"] });
      queryClient.setQueryData(["meeting", created.id], created);
    },
  });
}

export function usePatchMeetingMutation(meetingId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: MeetingPatchPayload) => patchMeeting(meetingId, payload),
    onSuccess: (updated) => {
      queryClient.setQueryData(["meeting", meetingId], updated);
      queryClient.invalidateQueries({ queryKey: ["meetings"] });
    },
  });
}

export function useDeleteMeetingMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => deleteMeeting(id),
    onSuccess: (_res, id) => {
      void queryClient.cancelQueries({ queryKey: ["meeting", id] });
      queryClient.invalidateQueries({ queryKey: ["meetings"] });
    },
  });
}

export function useRegenerateMeetingMutation(meetingId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => regenerateMeetingNotes(meetingId),
    onSuccess: (updated) => {
      queryClient.setQueryData(["meeting", meetingId], updated);
      queryClient.invalidateQueries({ queryKey: ["meetings"] });
    },
  });
}
