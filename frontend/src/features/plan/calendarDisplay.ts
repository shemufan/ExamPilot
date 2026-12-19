type Course = { id: string; name: string; examAt: string | null };
export function examEvents(courses: Course[]) {
  return courses.flatMap((course) => {
    const start = course.examAt ? Date.parse(course.examAt) : NaN;
    if (!Number.isFinite(start)) return [];
    return [
      {
        id: "exam:" + course.id,
        title: course.name + "考试",
        start: new Date(start).toISOString(),
        end: new Date(start + 3600000).toISOString(),
        classNames: ["exam-event"],
        editable: false,
        extendedProps: { exam: true, course: course.name },
      },
    ];
  });
}
export function firstStudyDay(
  tasks: readonly { start: string; done: boolean }[],
  fallback = new Date(),
) {
  const first = Math.min(
    ...tasks
      .filter((t) => !t.done)
      .map((t) => Date.parse(t.start))
      .filter(Number.isFinite),
  );
  return Number.isFinite(first) ? new Date(first) : fallback;
}
export function pendingFirst<T>(
  tasks: readonly T[],
  done: (task: T) => boolean,
) {
  return [...tasks].sort((a, b) => Number(done(a)) - Number(done(b)));
}
export function splitHistoryTasks<T>(
  tasks: readonly T[],
  done: (task: T) => boolean,
) {
  return {
    scheduled: tasks.filter((task) => !done(task)),
    history: tasks.filter((task) => done(task)),
  };
}

const recordsPerPage = 10;

export function taskPageForIndex(index: number) {
  return Math.floor(Math.max(0, index) / recordsPerPage) + 1;
}

export function taskRecordPage<T>(records: readonly T[], requested: number) {
  const total = records.length;
  const pages = taskPageForIndex(total - 1);
  const page = Math.min(Math.max(1, requested), pages);
  const start = (page - 1) * recordsPerPage;
  return {
    page,
    pages,
    total,
    items: records.slice(start, start + recordsPerPage),
  };
}
