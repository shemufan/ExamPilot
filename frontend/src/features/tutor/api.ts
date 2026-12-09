import { apiClient } from "../../api";
import type { components } from "../../types/api.generated";
import { ensureCsrfToken } from "../../workspace/session";

type Schema = components["schemas"];

export async function createCourseQuestion(
  courseId: string,
  payload: Schema["CourseQuestionRequest"],
) {
  const csrfToken = await ensureCsrfToken();
  return apiClient.postJson<Schema["JobReceipt"]>(
    `/courses/${encodeURIComponent(courseId)}/questions`,
    payload,
    csrfToken,
  );
}

export function getCourseQuestion(questionId: string) {
  return apiClient.get<Schema["CourseQuestion"]>(
    `/course-questions/${encodeURIComponent(questionId)}`,
  );
}
