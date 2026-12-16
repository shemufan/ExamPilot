import { mockEnabled } from "../api";
import { useSession } from "./session";
import { browserState } from "./storage";

export type ReadingPosition = {
  material: string;
  page: number;
  at?: number;
  fileName?: string;
  pageCount?: number;
};

export type NoteDraftRecord = {
  courseId: string;
  materialId: string;
  fileName: string;
  page: number;
  quote: string;
  text: string;
  at: number;
};

export type StudyActivity =
  | {
      type: "reading";
      courseId: string;
      materialId: string;
      fileName: string;
      page: number;
      pageCount: number;
      at: number;
    }
  | {
      type: "note_draft";
      courseId: string;
      materialId: string;
      fileName: string;
      page: number;
      at: number;
    }
  | {
      type: "assessment_done";
      courseId: string;
      assessmentId: string;
      wrongCount: number;
      score: number | null;
      at: number;
    };

const positions = browserState<Record<string, Record<string, ReadingPosition>>>(
  "ep-reading-position-v2",
  {},
  "localStorage",
);
const activities = browserState<Record<string, StudyActivity[]>>(
  "ep-study-activity-v1",
  {},
  "localStorage",
);
const noteDrafts = browserState<
  Record<string, Record<string, NoteDraftRecord>>
>("ep-note-draft-v1", {}, "localStorage");
const { user } = useSession();

function currentAccount() {
  return mockEnabled ? "demo" : user.value?.id;
}

export function recentReading(courseId: string, material?: string) {
  const account = currentAccount();
  return account
    ? positions.value[account]?.[
        material ? courseId + ":" + material : courseId
      ]
    : undefined;
}

export function rememberReading(
  courseId: string,
  material: string,
  page: number,
  meta?: { fileName?: string; pageCount?: number },
) {
  const account = currentAccount();
  if (!account || !courseId || !material || !Number.isInteger(page) || page < 1)
    return;
  const now = Date.now();
  const prev = positions.value[account]?.[courseId + ":" + material];
  const fileName = meta?.fileName ?? prev?.fileName;
  const pageCount = meta?.pageCount ?? prev?.pageCount;
  const entry: ReadingPosition = {
    material,
    page,
    at: now,
    ...(fileName ? { fileName } : {}),
    ...(pageCount ? { pageCount } : {}),
  };
  positions.value[account] = {
    ...positions.value[account],
    [courseId]: entry,
    [courseId + ":" + material]: entry,
  };
  if (fileName) {
    recordStudyActivity({
      type: "reading",
      courseId,
      materialId: material,
      fileName,
      page,
      pageCount: pageCount ?? 0,
      at: now,
    });
  }
}

export function recordStudyActivity(activity: StudyActivity) {
  const account = currentAccount();
  if (!account) return;
  const list = (activities.value[account] ?? []).filter(
    (item) =>
      !(item.type === activity.type && item.courseId === activity.courseId),
  );
  activities.value[account] = [activity, ...list].slice(0, 12);
}

export function recentStudyActivities(courseId?: string): StudyActivity[] {
  const account = currentAccount();
  if (!account) return [];
  const list = activities.value[account] ?? [];
  const filtered = courseId
    ? list.filter((item) => item.courseId === courseId)
    : list;
  return [...filtered].sort((a, b) => b.at - a.at);
}

export function saveNoteDraftActivity(draft: Omit<NoteDraftRecord, "at">) {
  const account = currentAccount();
  if (!account || !draft.materialId) return;
  const at = Date.now();
  noteDrafts.value[account] = {
    ...noteDrafts.value[account],
    [draft.materialId]: { ...draft, at },
  };
  recordStudyActivity({
    type: "note_draft",
    courseId: draft.courseId,
    materialId: draft.materialId,
    fileName: draft.fileName,
    page: draft.page,
    at,
  });
}

export function getNoteDraftActivity(
  materialId?: string,
  courseId?: string,
): NoteDraftRecord | undefined {
  const account = currentAccount();
  if (!account) return undefined;
  const map = noteDrafts.value[account];
  if (!map) return undefined;
  if (materialId) return map[materialId];
  const rows = Object.values(map).filter(
    (item) => !courseId || item.courseId === courseId,
  );
  return rows.sort((a, b) => b.at - a.at)[0];
}

export function clearNoteDraftActivity(materialId: string) {
  const account = currentAccount();
  if (!account) return;
  const map = noteDrafts.value[account];
  if (map && materialId in map) {
    const next = { ...map };
    delete next[materialId];
    noteDrafts.value[account] = next;
  }
  const list = activities.value[account];
  if (list?.length) {
    activities.value[account] = list.filter(
      (item) => !(item.type === "note_draft" && item.materialId === materialId),
    );
  }
}

export function formatRelativeTime(timestamp?: number, nowMs = Date.now()) {
  if (!timestamp || !Number.isFinite(timestamp)) return "";
  const diffMin = Math.max(0, Math.floor((nowMs - timestamp) / 60000));
  if (diffMin < 1) return "刚刚";
  if (diffMin < 60) return `${diffMin} 分钟前`;
  const dayFmt = new Intl.DateTimeFormat("sv-SE", {
    timeZone: "Asia/Shanghai",
  });
  const hmFmt = new Intl.DateTimeFormat("zh-CN", {
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
    timeZone: "Asia/Shanghai",
  });
  const targetDay = dayFmt.format(new Date(timestamp));
  const todayDay = dayFmt.format(new Date(nowMs));
  const yesterdayDay = dayFmt.format(new Date(nowMs - 86400000));
  const hm = hmFmt.format(new Date(timestamp));
  if (targetDay === todayDay) return `今天 ${hm}`;
  if (targetDay === yesterdayDay) return `昨天 ${hm}`;
  const mdFmt = new Intl.DateTimeFormat("zh-CN", {
    month: "numeric",
    day: "numeric",
    timeZone: "Asia/Shanghai",
  });
  return `${mdFmt.format(new Date(timestamp))} ${hm}`;
}
