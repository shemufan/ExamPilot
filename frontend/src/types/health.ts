export interface HealthResponse {
  status: "ok";
  service: "exampilot-api";
}

export interface DatabaseHealthResponse {
  status: "ok";
  database: "ok";
  pgvector: "ok";
}

export interface ErrorEnvelope {
  error: {
    code: string;
    message: string;
    details: Record<string, unknown>;
    retryable: boolean;
    requestId: string;
  };
}
