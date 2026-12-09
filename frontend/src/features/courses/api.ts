import { apiClient } from "../../api";
import type { components } from "../../types/api.generated";
import { ensureCsrfToken } from "../../workspace/session";

type Schema = components["schemas"];

export function getCourse(courseId: string) {
  return apiClient.get<Schema["Course"]>(
    `/courses/${encodeURIComponent(courseId)}`,
  );
}

export async function createCourse(payload: Schema["CourseCreateRequest"]) {
  const csrfToken = await ensureCsrfToken();
  return apiClient.postJson<Schema["Course"]>("/courses", payload, csrfToken);
}

export async function updateCourse(
  courseId: string,
  payload: Schema["CoursePatchRequest"],
) {
  const csrfToken = await ensureCsrfToken();
  return apiClient.patchJson<Schema["CourseMutationResponse"]>(
    `/courses/${encodeURIComponent(courseId)}`,
    payload,
    csrfToken,
  );
}

export function previewDeleteCourse(courseId: string) {
  return apiClient.get<Schema["DeletePreview"]>(
    `/courses/${encodeURIComponent(courseId)}/delete-preview`,
  );
}

export async function confirmDeleteCourse(
  courseId: string,
  deleteToken: string,
  idempotencyKey: string,
) {
  const csrfToken = await ensureCsrfToken();
  return apiClient.delete<Schema["DeleteResponse"]>(
    `/courses/${encodeURIComponent(courseId)}`,
    csrfToken,
    {
      "X-Delete-Token": deleteToken,
      "Idempotency-Key": idempotencyKey,
    },
  );
}
