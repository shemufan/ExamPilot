import { apiClient, mockEnabled } from "../../api";
import type { components } from "../../types/api.generated";
import { ensureCsrfToken } from "../../workspace/session";
import { findActiveConsent } from "../consents/data";

type Schema = components["schemas"];
const MAX_PAGES_PER_REQUEST = 10;
const SOURCE_SEARCH_PAGE_SIZE = 5;
const fileNames: Record<string, string> = {
  os: "操作系统示例讲义.pdf",
  cn: "计算机网络示例讲义.pdf",
};
const samplePages: Record<string, Schema["MaterialPage"][]> = {
  os: [
    {
      page: 1,
      parsed: true,
      text: "进程同步协调并发进程的执行顺序。信号量的 P 操作申请资源，V 操作释放资源。",
    },
    {
      page: 2,
      parsed: true,
      text: "死锁涉及相互等待。银行家算法检查是否存在能让所有进程完成的安全序列。",
    },
  ],
  cn: [
    {
      page: 1,
      parsed: true,
      text: "滑动窗口允许发送方在确认到达前发送多个数据段，累计确认表示接收进度。",
    },
    {
      page: 2,
      parsed: true,
      text: "拥塞控制根据网络反馈调整拥塞窗口，流量控制保护接收端缓冲区。",
    },
  ],
};

export async function listMaterials(
  courseId: string,
): Promise<Schema["Material"][]> {
  if (!mockEnabled)
    return (
      await apiClient.get<Schema["MaterialList"]>(
        "/courses/" + encodeURIComponent(courseId) + "/materials",
      )
    ).items;
  const pages = samplePages[courseId];
  return pages
    ? [
        {
          id: courseId + "-sample",
          courseId,
          fileName: fileNames[courseId],
          sizeBytes: 0,
          pageCount: pages.length,
          status: "ready",
          revision: 1,
          unparsedPages: [],
          jobId: courseId + "-fixture",
          createdAt: "2026-12-01T00:00:00Z",
        },
      ]
    : [];
}

async function fetchPageRange(
  materialId: string,
  fromPage: number,
  toPage: number,
) {
  return apiClient.get<Schema["MaterialPagesResponse"]>(
    `/materials/${encodeURIComponent(materialId)}/pages?fromPage=${fromPage}&toPage=${toPage}`,
  );
}

export async function listPages(
  materialId: string,
  knownTotalPages?: number,
): Promise<Schema["MaterialPage"][]> {
  if (mockEnabled) {
    return samplePages[materialId.replace(/-sample$/, "")] ?? [];
  }
  const hasKnownTotal =
    typeof knownTotalPages === "number" &&
    Number.isInteger(knownTotalPages) &&
    knownTotalPages >= 1;
  const firstTo = hasKnownTotal
    ? Math.min(MAX_PAGES_PER_REQUEST, knownTotalPages)
    : 1;
  const first = await fetchPageRange(materialId, 1, firstTo);
  const pages = [...first.pages];
  const totalPages = Math.max(first.totalPages, firstTo);
  for (
    let from = firstTo + 1;
    from <= totalPages;
    from += MAX_PAGES_PER_REQUEST
  ) {
    const to = Math.min(from + MAX_PAGES_PER_REQUEST - 1, totalPages);
    const next = await fetchPageRange(materialId, from, to);
    pages.push(...next.pages);
  }
  return pages;
}

export async function listKnowledge(courseId: string) {
  if (!mockEnabled)
    return (
      await apiClient.get<Schema["KnowledgePointList"]>(
        "/courses/" + encodeURIComponent(courseId) + "/knowledge-points",
      )
    ).items;
  return (samplePages[courseId] ?? []).map(
    (page): Schema["KnowledgePoint"] => ({
      id: courseId + "-" + page.page,
      courseId,
      title: page.text?.split("。")[0] ?? "",
      chapter: "示例章节",
      description: page.text ?? "",
      included: true,
      origin: "generated",
      eligibleForAssessment: true,
      revision: 1,
      sources: [
        {
          chunkId: courseId + "-chunk-" + page.page,
          materialId: courseId + "-sample",
          fileName: fileNames[courseId],
          page: page.page,
          valid: true,
        },
      ],
    }),
  );
}

export function getJob(id: string) {
  return apiClient.get<Schema["Job"]>("/jobs/" + encodeURIComponent(id));
}

export function getMaterialPdfUrl(materialId: string) {
  return `/api/materials/${encodeURIComponent(materialId)}/content`;
}

