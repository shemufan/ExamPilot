import { mockRequest } from "../mocks";
import type { ErrorEnvelope } from "../types/health";
import { ApiError } from "./errors";

export { ApiError } from "./errors";

export function createApiClient(useMock: boolean) {
  async function request<ResponseType>(
    path: string,
    input: RequestInit = {},
    timeoutMs = 10000,
  ): Promise<ResponseType> {
    if (!path.startsWith("/") || path.startsWith("//")) {
      throw new Error("API 路径必须是相对路径");
    }
    if (useMock) {
      if (input.method && input.method !== "GET")
        throw new Error("此接口未配置写入 Mock。");
      return mockRequest<ResponseType>(path);
    }
    const headers = new Headers(input.headers);
    headers.set("Accept", "application/json");
    const response = await fetch(`/api${path}`, {
      ...input,
      credentials: "same-origin",
      headers,
      signal: AbortSignal.timeout(timeoutMs),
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
  }
  return {
    get<ResponseType>(path: string) {
      return request<ResponseType>(path);
    },
    postForm<ResponseType>(
      path: string,
      body: FormData,
      csrfToken: string,
      timeoutMs = 60000,
    ) {
      return request<ResponseType>(
        path,
        {
          method: "POST",
          body,
          headers: { "X-CSRF-Token": csrfToken },
        },
        timeoutMs,
      );
    },
  };
}
