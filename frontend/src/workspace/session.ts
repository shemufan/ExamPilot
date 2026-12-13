import { computed, ref } from "vue";
import { apiClient, mockEnabled, onUnauthorizedSession } from "../api";
import { ApiError } from "../api/errors";
import type { components } from "../types/api.generated";

type Schema = components["schemas"];

// 会话用户与 CSRF Token 严格仅存内存，不写入 localStorage/sessionStorage（遵循 API-02/04/06）
const user = ref<Schema["User"] | null>(null);
const csrfToken = ref("");
const loading = ref(false);
const checked = ref(false);
let sessionRequest: Promise<Schema["User"] | null> | undefined;
let sessionGeneration = 0;

export function clearSession() {
  sessionGeneration++;
  user.value = null;
  csrfToken.value = "";
}

export function loadSession(): Promise<Schema["User"] | null> {
  if (mockEnabled) {
    checked.value = true;
    return Promise.resolve(null);
  }
  if (sessionRequest) return sessionRequest;
  const generation = sessionGeneration;
  loading.value = true;
  sessionRequest = apiClient
    .get<Schema["CurrentUserResponse"]>("/users/me")
    .then(
      (data) => {
        if (generation !== sessionGeneration) return user.value;
        csrfToken.value = data.csrfToken;
        checked.value = true;
        user.value = data.user;
        return data.user;
      },
      (cause: unknown) => {
        if (generation !== sessionGeneration) return user.value;
        if (cause instanceof ApiError && cause.status === 401) {
          checked.value = true;
          clearSession();
          return null;
        }
        throw cause;
      },
    )
    .finally(() => {
      sessionRequest = undefined;
      loading.value = false;
    });
  return sessionRequest;
}

onUnauthorizedSession(() => {
  if (user.value) void loadSession().catch(() => {});
});

export async function ensureCsrfToken(): Promise<string> {
  if (csrfToken.value) return csrfToken.value;
  await loadSession();
  if (!csrfToken.value) {
    throw new Error("请先登录后再执行该操作。");
  }
  return csrfToken.value;
}

export async function registerAccount(payload: Schema["RegisterRequest"]) {
  return apiClient.postJson<Schema["User"]>("/users", payload);
}

export async function loginAccount(payload: Schema["LoginRequest"]) {
  const data = await apiClient.postJson<Schema["LoginResponse"]>(
    "/sessions",
    payload,
  );
  sessionGeneration++;
  csrfToken.value = data.csrfToken;
  checked.value = true;
  user.value = data.user;
  return data;
}

export async function logoutAccount() {
  const token = await ensureCsrfToken();
  await apiClient.delete<void>("/sessions/current", token);
  clearSession();
}

export async function updateNickname(nickname: string) {
  if (!user.value) throw new Error("请先登录后再修改资料。");
  const token = await ensureCsrfToken();
  const payload: Schema["UserPatchRequest"] = {
    revision: user.value.revision,
    nickname,
  };
  const updated = await apiClient.patchJson<Schema["User"]>(
    "/users/me",
    payload,
    token,
  );
  user.value = updated;
  return updated;
}

export async function changePassword(payload: Schema["PasswordChangeRequest"]) {
  const token = await ensureCsrfToken();
  await apiClient.putJson<void>("/users/me/password", payload, token);
  clearSession();
}

export function useSession() {
  return {
    user,
    csrfToken,
    loading,
    checked,
    authenticated: computed(() => user.value !== null),
    loadSession,
    ensureCsrfToken,
    registerAccount,
    loginAccount,
    logoutAccount,
    updateNickname,
    changePassword,
    clearSession,
  };
}
