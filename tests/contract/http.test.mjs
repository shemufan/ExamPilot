// Real frontend adapters, simulated transport. The same JSON is validated by pytest.
import cases from "../fixtures/http.json";
import { clearSession, loginAccount } from "../../frontend/src/workspace/session";
import {
  confirmDeleteSubmission,
  previewDeleteSubmission,
  generateAssessment,
  retakeAssessment,
} from "../../frontend/src/features/assessment/api";
import {
  requestInitialPlan,
  createManualAdjustmentDraft,
  confirmPlanDraft,
} from "../../frontend/src/features/plan/api";
import { findActiveConsent } from "../../frontend/src/features/consents/data";

vi.mock("../../frontend/src/features/consents/data", () => ({
  findActiveConsent: vi.fn(),
}));

afterEach(() => {
  clearSession();
  vi.unstubAllGlobals();
  vi.resetAllMocks();
});

function useTransport(...steps) {
  const fetchMock = vi.fn();
  for (const step of steps) {
    fetchMock.mockImplementationOnce(async (url, input) => {
      expect(url).toBe(step.path);
      expect(input.method ?? "GET").toBe(step.method);
      expect(input.credentials).toBe("same-origin");
      const headers = new Headers(input.headers);
      if (step.method !== "GET" && step !== cases.login) {
        expect(headers.get("X-CSRF-Token")).toBe(cases.login.response.csrfToken);
      }
      for (const [key, value] of Object.entries(step.headers ?? {})) {
        expect(headers.get(key)).toBe(value);
      }
      if (step.request) {
        expect(headers.get("Content-Type")).toBe("application/json");
        expect(JSON.parse(input.body)).toEqual(step.request);
      } else {
        expect(input.body).toBeUndefined();
      }
      return Response.json(step.response, { status: step.status });
    });
  }
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

test("login, preview and confirm submission deletion with the preview token", async () => {
  const transport = useTransport(cases.login, cases.preview, cases.delete);
  expect(await loginAccount(cases.login.request)).toEqual(cases.login.response);
  const preview = await previewDeleteSubmission("assess_01", "sub_01");
  expect(preview).toEqual(cases.preview.response);
  const result = await confirmDeleteSubmission(
    "assess_01",
    "sub_01",
    preview.deleteToken,
    "delete_01",
  );
  expect(result).toEqual(cases.delete.response);
  expect(transport).toHaveBeenCalledTimes(3);
});

test("retake returns an independent ready assessment after login", async () => {
  const transport = useTransport(cases.login, cases.retake);
  await loginAccount(cases.login.request);
  const result = await retakeAssessment("assess_01", "retake_01");
  expect(result).toEqual(cases.retake.response);
  expect(transport).toHaveBeenCalledTimes(2);
});

test("diagnostic and two-course planning return asynchronous job receipts", async () => {
  const transport = useTransport(cases.login, cases.diagnostic, cases.initial);
  await loginAccount(cases.login.request);
  findActiveConsent
    .mockResolvedValueOnce({ id: "consent_quiz" })
    .mockResolvedValueOnce({ id: "consent_plan" });
  expect(await generateAssessment("os", "diagnostic", 10, "quiz_01")).toEqual(
    cases.diagnostic.response,
  );
  expect(await requestInitialPlan(["os", "net"], "initial_01")).toEqual(
    cases.initial.response,
  );
  expect(findActiveConsent.mock.calls).toEqual([
    ["assessment_generation", ["os"]],
    ["plan_generation", ["os", "net"]],
  ]);
  expect(transport).toHaveBeenCalledTimes(3);
});

test("manual adjustments return a draft and stale confirmations preserve the 409", async () => {
  const transport = useTransport(cases.login, cases.manual, cases.stale);
  await loginAccount(cases.login.request);
  const draft = await createManualAdjustmentDraft(
    ["os", "net"],
    "version_01",
    "manual_01",
  );
  expect(draft).toEqual(cases.manual.response);
  await expect(
    confirmPlanDraft(draft.draftId, draft.revision, "confirm_01"),
  ).rejects.toMatchObject({ status: 409, ...cases.stale.response.error });
  expect(transport).toHaveBeenCalledTimes(3);
});
