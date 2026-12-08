import { computed, ref } from "vue";
import { apiClient, mockEnabled } from "../api";
import { ApiError } from "../api/errors";
import type { components } from "../types/api.generated";
import { clearCourses } from "./courses";

type Schema = components["schemas"];

// 会话用户与 CSRF Token 严格仅存内存，不写入 localStorage/sessionStorage（遵循 API-02/04/06）
const user = ref<Schema["User"] | null>(null);
const csrfToken = ref("");
const loading = ref(false);
const checked = ref(false);

export function clearSession() {
  user.value = null;
  csrfToken.value = "";
  clearCourses();
}

export async function loadSession(): Promise<Schema["User"] | null> {
  if (mockEnabled) {
    checked.value = true;
    return null;
  }
  loading.value = true;
  try {
    const data =
      await apiClient.get<Schema["CurrentUserResponse"]>("/users/me");
    user.value = data.user;
    csrfToken.value = data.csrfToken;
    return data.user;
  } catch (cause) {
    if (cause instanceof ApiError && cause.status === 401) {
      clearSession();
      return null;
    }
    throw cause;
  } finally {
    loading.value = false;
    checked.value = true;
  }
}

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
  user.value = data.user;
  csrfToken.value = data.csrfToken;
  checked.value = true;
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
