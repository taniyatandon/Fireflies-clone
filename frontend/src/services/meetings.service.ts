import { apiClient } from "@/services/api-client";
import type {
  MeetingCreatePayload,
  MeetingDetail,
  MeetingListItem,
  MeetingPatchPayload,
  MeetingsQueryParams,
} from "@/types/api";

export async function fetchMeetings(
  params: MeetingsQueryParams,
): Promise<MeetingListItem[]> {
  const cleanParams: Record<string, string> = {};
  for (const [key, value] of Object.entries(params)) {
    if (typeof value === "string" && value.trim().length > 0) {
      cleanParams[key] = value.trim();
    }
  }
  const { data } = await apiClient.get<MeetingListItem[]>("/meetings", {
    params: cleanParams,
  });
  return data;
}

export async function fetchMeetingDetail(id: number): Promise<MeetingDetail> {
  const { data } = await apiClient.get<MeetingDetail>(`/meetings/${id}`);
  return data;
}

export async function createMeeting(
  payload: MeetingCreatePayload,
): Promise<MeetingDetail> {
  const { data } = await apiClient.post<MeetingDetail>("/meetings", payload, {
    timeout: 60000,
  });
  return data;
}

export async function uploadMeeting(formData: FormData): Promise<MeetingDetail> {
  const { data } = await apiClient.post<MeetingDetail>(
    "/meetings/upload",
    formData,
    {
      headers: {
        "Content-Type": "multipart/form-data",
      },
      timeout: 60000,
    },
  );
  return data;
}

export async function patchMeeting(
  id: number,
  payload: MeetingPatchPayload,
): Promise<MeetingDetail> {
  const { data } = await apiClient.patch<MeetingDetail>(
    `/meetings/${id}`,
    payload,
  );
  return data;
}

export async function deleteMeeting(id: number): Promise<{ deleted: boolean; id: number }> {
  const { data } = await apiClient.delete<{ deleted: boolean; id: number }>(
    `/meetings/${id}`,
  );
  return data;
}

export async function regenerateMeetingNotes(id: number): Promise<MeetingDetail> {
  const { data } = await apiClient.post<MeetingDetail>(
    `/meetings/${id}/regenerate`,
    undefined,
    { timeout: 60000 },
  );
  return data;
}

export async function downloadMeetingExport(
  id: number,
  format: "md" | "txt",
): Promise<void> {
  const response = await apiClient.get<Blob>(`/meetings/${id}/export`, {
    params: { format },
    responseType: "blob",
  });

  const disposition = response.headers["content-disposition"] as
    | string
    | undefined;
  let filename = `meeting-${id}.${format}`;
  if (disposition) {
    const match = disposition.match(/filename="?([^"]+)"?/i);
    if (match?.[1]) {
      filename = match[1];
    }
  }

  const url = URL.createObjectURL(response.data);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}
