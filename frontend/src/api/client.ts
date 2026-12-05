import { mockRequest } from "../mocks";
import type { ErrorEnvelope } from "../types/health";
import { ApiError } from "./errors";

export { ApiError } from "./errors";

export function createApiClient(useMock: boolean) {
  return {
    async get<ResponseType>(path: string): Promise<ResponseType> {
      if (!path.startsWith("/") || path.startsWith("//")) {
        throw new Error("API 路径必须是相对路径");
      }
      if (useMock) return mockRequest<ResponseType>(path);
      const response = await fetch(`/api${path}`, {
        credentials: "same-origin",
        headers: { Accept: "application/json" },
        signal: AbortSignal.timeout(10000),
      });
      if (!response.ok) {
        let envelope: ErrorEnvelope;
        try {
          envelope = (await response.json()) as ErrorEnvelope;
          if (!envelope.error?.code) throw new Error("Missing error envelope");
        } catch {
          envelope = {
            error: {
              code: "SERVICE_UNAVAILABLE",
              message: "服务响应不可用，请稍后重试。",
              details: {},
              retryable: true,
              requestId: response.headers.get("X-Request-Id") || "",
            },
          };
        }
        throw new ApiError(response.status, envelope.error);
      }
      return (await response.json()) as ResponseType;
    },
  };
}
