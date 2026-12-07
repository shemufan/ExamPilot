import { apiClient } from "../../api";
import type { components } from "../../types/api.generated";
import { ensureCsrfToken } from "../../workspace/session";

type Schema = components["schemas"];

function parseMinutes(hhmm: string, allowEnd24: boolean): number | null {
  if (allowEnd24 && hhmm === "24:00") return 24 * 60;
  const match = /^(\d{2}):(\d{2})$/.exec(hhmm);
  if (!match) return null;
  const hours = Number(match[1]);
  const minutes = Number(match[2]);
  if (hours > 23 || minutes > 59) return null;
  return hours * 60 + minutes;
}

function validateDaySlots(
  label: string,
  slots: Schema["TimeSlot"][],
): string[] {
  const issues: string[] = [];
  if (slots.length > 12) {
    issues.push(`${label} 每日最多配置 12 个时段。`);
  }
  const parsed: { start: number; end: number }[] = [];
  for (const slot of slots) {
    const start = parseMinutes(slot.start, false);
    const end = parseMinutes(slot.end, true);
    if (start === null || end === null || end <= start) {
      issues.push(
        `${label} 存在无效或跨午夜时段（${slot.start} - ${slot.end}），请拆分为两天。`,
      );
      continue;
    }
    parsed.push({ start, end });
  }
  parsed.sort((a, b) => a.start - b.start);
  for (let i = 1; i < parsed.length; i++) {
    if (parsed[i].start < parsed[i - 1].end) {
      issues.push(`${label} 存在重叠时段。`);
      break;
    }
  }
  return issues;
}

export function validateAvailabilityDraft(
  draft: Schema["AvailabilityPutRequest"],
): string[] {
  const issues: string[] = [];
  if (!draft.planningStartAt) {
    issues.push("请设置规划起点时间。");
  }
  if (
    !Number.isInteger(draft.dailyLimitMinutes) ||
    draft.dailyLimitMinutes < 15 ||
    draft.dailyLimitMinutes > 720
  ) {
    issues.push("每日学习上限须为 15 至 720 分钟之间的整数。");
  }
  const byWeekday = new Map<number, Schema["TimeSlot"][]>();
  for (const slot of draft.weeklySlots) {
    if (
      !Number.isInteger(slot.weekday) ||
      slot.weekday < 1 ||
      slot.weekday > 7
    ) {
      issues.push(`周几编号无效：${slot.weekday}。`);
      continue;
    }
    const list = byWeekday.get(slot.weekday) ?? [];
    list.push({ start: slot.start, end: slot.end });
    byWeekday.set(slot.weekday, list);
  }
  for (const [weekday, slots] of byWeekday) {
    issues.push(...validateDaySlots(`周${weekday}`, slots));
  }
  if (draft.dateOverrides.length > 90) {
    issues.push("特殊日期覆盖最多支持 90 天。");
  }
  const seenDates = new Set<string>();
  for (const override of draft.dateOverrides) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(override.date)) {
      issues.push(`覆盖日期格式无效：${override.date}。`);
      continue;
    }
    if (seenDates.has(override.date)) {
      issues.push(`覆盖日期 ${override.date} 重复。`);
    }
    seenDates.add(override.date);
    if (
      override.dailyLimitMinutes !== undefined &&
      override.dailyLimitMinutes !== null &&
      (!Number.isInteger(override.dailyLimitMinutes) ||
        override.dailyLimitMinutes < 15 ||
        override.dailyLimitMinutes > 720)
    ) {
      issues.push(
        `覆盖日 ${override.date} 的每日上限须在 15 至 720 分钟之间。`,
      );
    }
    issues.push(...validateDaySlots(`覆盖日 ${override.date}`, override.slots));
  }
  return issues;
}

export function getAvailability() {
  return apiClient.get<Schema["Availability"]>("/availability");
}

export async function saveAvailability(
  payload: Schema["AvailabilityPutRequest"],
) {
  const csrfToken = await ensureCsrfToken();
  return apiClient.putJson<Schema["AvailabilityMutationResponse"]>(
    "/availability",
    payload,
    csrfToken,
  );
}
