import { mockEnabled } from "../api";
import { useSession } from "./session";
import { browserState } from "./storage";

type ReadingPosition = { material: string; page: number };
const positions = browserState<Record<string, Record<string, ReadingPosition>>>(
  "ep-reading-position",
  {},
  "sessionStorage",
);
const { user } = useSession();

export function recentReading(courseId: string) {
  const account = mockEnabled ? "demo" : user.value?.id;
  return account ? positions.value[account]?.[courseId] : undefined;
}

export function rememberReading(
  courseId: string,
  material: string,
  page: number,
) {
  const account = mockEnabled ? "demo" : user.value?.id;
  if (!account || !courseId || !material || !Number.isInteger(page) || page < 1)
    return;
  positions.value[account] = {
    ...positions.value[account],
    [courseId]: { material, page },
  };
}