export async function retryJob(jobId: string, idempotencyKey: string) {
  const csrfToken = await ensureCsrfToken();
  const payload: Schema["IdempotentRequest"] = { idempotencyKey };
  return apiClient.postJson<Schema["JobReceipt"]>(
    `/jobs/${encodeURIComponent(jobId)}/retry`,
    payload,
    csrfToken,
  );
}

export async function cancelJob(jobId: string, idempotencyKey: string) {
  const csrfToken = await ensureCsrfToken();
  const payload: Schema["IdempotentRequest"] = { idempotencyKey };
  return apiClient.postJson<Schema["Job"]>(
    `/jobs/${encodeURIComponent(jobId)}/cancel`,
    payload,
    csrfToken,
  );
}

export async function reprocessMaterial(
  materialId: string,
  revision: number,
  courseId: string,
  idempotencyKey: string,
) {
  const csrfToken = await ensureCsrfToken();
  const consent = await findActiveConsent("material_processing", [courseId]);
  if (!consent) {
    throw new Error("当前课程尚无有效的资料处理授权，请先前往“模型授权”开通。");
  }
  const payload: Schema["ReprocessRequest"] = {
    revision,
    consentId: consent.id,
    idempotencyKey,
  };
  return apiClient.postJson<Schema["JobReceipt"]>(
    `/materials/${encodeURIComponent(materialId)}/reprocess`,
    payload,
    csrfToken,
  );
}

export function previewDeleteMaterial(materialId: string) {
  return apiClient.get<Schema["DeletePreview"]>(
    `/materials/${encodeURIComponent(materialId)}/delete-preview`,
  );
}

export async function confirmDeleteMaterial(
  materialId: string,
  deleteToken: string,
  idempotencyKey: string,
) {
  const csrfToken = await ensureCsrfToken();
  return apiClient.delete<Schema["DeleteResponse"]>(
    `/materials/${encodeURIComponent(materialId)}`,
    csrfToken,
    {
      "X-Delete-Token": deleteToken,
      "Idempotency-Key": idempotencyKey,
    },
  );
}

export async function createKnowledgePoint(
  courseId: string,
  payload: Schema["KnowledgeCreateRequest"],
) {
  const csrfToken = await ensureCsrfToken();
  return apiClient.postJson<Schema["KnowledgeMutationResponse"]>(
    `/courses/${encodeURIComponent(courseId)}/knowledge-points`,
    payload,
    csrfToken,
  );
}

export async function updateKnowledgePoint(
  id: string,
  payload: Schema["KnowledgePatchRequest"],
) {
  const csrfToken = await ensureCsrfToken();
  return apiClient.patchJson<Schema["KnowledgeMutationResponse"]>(
    `/knowledge-points/${encodeURIComponent(id)}`,
    payload,
    csrfToken,
  );
}

export async function searchCourseSources(
  courseId: string,
  query: string,
  offset = 0,
) {
  const csrfToken = await ensureCsrfToken();
  const payload: Schema["SearchRequest"] = {
    query,
    limit: SOURCE_SEARCH_PAGE_SIZE,
    offset,
  };
  return apiClient.postJson<Schema["SearchResponse"]>(
    `/courses/${encodeURIComponent(courseId)}/search`,
    payload,
    csrfToken,
  );
}

export async function uploadDocuments(
  courseId: string,
  files: File[],
  idempotencyKey: string,
) {
  if (mockEnabled || !files.length) throw new Error("请选择需要上传的 PDF。");
  for (const file of files) {
    if (!file.size || file.size > 20 * 1024 * 1024)
      throw new Error("每份 PDF 必须非空且不超过 20 MiB。");
    if ((await file.slice(0, 5).text()) !== "%PDF-")
      throw new Error("文件不是有效的 PDF，请重新选择。");
  }
  const csrfToken = await ensureCsrfToken();
  const consent = await findActiveConsent("material_processing", [courseId]);
  if (!consent) {
    throw new Error("当前课程尚无有效的资料处理授权，请先前往“模型授权”开通。");
  }
  const form = new FormData();
  for (const file of files) form.append("files", file);
  form.set("consentId", consent.id);
  form.set("idempotencyKey", idempotencyKey);
  return apiClient.postForm<Schema["UploadReceipt"]>(
    "/courses/" + encodeURIComponent(courseId) + "/materials",
    form,
    csrfToken,
  );
}
