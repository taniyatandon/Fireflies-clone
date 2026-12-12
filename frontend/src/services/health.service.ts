import { apiClient } from "@/services/api-client";
import type { HealthResponse } from "@/types/api";

export async function fetchHealth(): Promise<HealthResponse> {
  const { data } = await apiClient.get<HealthResponse>("/health");
  return data;
}
