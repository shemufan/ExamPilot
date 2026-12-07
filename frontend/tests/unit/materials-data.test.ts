import { afterEach, describe, expect, it, vi } from "vitest";
import { listPages } from "../../src/features/materials/data";

afterEach(() => vi.unstubAllGlobals());

describe("material pages contract", () => {
  it("requests required fromPage and toPage within the 10-page API-20 limit", async () => {
    const fetchMock = vi.fn().mockImplementation(async (url: string) => {
      const parsed = new URL(url, "http://127.0.0.1");
      const fromPage = Number(parsed.searchParams.get("fromPage"));
      const toPage = Number(parsed.searchParams.get("toPage"));
      const pages = Array.from(
        { length: toPage - fromPage + 1 },
        (_, offset) => ({
          page: fromPage + offset,
          text: `page ${fromPage + offset}`,
          parsed: true,
        }),
      );
      return new Response(
        JSON.stringify({
          materialId: "mat_01",
          pages,
          totalPages: 12,
        }),
      );
    });
    vi.stubGlobal("fetch", fetchMock);

    const result = await listPages("mat_01", 12);

    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(fetchMock.mock.calls[0][0]).toBe(
      "/api/materials/mat_01/pages?fromPage=1&toPage=10",
    );
    expect(fetchMock.mock.calls[1][0]).toBe(
      "/api/materials/mat_01/pages?fromPage=11&toPage=12",
    );
    expect(result).toHaveLength(12);
    expect(result[0].page).toBe(1);
    expect(result[11].page).toBe(12);
  });

  it("probes page 1 first when total page count is unknown to avoid exceeding totalPages", async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          materialId: "mat_02",
          pages: [{ page: 1, text: "only page", parsed: true }],
          totalPages: 1,
        }),
      ),
    );
    vi.stubGlobal("fetch", fetchMock);

    const result = await listPages("mat_02");

    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls[0][0]).toBe(
      "/api/materials/mat_02/pages?fromPage=1&toPage=1",
    );
    expect(result).toHaveLength(1);
  });
});
