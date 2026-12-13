import type { components } from "../../types/api.generated";

type Availability = components["schemas"]["Availability"];
type Course = Pick<components["schemas"]["Course"], "name" | "examAt">;

// Compare wall-clock slots in the saved timezone, including overrides that
// deliberately replace a weekly schedule with an empty day.
function hasWindow(data: Availability, start: number, deadline: number) {
  if (start >= deadline) return false;
  const formatter = new Intl.DateTimeFormat("sv-SE", {
    timeZone: data.timezone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  });
  const [first, from] = formatter.format(start).split(" ");
  const [last, until] = formatter.format(deadline).split(" ");
  const overrides = new Map(data.dateOverrides.map((d) => [d.date, d.slots]));
  const weekly = data.weeklySlots;
  const intersects = (
    date: string,
    slots: Availability["dateOverrides"][number]["slots"],
  ) =>
    date >= first &&
    date <= last &&
    slots.some(
      (slot) =>
        (date !== first || slot.end > from) &&
        (date !== last || slot.start < until),
    );
  if (data.dateOverrides.some((d) => intersects(d.date, d.slots))) return true;
  if (!weekly.length) return false;
  // UTC here is only a calendar counter. Durations and feasibility stay server-side.
  const day = new Date(first);
  for (let date = first; date <= last; date = day.toISOString().slice(0, 10)) {
    if (
      !overrides.has(date) &&
      intersects(
        date,
        weekly.filter((slot) => slot.weekday === (day.getUTCDay() || 7)),
      )
    )
      return true;
    day.setUTCDate(day.getUTCDate() + 1);
  }
  return false;
}

export function checkPlanningTime(
  data: Availability,
  courses: Course[],
  now = Date.now(),
) {
  const invalid = courses.filter(
    (c) => !c.examAt || !(Date.parse(c.examAt) > now),
  );
  if (invalid.length)
    return {
      blocked: true,
      target: "/courses",
      message:
        invalid.map((c) => c.name).join("、") +
        "尚未设置未来的考试时间。请修改考试时间或取消勾选。",
    };
  const target = "/availability";
  if (
    !data.revision ||
    !data.planningStartAt ||
    data.dailyLimitMinutes <= 0 ||
    (!data.weeklySlots.length &&
      !data.dateOverrides.some((d) => d.slots.length))
  )
    return {
      blocked: true,
      target,
      message:
        "请先保存至少一个考前学习时段。每日学习上限只限制时长，不会自动安排时间。",
    };
  const start = Math.max(
    Math.ceil(now / 60000) * 60000,
    Date.parse(data.planningStartAt),
  );
  const unavailable = courses.filter(
    (c) => !hasWindow(data, start, Date.parse(c.examAt!)),
  );
  if (unavailable.length)
    return {
      blocked: unavailable.length === courses.length,
      target,
      message:
        unavailable.map((c) => c.name).join("、") +
        "在规划起点至考试之间没有可用时段。请检查规划起点、每周时段和特殊日期。",
    };
  return null;
}
