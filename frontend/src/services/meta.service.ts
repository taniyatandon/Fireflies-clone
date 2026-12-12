import { apiClient } from "@/services/api-client";
import type { Channel, SearchHit, User } from "@/types/api";

export async function fetchMe(): Promise<User> {
  const { data } = await apiClient.get<User>("/me");
  return data;
}

export async function fetchChannels(): Promise<Channel[]> {
  const { data } = await apiClient.get<Channel[]>("/channels");
  return data;
}

export async function searchMeetingsGlobal(q: string): Promise<SearchHit[]> {
  const { data } = await apiClient.get<SearchHit[]>("/search", {
    params: { q },
  });
  return data;
}
