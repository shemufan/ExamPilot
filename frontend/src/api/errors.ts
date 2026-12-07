import type { ErrorEnvelope } from "../types/health";

export class ApiError extends Error {
  readonly code: string;
  readonly details: ErrorEnvelope["error"]["details"];
  readonly requestId: string;
  readonly retryable: boolean;

  constructor(
    readonly status: number,
    detail: ErrorEnvelope["error"],
  ) {
    super(detail.message);
    this.name = "ApiError";
    this.code = detail.code;
    this.details = detail.details ?? {};
    this.requestId = detail.requestId;
    this.retryable = detail.retryable;
  }
}
