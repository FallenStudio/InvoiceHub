import { defineStore } from "pinia";
import { computed, ref } from "vue";
import { ApiError, request } from "../api/client";
import { errorText } from "../format";
import {
  type HomeTaskCalendarDaySummary,
  type HomeTaskCountSummary,
  type HomeTaskDeadlineReminders,
  type HomeTaskItem,
  type HomeTaskScope,
  type HomeTaskScopeCount,
  computeDeadlineStatus,
  formatLocalDate,
  getSnoozePlan,
  periodKeyForDate,
  shiftAnchorDate,
  todayLocalDate,
} from "../homeTasksMarkdown";
import { toast } from "../toast";

interface HomeTasksListResponse {
  ok: boolean;
  tasks?: HomeTaskItem[];
  counts?: HomeTaskCountSummary;
  scope_counts?: Partial<Record<HomeTaskScope, HomeTaskScopeCount>>;
  calendar_month?: string;
  calendar_days?: Record<string, HomeTaskCalendarDaySummary>;
  date_activity?: HomeTaskItem[];
  deadline_reminders?: HomeTaskDeadlineReminders;
}

interface HomeTaskCreateResponse {
  ok: boolean;
  task: HomeTaskItem;
  tasks: HomeTaskItem[];
  created_count: number;
  duplicate?: boolean;
}

interface HomeTaskRestoreResponse {
  ok: boolean;
  restored_count: number;
  task: HomeTaskItem;
  tasks: HomeTaskItem[];
}

interface HomeTaskMutationResponse {
  ok: boolean;
  task: HomeTaskItem;
}

interface HomeTaskDeleteResponse {
  ok: boolean;
  deleted_id: string;
  task: HomeTaskItem;
  undo_token?: string;
}

interface HomeTaskClearCompletedResponse {
  ok: boolean;
  deleted_count: number;
  deleted_tasks: HomeTaskItem[];
  undo_token?: string;
}

const DEFAULT_DEADLINE_LIMIT = 3;
const EXPANDED_DEADLINE_LIMIT = 50;

function emptyCounts(): HomeTaskCountSummary {
  return { total: 0, completed: 0, pending: 0 };
}

function defaultScopeCounts(anchorDate: string): Record<HomeTaskScope, HomeTaskScopeCount> {
  return {
    day: { period_key: periodKeyForDate("day", anchorDate), total: 0, completed: 0, pending: 0 },
    week: { period_key: periodKeyForDate("week", anchorDate), total: 0, completed: 0, pending: 0 },
    month: { period_key: periodKeyForDate("month", anchorDate), total: 0, completed: 0, pending: 0 },
    year: { period_key: periodKeyForDate("year", anchorDate), total: 0, completed: 0, pending: 0 },
  };
}

