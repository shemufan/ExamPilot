import { afterEach, describe, expect, it, vi } from "vitest";
import type { components } from "../../src/types/api.generated";
import { loginRequest } from "../fixtures/session";
import { createApiClient } from "../../src/api/client";
import { useCourses } from "../../src/workspace/courses";
import {
  changePassword,
  clearSession,
  loginAccount,
  logoutAccount,
  useSession,
} from "../../src/workspace/session";

afterEach(() => {
  vi.unstubAllGlobals();
  clearSession();
});

describe("session and JSON/DELETE transport", () => {
  it("propagates API-02 validation errors without creating a session", async () => {
    const invalid = { ...loginRequest, username: "s1" };
    const fetchMock = vi.fn().mockResolvedValueOnce(
      Response.json(
        {
          error: {
            code: "INVALID_INPUT",
            message: "输入无效",
            details: {},
            retryable: false,
            requestId: "req_invalid_user",
          },
        } satisfies components["schemas"]["ErrorResponse"],
        { status: 422 },
      ),
    );
    vi.stubGlobal("fetch", fetchMock);
    await expect(loginAccount(invalid)).rejects.toMatchObject({
      status: 422,
      code: "INVALID_INPUT",
      requestId: "req_invalid_user",
    });
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/sessions",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify(invalid),
      }),
    );
    const { user, csrfToken } = useSession();
    expect(user.value).toBeNull();
    expect(csrfToken.value).toBe("");
  });

  it("handles 204 No Content and forwards CSRF + delete headers", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(null, { status: 204 }))
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ deleted: true }), { status: 200 }),
      );
    vi.stubGlobal("fetch", fetchMock);
    const client = createApiClient(false);

    expect(await client.delete("/sessions/current", "csrf_1")).toBeUndefined();
    const deleteRes = await client.delete<{ deleted: boolean }>(
      "/courses/c1",
      "csrf_1",
      { "X-Delete-Token": "del_tok", "Idempotency-Key": "idem_1" },
    );
    expect(deleteRes).toEqual({ deleted: true });

    const secondHeaders = fetchMock.mock.calls[1][1].headers as Headers;
    expect(secondHeaders.get("X-CSRF-Token")).toBe("csrf_1");
    expect(secondHeaders.get("X-Delete-Token")).toBe("del_tok");
    expect(secondHeaders.get("Idempotency-Key")).toBe("idem_1");
  });

  it("stores CSRF in memory on login and clears memory on password change and logout", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            user: {
              id: "u1",
              username: "student01",
              nickname: "同学",
              revision: 1,
            },
            csrfToken: "csrf_mem_01",
            idleTimeoutSeconds: 1800,
            absoluteTimeoutSeconds: 86400,
          }),
          { status: 200 },
        ),
      )
      .mockResolvedValueOnce(new Response(null, { status: 204 }))
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            user: {
              id: "u1",
              username: "student01",
              nickname: "同学",
              revision: 1,
            },
            csrfToken: "csrf_mem_02",
            idleTimeoutSeconds: 1800,
            absoluteTimeoutSeconds: 86400,
          }),
          { status: 200 },
        ),
      )
      .mockResolvedValueOnce(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);

    const { user, csrfToken } = useSession();
    await loginAccount({ username: "student01", password: "Password123!" });
    expect(user.value?.username).toBe("student01");
    expect(csrfToken.value).toBe("csrf_mem_01");

    await changePassword({
      currentPassword: "Password123!",
      newPassword: "NewPassword123!",
      confirmPassword: "NewPassword123!",
    });
    expect(user.value).toBeNull();
    expect(csrfToken.value).toBe("");

    await loginAccount({ username: "student01", password: "NewPassword123!" });
    const { courses } = useCourses();
    courses.value = [
      {
        id: "c_private",
        name: "私有课程",
        description: "",
        examAt: null,
        priority: 3,
        revision: 1,
        diagnosticDecision: "undecided",
      },
    ];
    await logoutAccount();
    expect(user.value).toBeNull();
    expect(csrfToken.value).toBe("");
    expect(courses.value).toEqual([]);
  });
});
