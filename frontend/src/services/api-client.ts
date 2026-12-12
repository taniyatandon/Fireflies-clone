import axios, { AxiosError } from "axios";

import type { ApiErrorPayload } from "@/types/api";

export const apiClient = axios.create({
  baseURL: "/api",
  timeout: 15000,
  headers: {
    "Content-Type": "application/json",
  },
});

apiClient.interceptors.response.use(
  (response) => response,
  (error: AxiosError<ApiErrorPayload>) => {
    const detail = error.response?.data?.detail;
    const message =
      typeof detail === "string" && detail.trim().length > 0
        ? detail
        : error.message || "An unexpected API error occurred.";

    return Promise.reject(new Error(message));
  },
);
