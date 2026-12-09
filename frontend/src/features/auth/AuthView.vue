<script setup lang="ts">
import { onMounted, ref } from "vue";
import { mockEnabled } from "../../api";
import { ApiError } from "../../api/errors";
import { useCourses } from "../../workspace/courses";
import { useSession } from "../../workspace/session";

const { refresh: refreshCourses } = useCourses();

const {
  user,
  loading,
  loadSession,
  loginAccount,
  registerAccount,
  logoutAccount,
  updateNickname,
  changePassword,
} = useSession();

const tab = ref<"login" | "register">("login");
const username = ref("");
const password = ref("");
const confirmPassword = ref("");
const nickname = ref("");
const newNickname = ref("");
const currentPassword = ref("");
const newPassword = ref("");
const confirmNewPassword = ref("");
const busy = ref(false);
const error = ref("");
const notice = ref("");

function formatError(cause: unknown, fallback: string) {
  if (cause instanceof ApiError) {
    return `${cause.code} · ${cause.message}`;
  }
  return cause instanceof Error ? cause.message : fallback;
}

async function refreshSession() {
  if (mockEnabled) return;
  error.value = "";
  try {
    const current = await loadSession();
    newNickname.value = current?.nickname ?? "";
  } catch (cause) {
    error.value = formatError(cause, "暂时无法读取账号会话。");
  }
}

onMounted(refreshSession);

async function submitLogin() {
  if (busy.value || mockEnabled) return;
  busy.value = true;
  error.value = "";
  notice.value = "";
  try {
    const res = await loginAccount({
      username: username.value.trim(),
      password: password.value,
    });
    password.value = "";
    newNickname.value = res.user.nickname;
    void refreshCourses();
    notice.value = `已登录为 ${res.user.nickname}。`;
  } catch (cause) {
    error.value = formatError(cause, "登录失败。");
  } finally {
    busy.value = false;
  }
}

async function submitRegister() {
  if (busy.value || mockEnabled) return;
  if (password.value !== confirmPassword.value) {
    error.value = "两次输入的密码不一致。";
    return;
  }
  busy.value = true;
  error.value = "";
  notice.value = "";
  try {
    const created = await registerAccount({
      username: username.value.trim(),
      password: password.value,
      confirmPassword: confirmPassword.value,
      nickname: nickname.value.trim(),
    });
    password.value = "";
    confirmPassword.value = "";
    tab.value = "login";
    notice.value = `账号 ${created.username} 创建成功，请登录。`;
  } catch (cause) {
    error.value = formatError(cause, "注册失败。");
  } finally {
    busy.value = false;
  }
}

async function submitNickname() {
  if (busy.value || !newNickname.value.trim()) return;
  busy.value = true;
  error.value = "";
  notice.value = "";
  try {
    const updated = await updateNickname(newNickname.value.trim());
    newNickname.value = updated.nickname;
    notice.value = "昵称已更新。";
  } catch (cause) {
    error.value = formatError(cause, "昵称更新失败。");
  } finally {
    busy.value = false;
  }
}

async function submitPasswordChange() {
  if (busy.value) return;
  if (newPassword.value !== confirmNewPassword.value) {
    error.value = "两次输入的新密码不一致。";
    return;
  }
  busy.value = true;
  error.value = "";
  notice.value = "";
  try {
    await changePassword({
      currentPassword: currentPassword.value,
      newPassword: newPassword.value,
      confirmPassword: confirmNewPassword.value,
    });
    currentPassword.value = "";
    newPassword.value = "";
    confirmNewPassword.value = "";
    tab.value = "login";
    notice.value = "密码已修改，所有会话已失效，请重新登录。";
  } catch (cause) {
    error.value = formatError(cause, "密码修改失败。");
  } finally {
    busy.value = false;
  }
}