// Local home task checklist store (SQLite-backed via /api/v1/workspace/tasks).
// Keeps Day/Week/Month/Year schedules, global deadline reminders, and the 12366 filing calendar
// synchronized through one shared minute clock and generation-guarded month caches.
export const useHomeTasksStore = defineStore("homeTasks", () => {
  const nowMs = ref(Date.now());
  const nowDate = computed(() => new Date(nowMs.value));
  const today = computed(() => formatLocalDate(nowDate.value));

  const initialDate = todayLocalDate(new Date(nowMs.value));
  const scope = ref<HomeTaskScope>("day");
  const selectedDate = ref(initialDate);
  const calendarMonth = ref(initialDate.slice(0, 7));
  const hideCompleted = ref(false);

  const tasks = ref<HomeTaskItem[]>([]);
  const counts = ref<HomeTaskCountSummary>(emptyCounts());
  const scopeCounts = ref<Record<HomeTaskScope, HomeTaskScopeCount>>(defaultScopeCounts(initialDate));
  const deadlineReminders = ref<HomeTaskDeadlineReminders | null>(null);
  const deadlineExpanded = ref(false);
  const deadlineCollapsed = ref(false);
  const loadingMoreOverdue = ref(false);
  const loadingMoreUpcoming = ref(false);
  let reminderGen = 0;

  // Per-month task summary cache with generation guards so cross-month embedded week strips
  // (e.g. Dec 28 - Jan 3) stay fresh across mutations and discard late out-of-order responses.
  const calendarDaysByMonth = ref<Record<string, Record<string, HomeTaskCalendarDaySummary>>>({});
  const monthSummaryGen = new Map<string, number>();
  const calendarDays = computed<Record<string, HomeTaskCalendarDaySummary>>(() => {
    const merged: Record<string, HomeTaskCalendarDaySummary> = {};
    for (const monthDays of Object.values(calendarDaysByMonth.value)) {
      Object.assign(merged, monthDays);
    }
    return merged;
  });
  const dateActivity = ref<HomeTaskItem[]>([]);

  const loading = ref(false);
  const saving = ref(false);
  const error = ref("");
  let loadGen = 0;
  let listPeriod = "";
  let activityDate = "";

  // Shared minute-resolution clock across HomeTaskBoard & TaxFilingCalendarCard.
  let clockSubscribers = 0;
  let clockTimer: ReturnType<typeof setInterval> | null = null;
  let lastClockDay = initialDate;
  let lastDeadlineRefreshMinute = -1;
  const alertedDeadlineKeys = new Set<string>();

  const activePeriodKey = computed(() => periodKeyForDate(scope.value, selectedDate.value));
  const visibleTasks = computed(() =>
    hideCompleted.value ? tasks.value.filter((item) => !item.completed) : tasks.value,
  );
  const totalDeadlineCount = computed(() => {
    const r = deadlineReminders.value;
    if (!r) return 0;
    return (r.overdue?.total ?? 0) + (r.upcoming?.total ?? 0);
  });

  function checkApproachingDeadlineToast(): void {
    const r = deadlineReminders.value;
    if (!r) return;
    const now = new Date(nowMs.value);
    const candidates = [...(r.upcoming?.items ?? []), ...(r.overdue?.items ?? [])];
    for (const task of candidates) {
      if (task.completed || !task.deadline_date || !task.deadline_time) continue;
      const status = computeDeadlineStatus(task.deadline_date, task.deadline_time, now);
      if (!status) continue;
      if (status.diffMinutes >= 0 && status.diffMinutes <= 15) {
        const bucket = status.diffMinutes === 0 ? "due-now" : "soon-15";
        const key = `${task.id}:${task.deadline_date}:${task.deadline_time}:${bucket}`;
        if (!alertedDeadlineKeys.has(key)) {
          alertedDeadlineKeys.add(key);
          const snippet = task.content_md.replace(/[*`~]/g, "").slice(0, 28);
          toast(
            status.diffMinutes === 0
              ? `截止提醒：「${snippet}」已到截止时刻 ${task.deadline_time}`
              : `截止提醒：「${snippet}」将于 ${task.deadline_time} 截止（余 ${status.diffMinutes} 分钟）`,
          );
          break;
        }
      }
    }
  }

  function syncClock(): void {
    nowMs.value = Date.now();
    const currentDay = formatLocalDate(new Date(nowMs.value));
    // 两组提醒分别分页，跨过最早截止时刻后需向服务端补齐新一页和总数，不能只移动当前可见行。
    const first = deadlineReminders.value?.upcoming?.items[0];
    const minute = Math.floor(nowMs.value / 60_000);
    const crossed = first && computeDeadlineStatus(first.deadline_date, first.deadline_time, nowDate.value)?.state === "overdue";
    if (currentDay !== lastClockDay || (crossed && !loading.value && !saving.value && lastDeadlineRefreshMinute !== minute)) {
      lastClockDay = currentDay;
      lastDeadlineRefreshMinute = minute;
      void load(true);
    } else {
      checkApproachingDeadlineToast();
    }
  }

  function onVisibilityOrFocus(): void {
    if (typeof document !== "undefined" && document.hidden) return;
    syncClock();
  }

  function attachClock(): void {
    clockSubscribers += 1;
    if (clockSubscribers > 1) return;
    syncClock();
    if (typeof window !== "undefined") {
      clockTimer = setInterval(syncClock, 30_000);
      window.addEventListener("focus", onVisibilityOrFocus);
      document.addEventListener("visibilitychange", onVisibilityOrFocus);
    }
  }

  function detachClock(): void {
    clockSubscribers = Math.max(0, clockSubscribers - 1);
    if (clockSubscribers > 0) return;
    if (clockTimer !== null) {
      clearInterval(clockTimer);
      clockTimer = null;
    }
    if (typeof window !== "undefined") {
      window.removeEventListener("focus", onVisibilityOrFocus);
      document.removeEventListener("visibilitychange", onVisibilityOrFocus);
    }
  }

  function bumpAllMonthGens(): void {
    for (const [ym, gen] of monthSummaryGen.entries()) {
      monthSummaryGen.set(ym, gen + 1);
    }
  }

  function pruneOtherMonthCaches(keepMonth: string): void {
    bumpAllMonthGens();
    const kept = calendarDaysByMonth.value[keepMonth];
    calendarDaysByMonth.value = kept ? { [keepMonth]: kept } : {};
  }

  async function load(silent = false): Promise<void> {
    const gen = ++loadGen;
    // 切换时先撤下旧清单与当日活动，防止慢响应或读取失败时在新标题下操作旧任务。
    const period = `${scope.value}:${activePeriodKey.value}`;
    if (listPeriod !== period) {
      listPeriod = period;
      tasks.value = [];
      counts.value = emptyCounts();
    }
    if (activityDate !== selectedDate.value) {
      activityDate = selectedDate.value;
      dateActivity.value = [];
      scopeCounts.value = defaultScopeCounts(selectedDate.value);
    }
    if (!silent) loading.value = true;
    error.value = "";
    const deadlineLimit = deadlineExpanded.value ? EXPANDED_DEADLINE_LIMIT : DEFAULT_DEADLINE_LIMIT;
    const params = new URLSearchParams({
      scope: scope.value,
      period_key: activePeriodKey.value,
      month: calendarMonth.value,
      date: selectedDate.value,
      include_completed: "true",
      deadline_limit: String(deadlineLimit),
      deadline_offset: "0",
    });
    try {
      const res = await request<HomeTasksListResponse>(`/api/v1/workspace/tasks?${params.toString()}`);
      if (gen !== loadGen) return;
      // Gracefully tolerate minimal test stubs returning `{ ok: true }` without full task fields.
      tasks.value = Array.isArray(res.tasks) ? res.tasks : [];
      counts.value = res.counts && typeof res.counts.total === "number" ? res.counts : emptyCounts();
      const baseScopes = defaultScopeCounts(selectedDate.value);
      if (res.scope_counts && typeof res.scope_counts === "object") {
        for (const key of ["day", "week", "month", "year"] as const) {
          if (res.scope_counts[key]) baseScopes[key] = res.scope_counts[key]!;
        }
      }
      scopeCounts.value = baseScopes;
      const fetchedMonth = typeof res.calendar_month === "string" && /^\d{4}-\d{2}$/.test(res.calendar_month)
        ? res.calendar_month
        : calendarMonth.value;
      const nextMonthDays = res.calendar_days && typeof res.calendar_days === "object" ? res.calendar_days : {};
      monthSummaryGen.set(fetchedMonth, (monthSummaryGen.get(fetchedMonth) ?? 0) + 1);
      calendarDaysByMonth.value = {
        ...calendarDaysByMonth.value,
        [fetchedMonth]: nextMonthDays,
      };
      dateActivity.value = Array.isArray(res.date_activity) ? res.date_activity : [];
      reminderGen += 1;
      deadlineReminders.value = res.deadline_reminders ?? null;
      checkApproachingDeadlineToast();
    } catch (cause) {
      if (gen !== loadGen) return;
      error.value = cause instanceof ApiError ? cause.message : errorText(cause);
    } finally {
      if (gen === loadGen) loading.value = false;
    }
  }

  /** Ensure an adjacent month's calendar day summaries are cached (generation-guarded against stale responses). */
  async function ensureMonthSummary(monthStr: string, force = false): Promise<void> {
    if (!/^\d{4}-\d{2}$/.test(monthStr)) return;
    if (!force && calendarDaysByMonth.value[monthStr]) return;
    const myGen = (monthSummaryGen.get(monthStr) ?? 0) + 1;
    monthSummaryGen.set(monthStr, myGen);
    try {
      const params = new URLSearchParams({
        scope: scope.value,
        period_key: activePeriodKey.value,
        month: monthStr,
        date: selectedDate.value,
        include_completed: "true",
      });
      const res = await request<HomeTasksListResponse>(`/api/v1/workspace/tasks?${params.toString()}`);
      if (monthSummaryGen.get(monthStr) !== myGen) return;
      const nextMonthDays = res.calendar_days && typeof res.calendar_days === "object" ? res.calendar_days : {};
      calendarDaysByMonth.value = {
        ...calendarDaysByMonth.value,
        [monthStr]: nextMonthDays,
      };
    } catch {
      // Non-fatal: primary month remains visible; adjacent month retries next view.
    }
  }

  async function refreshAfterMutation(): Promise<void> {
    const cachedMonths = Object.keys(calendarDaysByMonth.value).filter((m) => m !== calendarMonth.value);
    pruneOtherMonthCaches(calendarMonth.value);
    await load(true);
    // Keep any previously loaded cross-month week strip in sync after a mutation.
    if (cachedMonths.length) {
      await Promise.all(cachedMonths.map((ym) => ensureMonthSummary(ym, true)));
    }
  }

  function setDeadlineExpanded(expanded: boolean): void {
    if (deadlineExpanded.value === expanded) return;
    deadlineExpanded.value = expanded;
    void load(true);
  }

  /** WS-20: independently paginate overdue or upcoming reminder groups without mutating the other group. */
  async function loadMoreReminders(group: "overdue" | "upcoming"): Promise<void> {
    const current = deadlineReminders.value;
    if (!current) return;
    const bucket = current[group];
    if (!bucket || bucket.items.length >= bucket.total) return;
    const flag = group === "overdue" ? loadingMoreOverdue : loadingMoreUpcoming;
    if (flag.value) return;
    const myGen = ++reminderGen;
    flag.value = true;
    try {
      const params = new URLSearchParams({
        scope: scope.value,
        period_key: activePeriodKey.value,
        month: calendarMonth.value,
        date: selectedDate.value,
        include_completed: "true",
        deadline_limit: String(EXPANDED_DEADLINE_LIMIT),
        deadline_offset: String(bucket.items.length),
      });
      const res = await request<HomeTasksListResponse>(`/api/v1/workspace/tasks?${params.toString()}`);
      if (myGen !== reminderGen || !res.deadline_reminders) return;
      const incoming = res.deadline_reminders[group];
      const latest = deadlineReminders.value;
      if (!incoming || !latest) return;
      const existingIds = new Set(latest[group].items.map((item) => item.id));
      const merged = [
        ...latest[group].items,
        ...incoming.items.filter((item) => !existingIds.has(item.id)),
      ];
      deadlineReminders.value = {
        ...latest,
        as_of: res.deadline_reminders.as_of || latest.as_of,
        [group]: {
          total: incoming.total,
          items: merged,
        },
      };
    } catch (cause) {
      if (myGen === reminderGen) {
        error.value = cause instanceof ApiError ? cause.message : errorText(cause);
      }
    } finally {
      if (myGen === reminderGen) flag.value = false;
    }
  }

  function setScope(nextScope: HomeTaskScope): void {
    if (scope.value === nextScope) return;
    scope.value = nextScope;
    void load();
  }

  function selectDate(dateStr: string): void {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(dateStr)) return;
    selectedDate.value = dateStr;
    calendarMonth.value = dateStr.slice(0, 7);
    void load();
  }

  function setCalendarMonth(monthStr: string): void {
    if (!/^\d{4}-\d{2}$/.test(monthStr)) return;
    if (calendarMonth.value === monthStr) return;
    calendarMonth.value = monthStr;
    void load(true);
  }

  function stepPeriod(delta: number): void {
    const nextDate = shiftAnchorDate(scope.value, selectedDate.value, delta);
    selectedDate.value = nextDate;
    calendarMonth.value = nextDate.slice(0, 7);
    void load();
  }

  function jumpToday(): void {
    syncClock();
    const todayStr = today.value;
    selectedDate.value = todayStr;
    calendarMonth.value = todayStr.slice(0, 7);
    void load();
  }

  function focusScopeDate(nextScope: HomeTaskScope, dateStr: string): void {
    if (/^\d{4}-\d{2}-\d{2}$/.test(dateStr)) {
      selectedDate.value = dateStr;
      calendarMonth.value = dateStr.slice(0, 7);
    }
    scope.value = nextScope;
    void load();
  }

  async function createTask(payload: {
    content_md: string;
    note_md?: string;
    scope?: HomeTaskScope;
    period_key?: string;
    linked_date?: string | null;
    scheduled_time?: string | null;
    deadline_date?: string | null;
    deadline_time?: string | null;
    completed?: boolean;
    completed_date?: string | null;
    source_kind?: "manual" | "tax_calendar";
    source_ref?: string;
  }): Promise<HomeTaskCreateResponse> {
    saving.value = true;
    error.value = "";
    const targetScope = payload.scope ?? scope.value;
    const targetPeriod = payload.period_key ?? periodKeyForDate(targetScope, selectedDate.value);
    const body: Record<string, unknown> = {
      scope: targetScope,
      period_key: targetPeriod,
      content_md: payload.content_md,
    };
    if (payload.note_md !== undefined) body.note_md = payload.note_md;
    if (payload.linked_date !== undefined) body.linked_date = payload.linked_date;
    if (payload.scheduled_time !== undefined && payload.scheduled_time !== null) body.scheduled_time = payload.scheduled_time;
    if (payload.deadline_date !== undefined && payload.deadline_date !== null) body.deadline_date = payload.deadline_date;
    if (payload.deadline_time !== undefined && payload.deadline_time !== null) body.deadline_time = payload.deadline_time;
    if (payload.completed !== undefined) body.completed = payload.completed;
    if (payload.completed_date !== undefined) body.completed_date = payload.completed_date;
    if (payload.source_kind !== undefined) body.source_kind = payload.source_kind;
    if (payload.source_ref !== undefined) body.source_ref = payload.source_ref;

    try {
      const res = await request<HomeTaskCreateResponse>("/api/v1/workspace/tasks", {
        method: "POST",
        body,
      });
      await refreshAfterMutation();
      return res;
    } catch (cause) {
      error.value = cause instanceof ApiError ? cause.message : errorText(cause);
      throw cause;
    } finally {
      saving.value = false;
    }
  }

  async function importMarkdown(
    markdown: string,
    options?: { linked_date?: string | null; scope?: HomeTaskScope; period_key?: string },
  ): Promise<HomeTaskCreateResponse> {
    saving.value = true;
    error.value = "";
    const targetScope = options?.scope ?? scope.value;
    const targetPeriod = options?.period_key ?? periodKeyForDate(targetScope, selectedDate.value);
    const body: Record<string, unknown> = {
      scope: targetScope,
      period_key: targetPeriod,
      markdown,
      completed_date: today.value,
    };
    if (options?.linked_date !== undefined) body.linked_date = options.linked_date;
    try {
      const res = await request<HomeTaskCreateResponse>("/api/v1/workspace/tasks", {
        method: "POST",
        body,
      });
      await refreshAfterMutation();
      return res;
    } catch (cause) {
      error.value = cause instanceof ApiError ? cause.message : errorText(cause);
      throw cause;
    } finally {
      saving.value = false;
    }
  }

  async function updateTask(
    taskId: string,
    patch: {
      content_md?: string;
      note_md?: string;
      completed?: boolean;
      completed_date?: string | null;
      scope?: HomeTaskScope;
      period_key?: string;
      linked_date?: string | null;
      scheduled_time?: string | null;
      deadline_date?: string | null;
      deadline_time?: string | null;
      sort_order?: number;
    },
  ): Promise<HomeTaskItem> {
    saving.value = true;
    error.value = "";
    try {
      const res = await request<HomeTaskMutationResponse>(`/api/v1/workspace/tasks/${encodeURIComponent(taskId)}`, {
        method: "PATCH",
        body: patch,
      });
      await refreshAfterMutation();
      return res.task;
    } catch (cause) {
      error.value = cause instanceof ApiError ? cause.message : errorText(cause);
      throw cause;
    } finally {
      saving.value = false;
    }
  }

  async function toggleTask(task: HomeTaskItem): Promise<HomeTaskItem> {
    syncClock();
    const nextCompleted = !task.completed;
    return updateTask(task.id, {
      completed: nextCompleted,
      completed_date: nextCompleted ? today.value : null,
    });
  }

  async function snoozeTask(task: HomeTaskItem): Promise<{ task: HomeTaskItem; targetDate: string }> {
    syncClock();
    const plan = getSnoozePlan(task, nowDate.value);
    if (!plan.allowed || !plan.targetDate) {
      throw new Error(plan.reason || "无法顺延该日程");
    }
    const nextPeriod = periodKeyForDate(task.scope, plan.targetDate);
    const updated = await updateTask(task.id, {
      scope: task.scope,
      period_key: nextPeriod,
      linked_date: plan.targetDate,
    });
    return { task: updated, targetDate: plan.targetDate };
  }

  async function deleteTask(taskId: string): Promise<{ task: HomeTaskItem; undo_token?: string }> {
    saving.value = true;
    error.value = "";
    try {
      const res = await request<HomeTaskDeleteResponse>(
        `/api/v1/workspace/tasks/${encodeURIComponent(taskId)}?with_undo=1`,
        { method: "DELETE" },
      );
      await refreshAfterMutation();
      return { task: res.task, undo_token: res.undo_token };
    } catch (cause) {
      error.value = cause instanceof ApiError ? cause.message : errorText(cause);
      throw cause;
    } finally {
      saving.value = false;
    }
  }

  async function restoreByToken(undoToken: string | undefined, fallbackTasks: HomeTaskItem[]): Promise<void> {
    if (undoToken) {
      saving.value = true;
      error.value = "";
      try {
        await request<HomeTaskRestoreResponse>("/api/v1/workspace/tasks", {
          method: "POST",
          body: { restore_token: undoToken },
        });
        await refreshAfterMutation();
        return;
      } catch (cause) {
        error.value = cause instanceof ApiError ? cause.message : errorText(cause);
        throw cause;
      } finally {
        saving.value = false;
      }
    }
    for (const task of fallbackTasks) {
      await createTask({
        scope: task.scope,
        period_key: task.period_key,
        content_md: task.content_md,
        note_md: task.note_md,
        linked_date: task.linked_date,
        scheduled_time: task.scheduled_time ?? null,
        deadline_date: task.deadline_date ?? null,
        deadline_time: task.deadline_time ?? null,
        completed: task.completed,
        completed_date: task.completed_date,
        source_kind: task.source_kind,
        source_ref: task.source_ref,
      });
    }
  }

  async function restoreTask(task: HomeTaskItem): Promise<void> {
    await restoreByToken(undefined, [task]);
  }

  async function clearCompleted(): Promise<{ deleted_tasks: HomeTaskItem[]; undo_token?: string }> {
    saving.value = true;
    error.value = "";
    try {
      const res = await request<HomeTaskClearCompletedResponse>(
        "/api/v1/workspace/tasks/clear-completed?with_undo=1",
        {
          method: "POST",
          body: {
            scope: scope.value,
            period_key: activePeriodKey.value,
          },
        },
      );
      await refreshAfterMutation();
      return { deleted_tasks: res.deleted_tasks ?? [], undo_token: res.undo_token };
    } catch (cause) {
      error.value = cause instanceof ApiError ? cause.message : errorText(cause);
      throw cause;
    } finally {
      saving.value = false;
    }
  }

  async function addFromTaxDeadline(dateStr: string, taxItem: string, calendarId?: string): Promise<HomeTaskCreateResponse> {
    const cleanDate = /^\d{4}-\d{2}-\d{2}$/.test(dateStr) ? dateStr : selectedDate.value;
    // Official 12366 tax_item strings occasionally embed CR/LF line breaks; collapse to a
    // clean single line and bound length so backend single-line & source_ref validation never rejects them.
    const normalizedItem = String(taxItem || "").replace(/\s+/g, " ").trim() || "办税申报事项";
    const boundedItem = normalizedItem.length > 440 ? `${normalizedItem.slice(0, 439)}…` : normalizedItem;
    const rawRef = calendarId ? `12366:${calendarId}:${cleanDate}` : `12366:${cleanDate}:${boundedItem.slice(0, 60)}`;
    const refKey = rawRef.replace(/[\u0000-\u001f\u007f]+/g, " ").trim().slice(0, 120);
    const content = `**${boundedItem}** · 征期截止 \`${cleanDate}\``;
    const res = await createTask({
      scope: "day",
      period_key: cleanDate,
      linked_date: cleanDate,
      deadline_date: cleanDate,
      content_md: content,
      source_kind: "tax_calendar",
      source_ref: refKey,
    });
    selectedDate.value = cleanDate;
    calendarMonth.value = cleanDate.slice(0, 7);
    if (scope.value !== "day") scope.value = "day";
    await load(true);
    return res;
  }

  return {
    nowMs,
    nowDate,
    today,
    scope,
    selectedDate,
    calendarMonth,
    hideCompleted,
    tasks,
    visibleTasks,
    counts,
    scopeCounts,
    calendarDays,
    dateActivity,
    deadlineReminders,
    deadlineExpanded,
    deadlineCollapsed,
    loadingMoreOverdue,
    loadingMoreUpcoming,
    totalDeadlineCount,
    activePeriodKey,
    loading,
    saving,
    error,
    syncClock,
    attachClock,
    detachClock,
    load,
    ensureMonthSummary,
    setDeadlineExpanded,
    loadMoreReminders,
    setScope,
    selectDate,
    setCalendarMonth,
    stepPeriod,
    jumpToday,
    focusScopeDate,
    createTask,
    importMarkdown,
    updateTask,
    toggleTask,
    snoozeTask,
    deleteTask,
    restoreByToken,
    restoreTask,
    clearCompleted,
    addFromTaxDeadline,
  };
});
