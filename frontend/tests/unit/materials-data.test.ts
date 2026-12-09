import { afterEach, describe, expect, it, vi } from "vitest";
import {
  getSource,
  listPages,
  searchCourseSources,
  uploadDocuments,
} from "../../src/features/materials/data";

vi.mock("../../src/workspace/session", () => ({
  ensureCsrfToken: async () => "test-csrf",
}));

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

describe("material search contract", () => {
  it("sends the page offset and returns the browsable total", async () => {
    const page = { items: [], total: 6 };
    const fetchMock = vi
      .fn()
      .mockResolvedValue(new Response(JSON.stringify(page)));
    vi.stubGlobal("fetch", fetchMock);

    expect(await searchCourseSources("course_01", "SJF", 5)).toEqual(page);
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/courses/course_01/search",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ query: "SJF", limit: 5, offset: 5 }),
      }),
    );
    expect(
      new Headers(fetchMock.mock.calls[0][1].headers).get("X-CSRF-Token"),
    ).toBe("test-csrf");
  });

  it("rejects batches larger than 5 PDFs before sending multipart uploads", async () => {
    const files = Array.from(
      { length: 6 },
      (_, idx) => new File(["%PDF-1.7"], `doc-${idx}.pdf`),
    );
    await expect(uploadDocuments("course_01", files, "idem-6")).rejects.toThrow(
      /最多上传 5 份/,
    );
  });

  it("loads a single source reference by chunkId via API-25", async () => {
    const source = {
      chunkId: "chunk_01",
      materialId: "mat_01",
      page: 3,
      excerpt: "信号量 PV 操作",
      valid: true,
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify(source)));
    vi.stubGlobal("fetch", fetchMock);

    expect(await getSource("chunk_01")).toEqual(source);
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/sources/chunk_01",
      expect.objectContaining({ credentials: "same-origin" }),
    );
  });
});
