import { apiClient } from "../../api";
import type { components } from "../../types/api.generated";
import { ensureCsrfToken } from "../../workspace/session";
import { findActiveConsent } from "../consents/data";

type Schema = components["schemas"];

export async function setDiagnosticDecision(
  courseId: string,
  revision: number,
  decision: Schema["DiagnosticDecisionRequest"]["decision"],
) {
  const csrfToken = await ensureCsrfToken();
  const payload: Schema["DiagnosticDecisionRequest"] = { revision, decision };
  return apiClient.putJson<Schema["DiagnosticDecisionResponse"]>(
    `/courses/${encodeURIComponent(courseId)}/diagnostic-decision`,
    payload,
    csrfToken,
  );
}

export class AssessmentConsentRequired extends Error {
  constructor() {
    super("当前课程尚无有效的测评出题授权，请先前往“模型授权”开通。");
  }
}

export async function generateAssessment(
  courseId: string,
  kind: Schema["AssessmentKind"],
  questionCount: number,
  idempotencyKey: string,
  knowledgePointIds: string[] = [],
) {
  const csrfToken = await ensureCsrfToken();
  const consent = await findActiveConsent("assessment_generation", [courseId]);
  if (!consent) {
    throw new AssessmentConsentRequired();
  }
  const payload: Schema["AssessmentCreateRequest"] = {
    kind,
    knowledgePointIds,
    questionCount,
    consentId: consent.id,
    idempotencyKey,
  };
  return apiClient.postJson<Schema["JobReceipt"]>(
    `/courses/${encodeURIComponent(courseId)}/assessments`,
    payload,
    csrfToken,
  );
}

export function getAssessment(assessmentId: string) {
  return apiClient.get<Schema["Assessment"]>(
    `/assessments/${encodeURIComponent(assessmentId)}`,
  );
}

export async function submitAssessment(
  assessmentId: string,
  answers: Schema["Answer"][],
  idempotencyKey: string,
) {
  const csrfToken = await ensureCsrfToken();
  const payload: Schema["SubmissionRequest"] = { answers, idempotencyKey };
  return apiClient.postJson<Schema["AssessmentResult"]>(
    `/assessments/${encodeURIComponent(assessmentId)}/submissions`,
    payload,
    csrfToken,
  );
}

export function getAssessmentResult(assessmentId: string) {
  return apiClient.get<Schema["AssessmentResult"]>(
    `/assessments/${encodeURIComponent(assessmentId)}/results`,
  );
}

export async function submitQuestionFeedback(
  assessmentId: string,
  questionId: string,
  reason: string,
  idempotencyKey: string,
) {
  const csrfToken = await ensureCsrfToken();
  const payload: Schema["QuestionFeedbackRequest"] = { reason, idempotencyKey };
  return apiClient.postJson<Schema["QuestionFeedbackResponse"]>(
    `/assessments/${encodeURIComponent(assessmentId)}/questions/${encodeURIComponent(questionId)}/feedback`,
    payload,
    csrfToken,
  );
}

export async function listMastery(courseId: string) {
  return (
    await apiClient.get<Schema["MasteryList"]>(
      `/courses/${encodeURIComponent(courseId)}/mastery`,
    )
  ).items;
}

export async function saveSelfAssessment(
  knowledgePointId: string,
  revision: number,
  score: number | null,
) {
  const csrfToken = await ensureCsrfToken();
  const payload: Schema["SelfAssessmentRequest"] = { revision, score };
  return apiClient.putJson<Schema["MasteryMutationResponse"]>(
    `/knowledge-points/${encodeURIComponent(knowledgePointId)}/self-assessment`,
    payload,
    csrfToken,
  );
}

export async function retakeAssessment(
  assessmentId: string,
  idempotencyKey: string,
) {
  const csrfToken = await ensureCsrfToken();
  return apiClient.postJson<Schema["AssessmentSummary"]>(
    `/assessments/${encodeURIComponent(assessmentId)}/retakes`,
    { idempotencyKey } satisfies Schema["IdempotentRequest"],
    csrfToken,
  );
}

export function previewDeleteSubmission(
  assessmentId: string,
  submissionId: string,
) {
  return apiClient.get<Schema["DeletePreview"]>(
    `/assessments/${encodeURIComponent(assessmentId)}/submissions/${encodeURIComponent(submissionId)}/delete-preview`,
  );
}

export async function confirmDeleteSubmission(
  assessmentId: string,
  submissionId: string,
  deleteToken: string,
  idempotencyKey: string,
) {
  const csrfToken = await ensureCsrfToken();
  return apiClient.delete<Schema["DeleteResponse"]>(
    `/assessments/${encodeURIComponent(assessmentId)}/submissions/${encodeURIComponent(submissionId)}`,
    csrfToken,
    {
      "X-Delete-Token": deleteToken,
      "Idempotency-Key": idempotencyKey,
    },
  );
}
