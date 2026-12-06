import { createApiClient } from "./client";
import type { DatabaseHealthResponse, HealthResponse } from "../types/health";

export const mockEnabled = import.meta.env.VITE_USE_MOCK === "true";

if (import.meta.env.PROD && mockEnabled) {
  throw new Error("生产构建禁止启用 Mock");
}

const client = createApiClient(mockEnabled);
export const apiClient = createApiClient(false);
export const checkApiHealth = () => client.get<HealthResponse>("/health");
export const checkDatabaseHealth = () =>
  client.get<DatabaseHealthResponse>("/health/db");
