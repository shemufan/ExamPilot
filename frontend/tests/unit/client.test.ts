import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, createApiClient } from "../../src/api/client";
import { mockRequest } from "../../src/mocks";

afterEach(() => vi.unstubAllGlobals());

describe("API transport", () => {
  it("sends same-origin credentials to the real API", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(
        new Response(
          JSON.stringify({ status: "ok", service: "exampilot-api" }),
        ),
      );
    vi.stubGlobal("fetch", fetchMock);
    const client = createApiClient(false);
    expect(await client.get("/health")).toEqual({
      status: "ok",
      service: "exampilot-api",
    });
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/health",
      expect.objectContaining({
        credentials: "same-origin",
      }),
    );
  });

  it("preserves structured error codes and request IDs", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            error: {
              code: "SERVICE_UNAVAILABLE",
              message: "数据库暂不可用。",
              details: {},
              retryable: true,
              requestId: "req_test",
            },
          }),
          { status: 503 },
        ),
      ),
    );
    await expect(
      createApiClient(false).get("/health/db"),
    ).rejects.toMatchObject({
      status: 503,
      code: "SERVICE_UNAVAILABLE",
      requestId: "req_test",
    });
  });

  it("only enables explicitly requested mock transport", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    expect(await createApiClient(true).get("/health")).toEqual({
      status: "ok",
      service: "exampilot-api",
    });
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("sends multipart files with CSRF and lets the browser set the boundary", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(
        new Response(JSON.stringify({ jobs: [] }), { status: 202 }),
      );
    vi.stubGlobal("fetch", fetchMock);
    const form = new FormData();
    form.set("idempotencyKey", "sample-key");
    await createApiClient(false).postForm(
      "/courses/os/materials",
      form,
      "test-csrf",
    );
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/courses/os/materials",
      expect.objectContaining({
        method: "POST",
        body: form,
        credentials: "same-origin",
      }),
    );
    const headers = fetchMock.mock.calls[0][1].headers as Headers;
    expect(headers.get("X-CSRF-Token")).toBe("test-csrf");
    expect(headers.has("Content-Type")).toBe(false);
  });

  it("does not pretend that mock database or business APIs exist", async () => {
    await expect(mockRequest("/health/db")).rejects.toBeInstanceOf(ApiError);
    await expect(mockRequest("/courses")).rejects.toMatchObject({
      code: "NOT_FOUND",
    });
  });
});
