import type { components } from "../../types/api.generated";
type Schema = components["schemas"];
type Slot = Schema["WeeklySlot"];
export interface AvailabilityDraft {
  revision: number;
  timezone: string;
  planningStartLocal: string;
  dailyLimitMinutes: number | string;
  weeklySlots: Slot[];
  dateOverrides: Schema["DateOverride"][];
}

// Only merge overlapping ranges. Adjacent slots may represent separate sessions.
export function mergeWeeklySlots(
  current: readonly Slot[],
  extra: readonly Slot[],
) {
  const sorted = [...current, ...extra].sort(
    (a, b) => a.weekday - b.weekday || a.start.localeCompare(b.start),
  );
  const merged: Slot[] = [];
  for (const slot of sorted) {
    const tail = merged.at(-1);
    if (tail && tail.weekday === slot.weekday && slot.start < tail.end) {
      if (slot.end > tail.end) tail.end = slot.end;
    } else merged.push({ ...slot });
  }
  return merged;
}

function isTimeSlot(value: unknown): value is Schema["TimeSlot"] {
  return (
    !!value &&
    typeof value === "object" &&
    "start" in value &&
    typeof value.start === "string" &&
    "end" in value &&
    typeof value.end === "string"
  );
}

// Incomplete inputs must also survive a refresh. Business validation runs on save.
export function readDraft(key: string): AvailabilityDraft | null {
  try {
    const d = JSON.parse(
      sessionStorage.getItem(key) ?? "null",
    ) as AvailabilityDraft | null;
    if (
      !d ||
      !Number.isInteger(d.revision) ||
      typeof d.timezone !== "string" ||
      typeof d.planningStartLocal !== "string" ||
      !(
        typeof d.dailyLimitMinutes === "number" || d.dailyLimitMinutes === ""
      ) ||
      !Array.isArray(d.weeklySlots) ||
      !d.weeklySlots.every(
        (s) => isTimeSlot(s) && Number.isInteger(s.weekday),
      ) ||
      !Array.isArray(d.dateOverrides) ||
      !d.dateOverrides.every(
        (o) =>
          typeof o.date === "string" &&
          Array.isArray(o.slots) &&
          o.slots.every(isTimeSlot) &&
          (o.dailyLimitMinutes == null ||
            typeof o.dailyLimitMinutes === "number"),
      )
    )
      return null;
    return d;
  } catch {
    return null;
  }
}
export function storeDraft(key: string, snapshot: string | null) {
  try {
    if (snapshot === null) sessionStorage.removeItem(key);
    else sessionStorage.setItem(key, snapshot);
    return true;
  } catch {
    return false;
  }
}
