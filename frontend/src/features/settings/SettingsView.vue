<script setup lang="ts">
import {
  ArrowRight,
  Calendar,
  Lock,
  Operation,
  Monitor,
  User,
  CircleCheck,
  Sunny,
  Moon,
  Setting,
} from "@element-plus/icons-vue";
import { computed, ref, watch } from "vue";
import { checkApiHealth, mockEnabled } from "../../api";
import { getAvailability } from "../availability/data";
import { allActiveConsents } from "../consents/data";
import { useSession } from "../../workspace/session";
import { studyModes, usePreferences } from "../../workspace/preferences";
import { settingsSections } from "../../workspace/navigation";
import { weeklyMinutes, authorizedCourses } from "./summary";

const icons = {
  "/availability": Calendar,
  "/consents": Lock,
  "/preferences": Operation,
  "/health": Monitor,
};
const { user, checked } = useSession();
const { preferences } = usePreferences();
const appearance = { light: "浅色", dark: "深色", system: "跟随系统" };
const daily = ref<number[]>([]);
const availability = ref("");
const grants = ref("");
const api = ref<"checking" | "ok" | "failed">("checking");
const maxMinutes = computed(() => Math.max(...daily.value, 1));
if (!mockEnabled)
  void checkApiHealth()
    .then((result) => {
      api.value = result.status === "ok" ? "ok" : "failed";
    })
    .catch(() => {
      api.value = "failed";
    });

watch(
  [() => user.value?.id, checked],
  ([id, ready], _, cleanup) => {
    daily.value = [];
    const fallback = mockEnabled
      ? "本地演示"
      : !ready
        ? "正在检查会话…"
        : !id
          ? "登录后查看"
          : "加载中…";
    availability.value = grants.value = fallback;
    if (mockEnabled || !id || !ready) return;
    let stale = false;
    let timer: ReturnType<typeof setInterval> | undefined;
    cleanup(() => {
      stale = true;
      clearInterval(timer);
    });
    void getAvailability()
      .then(({ weeklySlots }) => {
        if (stale) return;
        daily.value = weeklyMinutes(weeklySlots);
        const hours = daily.value.reduce((sum, m) => sum + m, 0) / 60;
        availability.value = hours
          ? "每周 " + Number(hours.toFixed(1)) + " 小时"
          : "尚未设置每周时段";
      })
      .catch(() => {
        if (!stale) availability.value = "暂时无法读取时段";
      });
    void allActiveConsents()
      .then((items) => {
        if (stale) return;
        const update = () => {
          const count = authorizedCourses(items, Date.now());
          grants.value = count ? "已授权 " + count + " 门课程" : "暂无有效授权";
        };
        update();
        if (items.length) timer = setInterval(update, 30000);
      })
      .catch(() => {
        if (!stale) grants.value = "暂时无法读取授权";
      });
  },
  { immediate: true },
);
</script>
<template>
  <section class="settings" aria-labelledby="settings-title">
    <header class="hero">
      <div>
        <h1 id="settings-title">设置中心</h1>
        <p>管理学习时间、AI 授权与使用偏好</p>
      </div>
      <div class="art" aria-hidden="true">
        <svg viewBox="0 0 224 118" fill="none">
          <defs>
            <linearGradient id="cover" x2="0.8" y2="1">
              <stop stop-color="#93c6ff" />
              <stop offset="1" stop-color="#2554d8" />
            </linearGradient>
            <linearGradient id="page" x2="0.9" y2=".3">
              <stop stop-color="#fefeff" />
              <stop offset=".7" stop-color="#e7f0ff" />
              <stop offset="1" stop-color="#bbd1ff" />
            </linearGradient>
          </defs>
          <ellipse
            cx="112"
            cy="63"
            rx="106"
            ry="32"
            transform="rotate(-13 112 63)"
            stroke="#87affd"
            stroke-dasharray="4 5"
          />
          <circle cx="24" cy="60" r="5" fill="#a2b7ff" />
          <circle cx="193" cy="74" r="4" fill="#589aff" />
          <path
            d="M51 46L116 55L173 45L193 95L119 109Q112 115 105 109L30 95Z"
            fill="url(#cover)"
          />
          <path
            d="M53 40Q94 36 112 56V105Q93 90 35 90Z"
            fill="url(#page)"
            stroke="#c6dafe"
          />
          <path
            d="M171 40Q129 36 112 56V105Q131 90 188 90Z"
            fill="url(#page)"
            stroke="#c6dafe"
          />
          <path d="M57 31Q94 30 112 52V101Q90 82 40 85Z" fill="url(#page)" />
          <path d="M167 31Q130 30 112 52V101Q134 82 184 85Z" fill="#f7faff" />
          <path
            d="M62 48Q86 47 99 58M59 58Q83 57 99 68M56 68Q80 67 99 78M125 68Q141 57 165 58M125 78Q144 67 168 68"
            stroke="#bdd5ff"
            stroke-width="3"
            stroke-linecap="round"
          />
          <path d="M142 89L153 87V114L147 109L142 115Z" fill="#776dec" />
        </svg>
        <Setting class="gear" />
      </div>
    </header>
    <div class="tiles">
      <RouterLink
        v-for="item in settingsSections"
        :key="item.path"
        class="tile"
        :data-section="item.path"
        :to="
          item.path === '/availability'
            ? '/availability?from=settings'
            : item.path
        "
      >
        <div class="intro-row">
          <span class="symbol"
            ><component :is="icons[item.path]" aria-hidden="true"
          /></span>
          <div>
            <h2>{{ item.label }}</h2>
            <p>{{ item.description }}</p>
          </div>
          <ArrowRight class="arrow" aria-hidden="true" />
        </div>
        <div class="summary" aria-live="polite">
          <template v-if="item.path === '/availability'"
            >{{ availability }}
            <span v-if="daily.length" class="bars" aria-hidden="true"
              ><i
                v-for="(minutes, index) in daily"
                :key="index"
                :class="{ empty: !minutes }"
                :style="{
                  height: Math.max(4, (minutes / maxMinutes) * 25) + 'px',
                }"
              ></i></span
          ></template>
          <template v-else-if="item.path === '/consents'">{{
            grants
          }}</template>
          <template v-else-if="item.path === '/preferences'"
            >{{ studyModes[preferences.mode].label }} ·
            {{ appearance[preferences.appearance] }} ·
            {{ preferences.fontSize }} px
            <component
              :is="preferences.appearance === 'dark' ? Moon : Sunny"
              class="extra"
              aria-hidden="true"
          /></template>
          <template v-else
            ><CircleCheck v-if="api === 'ok'" class="ok" aria-hidden="true" />{{
              mockEnabled
                ? "本地演示"
                : api === "ok"
                  ? "API 连接正常"
                  : api === "failed"
                    ? "API 连接异常，点击检查"
                    : "正在检查连接…"
            }}</template
          >
        </div>
      </RouterLink>
    </div>
    <footer>
      <User class="ep-icon" aria-hidden="true" /><template
        v-if="user || mockEnabled"
        >修改昵称、密码或退出登录，请前往
        <RouterLink to="/auth">个人中心 →</RouterLink></template
      ><template v-else
        ><RouterLink to="/auth">登录 / 注册</RouterLink>
        后可管理个人时段与授权。</template
      >
    </footer>
  </section>
