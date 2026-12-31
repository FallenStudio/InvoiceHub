import { sanitizeHttpsUrl } from "./taxKbMarkdown";

export type HomeTaskScope = "day" | "week" | "month" | "year";

export interface HomeTaskItem {
  id: string;
  scope: HomeTaskScope;
  period_key: string;
  linked_date: string | null;
  scheduled_time?: string | null;
  deadline_date?: string | null;
  deadline_time?: string | null;
  content_md: string;
  note_md: string;
  completed: boolean;
  completed_date: string | null;
  completed_at: string | null;
  source_kind: "manual" | "tax_calendar";
  source_ref: string;
  sort_order: number;
  created_at: string;
  updated_at: string;
}

export interface HomeTaskCountSummary {
  total: number;
  completed: number;
  pending: number;
}

export interface HomeTaskScopeCount extends HomeTaskCountSummary {
  period_key: string;
}

export interface HomeTaskCalendarDaySummary extends HomeTaskCountSummary {
  completed_on_day: number;
  scheduled_pending?: number;
  deadline_pending?: number;
  scopes: HomeTaskScope[];
}

export interface HomeTaskDeadlineGroup {
  total: number;
  items: HomeTaskItem[];
}

export interface HomeTaskDeadlineReminders {
  as_of: string;
  overdue: HomeTaskDeadlineGroup;
  upcoming: HomeTaskDeadlineGroup;
}

export type DeadlineUrgencyState = "overdue" | "due-now" | "soon" | "today" | "upcoming";

export interface DeadlineStatusInfo {
  state: DeadlineUrgencyState;
  shortTag: string;
  countdown: string;
  deadlineLabel: string;
  diffMinutes: number;
}

export interface HomeTaskInlineNode {
  kind: "text" | "strong" | "em" | "code" | "del" | "link";
  text: string;
  href?: string;
}

export const HOME_TASK_SCOPES: readonly { id: HomeTaskScope; label: string; shortLabel: string }[] = [
  { id: "day", label: "日清单", shortLabel: "日" },
  { id: "week", label: "周计划", shortLabel: "周" },
  { id: "month", label: "月目标", shortLabel: "月" },
  { id: "year", label: "年规划", shortLabel: "年" },
];

const WEEKDAY_CN = ["周日", "周一", "周二", "周三", "周四", "周五", "周六"];
const TIME_HHMM_RE = /^([01]\d|2[0-3]):[0-5]\d$/;

