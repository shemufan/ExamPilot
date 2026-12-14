export type Step = 15 | 30;
export function timeOptions(step: Step, end: boolean, current: string) {
  const values = Array.from({ length: 1440 / step + Number(end) }, (_, i) => {
    const minutes = i * step;
    return (
      String(Math.floor(minutes / 60)).padStart(2, "0") +
      ":" +
      String(minutes % 60).padStart(2, "0")
    );
  });
  // Keep exact times from previously saved schedules when changing the display interval.
  if (/^([01]\d|2[0-3]):[0-5]\d$/.test(current) && !values.includes(current))
    values.push(current);
  return values.sort();
}
export function duration(minutes: number) {
  if (!Number.isFinite(minutes) || minutes <= 0) return "—";
  const hours = Math.floor(minutes / 60),
    rest = minutes % 60;
  return [hours ? hours + " 小时" : "", rest ? rest + " 分钟" : ""]
    .filter(Boolean)
    .join(" ");
}
