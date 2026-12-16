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
      text: [
        "进程同步协调并发进程的执行顺序。信号量的 P 操作申请资源，V 操作释放资源。",
        "2.1 临界区\n多个进程共享一份数据时，访问该数据的代码段称为临界区。为了避免覆盖彼此的修改，同一时刻只应允许一个进程进入同一个临界区。",
        "2.2 信号量的两个原子操作\nP 操作在取得许可后才允许进程继续；许可不足时，进程需要等待。V 操作归还许可，并可唤醒等待资源的进程。",
        "例题 · 生产者—消费者\n使用 empty 统计空槽数、full 统计已填槽数，另用 mutex 保护缓冲区。生产者先申请空槽，再进入临界区；写入后释放互斥锁并通知消费者。",
        "自查\n如果在没有空槽时先持有互斥锁，再等待空槽，消费者还能取出一项并归还空槽吗？结合加锁顺序解释原因。",
      ].join("\n\n"),
    },
    {
      page: 2,
      parsed: true,
      text: [
        "死锁涉及相互等待。银行家算法检查是否存在能让所有进程完成的安全序列。",
        "3.1 死锁的必要条件\n互斥、占有并等待、不可抢占和循环等待必须同时成立。破坏其中任意一项，可以预防死锁。",
        "3.2 安全状态\n如果存在一个进程完成顺序，使各进程能在已有资源和先前进程归还的资源支持下完成，则系统处于安全状态。",
        "3.3 资源请求\n银行家算法先试分配，再检查结果是否安全。找不到安全序列时，当前请求应等待，直到资源条件允许。",
      ].join("\n\n"),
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
      title: (courseId === "os"
        ? ["进程同步与信号量", "死锁与银行家算法"]
        : ["滑动窗口与累计确认", "拥塞控制与流量控制"])[page.page - 1],
      chapter:
        courseId === "os"
          ? page.page === 1
            ? "第二章 · 进程同步"
            : "第三章 · 死锁"
          : page.page === 1
            ? "可靠传输"
            : "网络控制",
      description: page.text?.split("\n\n")[0] ?? "",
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

export function notifyJobSubmitted() {
  window.dispatchEvent(new Event("ep-job-submitted"));
}
export function getJob(id: string) {
  return apiClient.get<Schema["Job"]>("/jobs/" + encodeURIComponent(id));
}

export function getSource(chunkId: string) {
  return apiClient.get<Schema["SourceRef"]>(
    "/sources/" + encodeURIComponent(chunkId),
  );
}

export function listMaterialNotes(
  materialId: string,
  page?: number,
  limit = 50,
  offset = 0,
) {
  const params = new URLSearchParams({
    limit: String(limit),
    offset: String(offset),
  });
  if (page !== undefined) params.set("page", String(page));
  return apiClient.get<Schema["NoteList"]>(
    `/materials/${encodeURIComponent(materialId)}/notes?${params.toString()}`,
  );
}

export async function createMaterialNote(
  materialId: string,
  payload: Schema["NoteCreateRequest"],
) {
  const csrfToken = await ensureCsrfToken();
  return apiClient.postJson<Schema["Note"]>(
    `/materials/${encodeURIComponent(materialId)}/notes`,
    payload,
    csrfToken,
  );
}

export async function updateMaterialNote(
  noteId: string,
  payload: Schema["NotePatchRequest"],
) {
  const csrfToken = await ensureCsrfToken();
  return apiClient.patchJson<Schema["Note"]>(
    `/notes/${encodeURIComponent(noteId)}`,
    payload,
    csrfToken,
  );
}

export async function deleteKnowledgePoint(id: string, revision: number) {
  const csrfToken = await ensureCsrfToken();
  return apiClient.delete<void>(
    "/knowledge-points/" + encodeURIComponent(id),
    csrfToken,
    { "If-Match": '"' + revision + '"' },
  );
}

export async function deleteMaterialNote(noteId: string, revision: number) {
  const csrfToken = await ensureCsrfToken();
  return apiClient.delete<void>(
    `/notes/${encodeURIComponent(noteId)}`,
    csrfToken,
    { "If-Match": `"${revision}"` },
  );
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
  return apiClient.postJson<Schema["KnowledgePoint"]>(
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
  if (files.length > 5) throw new Error("每次最多上传 5 份 PDF。");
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
