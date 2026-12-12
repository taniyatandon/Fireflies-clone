"use client";

import { useQuery } from "@tanstack/react-query";

import { fetchHealth } from "@/services/health.service";

export function useHealthQuery() {
  return useQuery({
    queryKey: ["health"],
    queryFn: fetchHealth,
    retry: 1,
    refetchOnWindowFocus: false,
  });
}