async function handleLogout() {
  if (busy.value) return;
  busy.value = true;
  error.value = "";
  notice.value = "";
  try {
    await logoutAccount();
    notice.value = "已安全退出登录。";
  } catch (cause) {
    error.value = formatError(cause, "退出登录失败。");
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <section aria-labelledby="auth-title">
    <header class="ep-page-head">
      <div>
        <div class="eyebrow">ACCOUNT &amp; SESSION</div>
        <h1 id="auth-title">账号与会话</h1>
        <p class="intro">
          使用同源会话管理个人学习空间、昵称与密码，多账号数据完全隔离。
        </p>
      </div>
      <div v-if="!mockEnabled && user" class="ep-actions">
        <RouterLink class="ep-button primary" to="/">进入学习概览</RouterLink>
        <RouterLink class="ep-button" to="/courses">管理课程</RouterLink>
      </div>
    </header>
    <p v-if="mockEnabled" class="ep-banner">
      当前处于本地 Mock 演示模式；账号认证对接真实后端会话接口，已跳过登录校验。
    </p>
    <p v-if="loading" class="ep-banner" role="status">正在检查会话状态…</p>
    <p v-if="error" class="ep-error" role="alert">
      {{ error }}
      <button v-if="!mockEnabled" type="button" @click="refreshSession">
        刷新会话
      </button>
    </p>
    <p v-if="notice" class="ep-banner" role="status">{{ notice }}</p>

    <div v-if="!mockEnabled && user" class="ep-grid auth-profile-grid">
      <article class="ep-card ep-fields">
        <header class="auth-account-head">
          <span class="auth-avatar" aria-hidden="true">{{
            user.nickname.slice(0, 1)
          }}</span>
          <div>
            <h2>{{ user.nickname }}</h2>
            <small class="ep-muted"
              >@{{ user.username }} · 修订 r{{ user.revision }}</small
            >
          </div>
        </header>
        <form class="ep-fields" @submit.prevent="submitNickname">
          <label
            >显示昵称<input v-model="newNickname" maxlength="50" required
          /></label>
          <div class="ep-actions">
            <button
              class="primary"
              type="submit"
              :disabled="busy || !newNickname.trim()"
            >
              保存昵称
            </button>
            <button type="button" :disabled="busy" @click="handleLogout">
              退出登录
            </button>
          </div>
        </form>
        <div class="auth-quick-links">
          <RouterLink to="/courses">课程与考试</RouterLink>
          <RouterLink to="/availability">可用时间</RouterLink>
          <RouterLink to="/consents">模型授权</RouterLink>
        </div>
      </article>
      <form class="ep-card ep-fields" @submit.prevent="submitPasswordChange">
        <h2>修改密码</h2>
        <p class="ep-muted auth-sub">
          修改密码后当前及其他设备会话将立即失效，需要重新登录。
        </p>
        <label
          >当前密码<input
            v-model="currentPassword"
            type="password"
            autocomplete="current-password"
            maxlength="128"
            required
        /></label>
        <label
          >新密码（至少 8 位）<input
            v-model="newPassword"
            type="password"
            autocomplete="new-password"
            minlength="8"
            maxlength="128"
            required
        /></label>
        <label
          >确认新密码<input
            v-model="confirmNewPassword"
            type="password"
            autocomplete="new-password"
            minlength="8"
            maxlength="128"
            required
        /></label>
        <button class="primary" type="submit" :disabled="busy">
          确认修改密码
        </button>
      </form>
    </div>

    <article v-else-if="!mockEnabled" class="ep-card ep-fields auth-card">
      <div class="ep-tabs" role="tablist" aria-label="认证方式">
        <button
          type="button"
          :aria-pressed="tab === 'login'"
          @click="tab = 'login'"
        >
          登录账号
        </button>
        <button
          type="button"
          :aria-pressed="tab === 'register'"
          @click="tab = 'register'"
        >
          注册新账号
        </button>
      </div>
      <form
        v-if="tab === 'login'"
        class="ep-fields"
        @submit.prevent="submitLogin"
      >
        <label
          >用户名（3–32 位字母/数字/下划线）<input
            v-model="username"
            autocomplete="username"
            placeholder="请输入用户名"
            minlength="3"
            maxlength="32"
            pattern="[A-Za-z0-9_]+"
            required
        /></label>
        <label
          >密码<input
            v-model="password"
            type="password"
            autocomplete="current-password"
            placeholder="请输入密码"
            maxlength="128"
            required
        /></label>
        <button
          class="primary auth-submit"
          type="submit"
          :disabled="busy || !username.trim() || !password"
        >
          {{ busy ? "正在登录…" : "登录" }}
        </button>
      </form>
      <form v-else class="ep-fields" @submit.prevent="submitRegister">
        <label
          >用户名（3–32 位字母/数字/下划线）<input
            v-model="username"
            autocomplete="username"
            placeholder="例如：exam_student"
            minlength="3"
            maxlength="32"
            pattern="[A-Za-z0-9_]+"
            required
        /></label>
        <label
          >昵称<input
            v-model="nickname"
            placeholder="用于工作区展示的称呼"
            maxlength="50"
            required
        /></label>
        <label
          >密码（至少 8 位）<input
            v-model="password"
            type="password"
            autocomplete="new-password"
            minlength="8"
            maxlength="128"
            required
        /></label>
        <label
          >确认密码<input
            v-model="confirmPassword"
            type="password"
            autocomplete="new-password"
            minlength="8"
            maxlength="128"
            required
        /></label>
        <button
          class="primary auth-submit"
          type="submit"
          :disabled="
            busy ||
            !username.trim() ||
            !nickname.trim() ||
            !password ||
            !confirmPassword
          "
        >
          {{ busy ? "正在提交…" : "创建账号" }}
        </button>
      </form>
    </article>
  </section>
</template>

<style scoped>
.auth-card {
  max-width: 460px;
  padding: 24px;
}
.auth-submit {
  width: 100%;
  justify-self: stretch;
  min-height: 40px;
}
.auth-profile-grid {
  max-width: 960px;
}
.auth-account-head {
  display: flex;
  align-items: center;
  gap: 12px;
  padding-bottom: 14px;
  border-bottom: 1px solid var(--line-soft);
}
.auth-avatar {
  width: 44px;
  height: 44px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  background: var(--soft);
  border: 1px solid var(--soft-line);
  color: var(--accent);
  font-size: 16px;
  font-weight: 700;
}
.auth-sub {
  margin: -4px 0 0;
  font-size: 12.5px;
}
.auth-quick-links {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  padding-top: 12px;
  border-top: 1px solid var(--line-soft);
  font-size: 12.5px;
}
.auth-quick-links a {
  text-decoration: none;
  color: var(--muted);
}
.auth-quick-links a:hover {
  color: var(--accent);
}
</style>
