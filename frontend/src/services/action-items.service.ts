import { apiClient } from "@/services/api-client";
import type {
  ActionItem,
  ActionItemCreatePayload,
  ActionItemPatchPayload,
} from "@/types/api";

export async function createActionItem(
  meetingId: number,
  payload: ActionItemCreatePayload,
): Promise<ActionItem> {
  const { data } = await apiClient.post<ActionItem>(
    `/meetings/${meetingId}/action-items`,
    payload,
  );
  return data;
}

export async function patchActionItem(
  itemId: number,
  payload: ActionItemPatchPayload,
): Promise<ActionItem> {
  const { data } = await apiClient.patch<ActionItem>(
    `/action-items/${itemId}`,
    payload,
  );
  return data;
}

export async function deleteActionItem(
  itemId: number,
): Promise<{ deleted: boolean; id: number }> {
  const { data } = await apiClient.delete<{ deleted: boolean; id: number }>(
    `/action-items/${itemId}`,
  );
  return data;
}
