import type { components } from "../../src/types/api.generated";

type Schema = components["schemas"];

export const loginRequest = {
  username: "student01",
  password: "x".repeat(12),
} satisfies Schema["LoginRequest"];

export function loginResponse(csrfToken: string) {
  return Response.json({
    user: {
      id: "u1",
      username: loginRequest.username,
      nickname: "同学",
      revision: 1,
    },
    csrfToken,
    idleTimeoutSeconds: 1800,
    absoluteTimeoutSeconds: 86400,
  } satisfies Schema["LoginResponse"]);
}