/** Safe pure-TS inline Markdown parser for task items & notes (zero v-html). */
export function parseTaskInlineMarkdown(source: string): HomeTaskInlineNode[] {
  const text = String(source ?? "");
  if (!text) return [];
  const nodes: HomeTaskInlineNode[] = [];
  const pattern = /(\*\*[^*\n]+?\*\*|~~[^~\n]+?~~|`[^`\n]+?`|\[[^\]\n]+?\]\([^\s)]+?\)|\*[^*\n]+?\*)/g;
  let cursor = 0;

  for (const match of text.matchAll(pattern)) {
    const start = match.index ?? 0;
    if (start > cursor) {
      nodes.push({ kind: "text", text: text.slice(cursor, start) });
    }
    const token = match[0];
    if (token.startsWith("**") && token.endsWith("**")) {
      nodes.push({ kind: "strong", text: token.slice(2, -2) });
    } else if (token.startsWith("~~") && token.endsWith("~~")) {
      nodes.push({ kind: "del", text: token.slice(2, -2) });
    } else if (token.startsWith("`") && token.endsWith("`")) {
      nodes.push({ kind: "code", text: token.slice(1, -1) });
    } else if (token.startsWith("*") && token.endsWith("*")) {
      nodes.push({ kind: "em", text: token.slice(1, -1) });
    } else if (token.startsWith("[")) {
      const splitIdx = token.indexOf("](");
      const label = splitIdx > 1 ? token.slice(1, splitIdx) : token;
      const rawHref = splitIdx > 1 ? token.slice(splitIdx + 2, -1) : "";
      const safeHref = sanitizeHttpsUrl(rawHref);
      if (safeHref) {
        nodes.push({ kind: "link", text: label, href: safeHref });
      } else {
        nodes.push({ kind: "text", text: label });
      }
    }
    cursor = start + token.length;
  }

  if (cursor < text.length) {
    nodes.push({ kind: "text", text: text.slice(cursor) });
  }
  return nodes.length ? nodes : [{ kind: "text", text }];
}

export function formatLocalDate(date: Date): string {
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, "0");
  const d = String(date.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

export function formatLocalHHMM(date: Date): string {
  return `${String(date.getHours()).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}`;
}

export function todayLocalDate(now: Date = new Date()): string {
  return formatLocalDate(now);
}

export function parseLocalDate(raw: string | null | undefined): Date | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(raw || "").trim());
  if (!match) return null;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const date = new Date(year, month - 1, day);
  if (date.getFullYear() !== year || date.getMonth() !== month - 1 || date.getDate() !== day) {
    return null;
  }
  return date;
}

export function isValidTimeHHMM(raw: string | null | undefined): boolean {
  return TIME_HHMM_RE.test(String(raw || "").trim());
}

/** ISO-8601 Monday-first week key ("YYYY-Www"), matching Python date.isocalendar(). */
export function isoWeekKeyForDate(dateStr: string): string {
  const date = parseLocalDate(dateStr) ?? new Date();
  const utc = new Date(Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()));
  const dayNum = utc.getUTCDay() || 7;
  utc.setUTCDate(utc.getUTCDate() + 4 - dayNum);
  const isoYear = utc.getUTCFullYear();
  const yearStart = new Date(Date.UTC(isoYear, 0, 1));
  const weekNo = Math.ceil((((utc.getTime() - yearStart.getTime()) / 86_400_000) + 1) / 7);
  return `${isoYear}-W${String(weekNo).padStart(2, "0")}`;
}

/** Monday..Sunday date range for a given anchor date's ISO week. */
export function isoWeekRangeForDate(dateStr: string): { start: string; end: string } {
  const date = parseLocalDate(dateStr) ?? new Date();
  const dayOfWeek = (date.getDay() + 6) % 7; // Mon=0 .. Sun=6
  const monday = new Date(date.getFullYear(), date.getMonth(), date.getDate() - dayOfWeek);
  const sunday = new Date(monday.getFullYear(), monday.getMonth(), monday.getDate() + 6);
  return { start: formatLocalDate(monday), end: formatLocalDate(sunday) };
}

export function periodKeyForDate(scope: HomeTaskScope, dateStr: string): string {
  const safe = parseLocalDate(dateStr) ? dateStr : todayLocalDate();
  if (scope === "day") return safe;
  if (scope === "week") return isoWeekKeyForDate(safe);
  if (scope === "month") return safe.slice(0, 7);
  return safe.slice(0, 4);
}

export function isDateInPeriod(dateStr: string, scope: HomeTaskScope, periodKey: string): boolean {
  if (!parseLocalDate(dateStr)) return false;
  return periodKeyForDate(scope, dateStr) === periodKey;
}

// 截止日和完成日可以落在下个周期。提醒与日历回跳都要命中清单查询使用的 period_key。
export function taskScopeDate(
  task: Pick<HomeTaskItem, "scope" | "period_key" | "linked_date" | "deadline_date">,
  selectedDate: string,
): string {
  const { scope, period_key: period } = task;
  for (const date of [task.linked_date, task.deadline_date, selectedDate]) {
    if (date && isDateInPeriod(date, scope, period)) return date;
  }
  if (scope === "day") return period;
  if (scope === "month") return period + "-01";
  if (scope === "year") return period + "-01-01";
  // ISO 第 1 周必含 1 月 4 日，其周一可能在上个自然年。
  const firstMonday = isoWeekRangeForDate(period.slice(0, 4) + "-01-04").start;
  return shiftAnchorDate("week", firstMonday, Number(period.slice(-2)) - 1);
}

export function shiftAnchorDate(scope: HomeTaskScope, dateStr: string, delta: number): string {
  const base = parseLocalDate(dateStr) ?? new Date();
  if (scope === "day") {
    return formatLocalDate(new Date(base.getFullYear(), base.getMonth(), base.getDate() + delta));
  }
  if (scope === "week") {
    return formatLocalDate(new Date(base.getFullYear(), base.getMonth(), base.getDate() + delta * 7));
  }
  if (scope === "month") {
    const targetMonthIndex = base.getMonth() + delta;
    const first = new Date(base.getFullYear(), targetMonthIndex, 1);
    const maxDay = new Date(first.getFullYear(), first.getMonth() + 1, 0).getDate();
    return formatLocalDate(new Date(first.getFullYear(), first.getMonth(), Math.min(base.getDate(), maxDay)));
  }
  const targetYear = Math.min(2100, Math.max(2000, base.getFullYear() + delta));
  const maxDay = new Date(targetYear, base.getMonth() + 1, 0).getDate();
  return formatLocalDate(new Date(targetYear, base.getMonth(), Math.min(base.getDate(), maxDay)));
}

export function endOfMonthDate(dateStr: string): string {
  const base = parseLocalDate(dateStr) ?? new Date();
  return formatLocalDate(new Date(base.getFullYear(), base.getMonth() + 1, 0));
}

export function nextWeekdayDate(dateStr: string, targetIsoWeekday: number): string {
  // targetIsoWeekday: Mon=1 .. Fri=5 .. Sun=7; picks this week's target day if >= today else next week.
  const base = parseLocalDate(dateStr) ?? new Date();
  const currentIso = base.getDay() || 7;
  let offset = targetIsoWeekday - currentIso;
  if (offset < 0) offset += 7;
  return formatLocalDate(new Date(base.getFullYear(), base.getMonth(), base.getDate() + offset));
}

export function shortMonthDay(dateStr: string | null | undefined): string {
  if (!dateStr || !/^\d{4}-\d{2}-\d{2}$/.test(dateStr)) return "";
  return `${Number(dateStr.slice(5, 7))}月${Number(dateStr.slice(8, 10))}日`;
}

export function compactDateTag(dateStr: string | null | undefined): string {
  if (!dateStr || !/^\d{4}-\d{2}-\d{2}$/.test(dateStr)) return "";
  return `${dateStr.slice(5, 7)}-${dateStr.slice(8, 10)}`;
}

export function calendarDayDiff(fromDateStr: string, toDateStr: string): number {
  const from = parseLocalDate(fromDateStr);
  const to = parseLocalDate(toDateStr);
  if (!from || !to) return 0;
  const fromUtc = Date.UTC(from.getFullYear(), from.getMonth(), from.getDate());
  const toUtc = Date.UTC(to.getFullYear(), to.getMonth(), to.getDate());
  return Math.round((toUtc - fromUtc) / 86_400_000);
}

/** Validate schedule date/time vs deadline date/time (mirrors backend 422 rules). */
export function validateScheduleAndDeadline(
  scheduleDate: string | null | undefined,
  scheduleTime: string | null | undefined,
  deadlineDate: string | null | undefined,
  deadlineTime: string | null | undefined,
): { valid: boolean; message: string } {
  const sDate = (scheduleDate || "").trim();
  const sTime = (scheduleTime || "").trim();
  const dDate = (deadlineDate || "").trim();
  const dTime = (deadlineTime || "").trim();

  if (sDate && !parseLocalDate(sDate)) {
    return { valid: false, message: "请填写有效的日程日期。" };
  }
  if (sTime && !isValidTimeHHMM(sTime)) {
    return { valid: false, message: "日程时刻须为 24 小时制 HH:MM。" };
  }
  if (sTime && !sDate) {
    return { valid: false, message: "设置日程时刻前请先选择日程日期。" };
  }
  if (dDate && !parseLocalDate(dDate)) {
    return { valid: false, message: "请填写有效的截止日期。" };
  }
  if (dTime && !isValidTimeHHMM(dTime)) {
    return { valid: false, message: "截止时刻须为 24 小时制 HH:MM。" };
  }
  if (dTime && !dDate) {
    return { valid: false, message: "设置截止时刻前请先选择截止日期。" };
  }
  if (sDate && dDate) {
    if (dDate < sDate) {
      return { valid: false, message: "截止日期不能早于日程日期。" };
    }
    if (dDate === sDate && sTime && dTime && dTime < sTime) {
      return { valid: false, message: "截止时刻不能早于日程时刻。" };
    }
  }
  return { valid: true, message: "" };
}

/** Format strike-through completion time in the user's local timezone. */
export function formatCompletedTimestamp(
  completedAt: string | null | undefined,
  completedDate: string | null | undefined,
  now: Date = new Date(),
): { shortLabel: string; tooltip: string } {
  const todayStr = formatLocalDate(now);
  const curYear = now.getFullYear();

  if (completedAt) {
    const dt = new Date(completedAt);
    if (!Number.isNaN(dt.getTime())) {
      const localDay = formatLocalDate(dt);
      const localYear = dt.getFullYear();
      const hhmm = formatLocalHHMM(dt);
      const sec = String(dt.getSeconds()).padStart(2, "0");
      const fullLocal = `${localYear}年${dt.getMonth() + 1}月${dt.getDate()}日 ${hhmm}:${sec}`;

      const recordedDate = completedDate && parseLocalDate(completedDate) ? completedDate : localDay;
      const recordedYear = Number(recordedDate.slice(0, 4));
      let shortLabel: string;
      if (recordedDate === todayStr) {
        shortLabel = `${hhmm} 完成`;
      } else if (recordedYear === curYear) {
        shortLabel = `${compactDateTag(recordedDate)} ${hhmm} 完成`;
      } else {
        shortLabel = `${recordedDate} ${hhmm} 完成`;
      }

      const tooltip =
        completedDate && completedDate !== localDay
          ? `${fullLocal} 划去完成（日历归属 ${completedDate}，点击查看）`
          : `${fullLocal} 完成（点击在日历查看）`;
      return { shortLabel, tooltip };
    }
  }

  if (completedDate && parseLocalDate(completedDate)) {
    const year = Number(completedDate.slice(0, 4));
    const shortDate = year === curYear ? compactDateTag(completedDate) : completedDate;
    return {
      shortLabel: `${shortDate} 完成`,
      tooltip: `完成记录：${completedDate}（点击在日历查看）`,
    };
  }
  return { shortLabel: "已完成", tooltip: "已完成" };
}

function formatDurationMinutes(absMinutes: number): string {
  if (absMinutes < 60) return `${Math.max(1, absMinutes)} 分钟`;
  const hours = Math.floor(absMinutes / 60);
  const mins = absMinutes % 60;
  if (hours < 24) {
    return mins > 0 ? `${hours} 小时 ${mins} 分` : `${hours} 小时`;
  }
  const days = Math.floor(hours / 24);
  const remHours = hours % 24;
  return days < 3 && remHours > 0 ? `${days} 天 ${remHours} 小时` : `${days} 天`;
}

/**
 * Compute live local-time deadline status & countdown.
 * Matches backend cutoff semantics: timed deadlines enter overdue at the minute AFTER deadline_time;
 * date-only deadlines stay "今日截止" all day and enter overdue at 00:00 of the next day.
 */
export function computeDeadlineStatus(
  deadlineDate: string | null | undefined,
  deadlineTime: string | null | undefined,
  now: Date = new Date(),
): DeadlineStatusInfo | null {
  const dDate = (deadlineDate || "").trim();
  const parsedDate = parseLocalDate(dDate);
  if (!parsedDate) return null;

  const dTime = (deadlineTime || "").trim();
  const hasTime = isValidTimeHHMM(dTime);
  const todayStr = formatLocalDate(now);
  const curYear = now.getFullYear();
  const dayDiff = calendarDayDiff(todayStr, dDate);
  const datePart = parsedDate.getFullYear() === curYear ? compactDateTag(dDate) : dDate;
  const deadlineLabel = hasTime ? `${datePart} ${dTime}` : datePart;

  if (hasTime) {
    const [hh, mm] = dTime.split(":").map(Number);
    const nowMinute = new Date(now.getFullYear(), now.getMonth(), now.getDate(), now.getHours(), now.getMinutes());
    const targetMinute = new Date(parsedDate.getFullYear(), parsedDate.getMonth(), parsedDate.getDate(), hh!, mm!);
    const diffMinutes = Math.round((targetMinute.getTime() - nowMinute.getTime()) / 60_000);

    if (diffMinutes < 0) {
      const overdueText =
        dayDiff < -1 ? `已逾期 ${Math.abs(dayDiff)} 天` : `已逾期 ${formatDurationMinutes(Math.abs(diffMinutes))}`;
      return { state: "overdue", shortTag: "已逾期", countdown: overdueText, deadlineLabel, diffMinutes };
    }
    if (diffMinutes === 0) {
      return { state: "due-now", shortTag: "到点", countdown: `${dTime} 到点`, deadlineLabel, diffMinutes: 0 };
    }
    if (dayDiff === 0) {
      const state: DeadlineUrgencyState = diffMinutes <= 60 ? "soon" : "today";
      return {
        state,
        shortTag: "今天",
        countdown: `${dTime} · 余 ${formatDurationMinutes(diffMinutes)}`,
        deadlineLabel,
        diffMinutes,
      };
    }
    if (dayDiff === 1) {
      return {
        state: "soon",
        shortTag: "明天",
        countdown: diffMinutes < 24 * 60 ? `${dTime} · 余 ${formatDurationMinutes(diffMinutes)}` : `明天 ${dTime}`,
        deadlineLabel,
        diffMinutes,
      };
    }
    if (dayDiff <= 3) {
      return {
        state: "soon",
        shortTag: `${dayDiff}天后`,
        countdown: `${deadlineLabel} · 余 ${dayDiff} 天`,
        deadlineLabel,
        diffMinutes,
      };
    }
    return {
      state: "upcoming",
      shortTag: datePart,
      countdown: `${dTime} · 余 ${dayDiff} 天`,
      deadlineLabel,
      diffMinutes,
    };
  }

  // Date-only deadline: overdue starts at 00:00 the day after deadline_date.
  const endOfDayMinutes = (dayDiff + 1) * 1440 - (now.getHours() * 60 + now.getMinutes());
  if (dayDiff < 0) {
    return {
      state: "overdue",
      shortTag: "已逾期",
      countdown: `已逾期 ${Math.abs(dayDiff)} 天`,
      deadlineLabel,
      diffMinutes: dayDiff * 1440,
    };
  }
  if (dayDiff === 0) {
    return { state: "today", shortTag: "今天", countdown: "今日截止", deadlineLabel, diffMinutes: endOfDayMinutes };
  }
  if (dayDiff === 1) {
    return { state: "soon", shortTag: "明天", countdown: "明天截止", deadlineLabel, diffMinutes: endOfDayMinutes };
  }
  if (dayDiff <= 3) {
    return {
      state: "soon",
      shortTag: `${dayDiff}天后`,
      countdown: `余 ${dayDiff} 天`,
      deadlineLabel,
      diffMinutes: endOfDayMinutes,
    };
  }
  return {
    state: "upcoming",
    shortTag: datePart,
    countdown: `余 ${dayDiff} 天`,
    deadlineLabel,
    diffMinutes: endOfDayMinutes,
  };
}

/** Check whether a pending task with a schedule date can be snoozed to tomorrow (+1 day). */
export function getSnoozePlan(
  task: HomeTaskItem,
  now: Date = new Date(),
): { visible: boolean; allowed: boolean; targetDate: string; label: string; reason: string } {
  if (task.completed || !task.linked_date) {
    return { visible: false, allowed: false, targetDate: "", label: "", reason: "" };
  }
  const todayStr = formatLocalDate(now);
  const tomorrowStr = shiftAnchorDate("day", todayStr, 1);
  const nextFromLinked = shiftAnchorDate("day", task.linked_date, 1);
  // Tasks scheduled today or in the past jump to tomorrow; future tasks shift forward by 1 day.
  const targetDate = task.linked_date <= todayStr ? tomorrowStr : nextFromLinked;
  const label = targetDate === tomorrowStr ? "延至明天" : "顺延1天";

  const check = validateScheduleAndDeadline(
    targetDate,
    task.scheduled_time ?? null,
    task.deadline_date ?? null,
    task.deadline_time ?? null,
  );
  if (!check.valid) {
    return {
      visible: true,
      allowed: false,
      targetDate,
      label,
      reason: `顺延至 ${shortMonthDay(targetDate)} 将超过截止时间，请先调整截止时间`,
    };
  }
  return {
    visible: true,
    allowed: true,
    targetDate,
    label,
    reason: `将日程顺延至 ${shortMonthDay(targetDate)}${task.scheduled_time ? ` ${task.scheduled_time}` : ""}（保留原截止时间）`,
  };
}

export function formatPeriodHeading(
  scope: HomeTaskScope,
  anchorDate: string,
  now: Date = new Date(),
): { title: string; subtitle: string; periodKey: string } {
  const date = parseLocalDate(anchorDate) ?? now;
  const safeDate = formatLocalDate(date);
  const periodKey = periodKeyForDate(scope, safeDate);
  const today = formatLocalDate(now);

  if (scope === "day") {
    const weekday = WEEKDAY_CN[date.getDay()] ?? "";
    const rel = safeDate === today ? "今天 · " : "";
    return {
      title: `${date.getFullYear()} 年 ${date.getMonth() + 1} 月 ${date.getDate()} 日`,
      subtitle: `${rel}${weekday}`,
      periodKey,
    };
  }
  if (scope === "week") {
    const range = isoWeekRangeForDate(safeDate);
    const weekNum = Number(periodKey.slice(-2));
    const rel = periodKey === isoWeekKeyForDate(today) ? "本周 · " : "";
    return {
      title: `${periodKey.slice(0, 4)} 年第 ${weekNum} 周`,
      subtitle: `${rel}${shortMonthDay(range.start)} 至 ${shortMonthDay(range.end)}`,
      periodKey,
    };
  }
  if (scope === "month") {
    const rel = periodKey === today.slice(0, 7) ? "本月 · " : "";
    return {
      title: `${date.getFullYear()} 年 ${date.getMonth() + 1} 月`,
      subtitle: `${rel}月度重点清单`,
      periodKey,
    };
  }
  const rel = periodKey === today.slice(0, 4) ? "今年 · " : "";
  return {
    title: `${date.getFullYear()} 年度清单`,
    subtitle: `${rel}年度里程碑与复盘`,
    periodKey,
  };
}

export function scopeShortLabel(scope: HomeTaskScope): string {
  return HOME_TASK_SCOPES.find((item) => item.id === scope)?.shortLabel ?? scope;
}

export function isMultiLineMarkdown(raw: string): boolean {
  const lines = String(raw || "")
    .replace(/\r\n/g, "\n")
    .split("\n")
    .map((line) => line.trim())
    .filter((line) => line && !/^#{1,6}\s+/.test(line));
  return lines.length > 1;
}

export function formatTasksAsMarkdown(heading: string, tasks: readonly HomeTaskItem[]): string {
  const lines: string[] = [`## ${heading}`];
  for (const task of tasks) {
    const box = task.completed ? "[x]" : "[ ]";
    const timePrefix = task.scheduled_time ? `${task.scheduled_time} ` : "";
    const linkedSuffix =
      task.scope !== "day" && task.linked_date ? `（关联 ${task.linked_date}）` : "";
    const deadlineSuffix = task.deadline_date
      ? `（截止 ${task.deadline_date}${task.deadline_time ? ` ${task.deadline_time}` : ""}）`
      : "";
    const completedSuffix = task.completed && task.completed_date ? `（完成于 ${task.completed_date}）` : "";
    lines.push(`- ${box} ${timePrefix}${task.content_md}${linkedSuffix}${deadlineSuffix}${completedSuffix}`);
    if (task.note_md.trim()) {
      for (const noteLine of task.note_md.trim().split(/\r?\n/)) {
        if (noteLine.trim()) lines.push(`  > ${noteLine.trim()}`);
      }
    }
  }
  return lines.join("\n");
}
