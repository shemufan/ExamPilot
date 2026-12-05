import type {
  components,
  operations,
  paths,
} from "../../src/types/api.generated";

type Assert<Condition extends true> = Condition;
type Equal<Left, Right> =
  (<Value>() => Value extends Left ? 1 : 2) extends <
    Value,
  >() => Value extends Right ? 1 : 2
    ? true
    : false;

export type PathPrefix = Assert<
  keyof paths extends `/api/${string}` ? true : false
>;
export type PatchAllowsOmission = Assert<
  undefined extends components["schemas"]["CoursePatchRequest"]["name"]
    ? true
    : false
>;
export type PatchNameRejectsNull = Assert<
  Equal<
    Extract<components["schemas"]["CoursePatchRequest"]["name"], null>,
    never
  >
>;
export type ExamCanBeCleared = Assert<
  null extends components["schemas"]["CoursePatchRequest"]["examAt"]
    ? true
    : false
>;
export type ExcludedQuestionHasNullCorrectness = Assert<
  null extends components["schemas"]["QuestionResult"]["isCorrect"]
    ? true
    : false
>;
export type NoContentOnLogout = Assert<
  Equal<operations["api03"]["responses"][204]["content"], undefined>
>;

export const registration = {
  username: "student01",
  password: "ExamplePass123!",
  confirmPassword: "ExamplePass123!",
  nickname: "同学",
} satisfies components["schemas"]["RegisterRequest"];

export const manualAdjustment = {
  mode: "manual_adjustment",
  courseIds: ["course_01"],
  basePlanVersionId: "version_01",
  consentId: null,
  idempotencyKey: "manual_01",
} satisfies components["schemas"]["ManualAdjustmentRequest"];
