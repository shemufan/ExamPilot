import { ApiError } from "../api/errors";

export async function mockRequest<ResponseType>(
  path: string,
): Promise<ResponseType> {
  if (path === "/health") {
    return { status: "ok", service: "exampilot-api" } as ResponseType;
  }
  throw new ApiError(path === "/health/db" ? 503 : 404, {
    code: path === "/health/db" ? "SERVICE_UNAVAILABLE" : "NOT_FOUND",
    message:
      path === "/health/db"
        ? "Mock 模式不验证数据库。"
        : "该 Mock 接口尚未实现。",
    details: {},
    retryable: false,
    requestId: "mock-request",
  });
}