</template>
<style scoped>
.settings {
  max-width: 1160px;
  margin: 0 auto;
}
.hero,
.intro-row,
.summary,
footer {
  display: flex;
  align-items: center;
}
.hero {
  justify-content: space-between;
  min-height: 135px;
  margin-bottom: 20px;
  padding: 0 1%;
}
.hero h1 {
  font-size: clamp(26px, 2.4vw, 36px);
}
.settings p,
footer {
  color: var(--muted);
  line-height: 1.7;
}
.settings p {
  margin: 7px 0 0;
}
.art {
  position: relative;
  width: 210px;
  margin-right: 4%;
  filter: drop-shadow(0 9px 10px #4e7ee626);
}
.art .gear {
  position: absolute;
  width: 26%;
  right: 20%;
  top: 2%;
  color: #769cff;
  fill: currentColor;
  filter: drop-shadow(2px 3px #3962ce);
}
.tiles {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 20px;
}
.tile {
  --tint: var(--accent);
  background: var(--surface);
  color: var(--ink);
  border: 1px solid var(--line);
  border-radius: 16px;
  box-shadow: 0 4px 14px #15386b08;
  text-decoration: none;
  padding: clamp(18px, 2vw, 32px);
  display: flex;
  flex-direction: column;
  gap: 24px;
  transition:
    border-color var(--ease),
    box-shadow var(--ease);
}
.tile:hover,
.tile:focus-visible {
  border-color: var(--tint);
  box-shadow: 0 5px 22px #163a7020;
}
.tile[data-section="/consents"] {
  --tint: light-dark(#008e86, #68d7ce);
}
.tile[data-section="/preferences"] {
  --tint: light-dark(#7654ce, #b698ff);
}
.tile[data-section="/health"] {
  --tint: light-dark(#cc710c, #ffc980);
}
.intro-row {
  gap: 16px;
  flex: 1;
}
.symbol {
  display: grid;
  place-items: center;
  background: color-mix(in srgb, var(--tint) 12%, var(--surface));
  color: var(--tint);
  width: 60px;
  height: 60px;
  border-radius: 16px;
  flex: none;
}
.symbol svg {
  width: 34px;
}
.arrow,
.extra,
.ok {
  width: 19px;
  flex: none;
}
.arrow {
  color: var(--muted);
  margin-left: auto;
}
.tile h2 {
  font-size: clamp(18px, 1.5vw, 22px);
}
.summary {
  gap: 8px;
  border-top: 1px solid var(--line-soft);
  padding-top: 18px;
  font-size: 15px;
  min-height: 46px;
  font-weight: 550;
}
.ok {
  color: var(--positive);
}
.bars,
.extra {
  margin-left: auto;
  color: var(--tint);
}
.bars {
  display: flex;
  align-items: end;
  gap: 4px;
}
.bars i {
  background: currentColor;
  width: 8px;
  border-radius: 3px;
}
.bars .empty {
  background: var(--line);
}
footer {
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 22px;
  font-size: var(--text-ui);
}
footer a {
  color: var(--accent);
  text-decoration: none;
}
@media (max-width: 1100px) {
  .intro-row {
    gap: 10px;
  }
  .symbol {
    width: 42px;
    height: 42px;
    border-radius: 11px;
  }
  .symbol svg {
    width: 25px;
  }
  .tiles {
    gap: 12px;
  }
  .tile p {
    font-size: 13px;
  }
}
@media (max-width: 900px) {
  .tiles {
    grid-template-columns: 1fr;
  }
  .hero {
    min-height: 90px;
  }
  .art {
    width: 135px;
  }
  .tile {
    gap: 13px;
  }
  .summary {
    min-height: 34px;
    padding-top: 10px;
  }
}
@media (max-width: 520px) {
  .art {
    display: none;
  }
  .summary {
    font-size: 14px;
  }
  .bars i {
    width: 5px;
  }
}
</style>
