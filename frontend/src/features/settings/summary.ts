import type { components } from "../../types/api.generated";
type Schema = components["schemas"];
export function weeklyMinutes(slots: Schema["WeeklySlot"][]) {
  const totals = Array<number>(7).fill(0);
  const minutes = (time: string) =>
    Number(time.slice(0, 2)) * 60 + Number(time.slice(3, 5));
  for (const { weekday, start, end } of slots)
    totals[weekday - 1] += minutes(end) - minutes(start);
  return totals;
}
export function authorizedCourses(
  items: Pick<Schema["ModelConsent"], "status" | "expiresAt" | "courseIds">[],
  now: number,
) {
  return new Set(
    items
      .filter((x) => x.status === "active" && Date.parse(x.expiresAt) > now)
      .flatMap((x) => x.courseIds),
  ).size;
}
