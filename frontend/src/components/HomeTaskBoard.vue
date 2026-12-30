<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  HOME_TASK_SCOPES,
  type HomeTaskItem,
  type HomeTaskScope,
  compactDateTag,
  computeDeadlineStatus,
  endOfMonthDate,
  formatCompletedTimestamp,
  formatPeriodHeading,
  formatTasksAsMarkdown,
  getSnoozePlan,
  isDateInPeriod,
  isMultiLineMarkdown,
  periodKeyForDate,
  scopeShortLabel,
  shiftAnchorDate,
  shortMonthDay,
  taskScopeDate,
  validateScheduleAndDeadline,
} from "../homeTasksMarkdown";
import { showUndoSnackbar } from "../snackbar";
import { useHomeTasksStore } from "../stores/homeTasks";
import { toast } from "../toast";
import { vTooltip } from "../tooltip";
import HomeMarkdownText from "./HomeMarkdownText.vue";
import WorkspaceIcon from "./WorkspaceIcon.vue";

const store = useHomeTasksStore();

// ---- Progressive Notion schedule & deadline composer state ----
const composerFormRef = ref<HTMLFormElement | null>(null);
const composerInputRef = ref<HTMLInputElement | null>(null);
const draftContent = ref("");
const composerFocused = ref(false);
const scheduleTrayForced = ref(false);
const linkAnchorOnCreate = ref(true);
const draftScheduleDate = ref(store.selectedDate);
const draftScheduleTime = ref("");
const draftDeadlineOpen = ref(false);
const draftDeadlineDate = ref("");
const draftDeadlineTime = ref("");
const crossPeriodNotice = ref<{ text: string; scope: HomeTaskScope; date: string } | null>(null);

// ---- Inline task editor state ----
const editingId = ref<string | null>(null);
const editContent = ref("");
const editNote = ref("");
const editScheduleDate = ref("");
const editScheduleTime = ref("");
const editDeadlineOpen = ref(false);
const editDeadlineDate = ref("");
const editDeadlineTime = ref("");
const editNoteVisible = ref(false);
const editInputRef = ref<HTMLInputElement | null>(null);

const expandedNotes = ref<Record<string, boolean>>({});

const QUICK_TIMES = ["09:00", "14:00", "17:00"] as const;

const heading = computed(() => formatPeriodHeading(store.scope, store.selectedDate, store.nowDate));
const today = computed(() => store.today);
const isCurrentPeriod = computed(() => {
  const todayHeading = formatPeriodHeading(store.scope, today.value, store.nowDate);
  return todayHeading.periodKey === heading.value.periodKey;
});
const completionRatio = computed(() => {
  const total = store.counts.total;
  if (!total) return 0;
  return Math.round((store.counts.completed / total) * 100);
});
const canLinkSelectedDate = computed(
  () => store.scope !== "day" && isDateInPeriod(store.selectedDate, store.scope, store.activePeriodKey),
);

// Effective schedule date used by validation and submission.
const effectiveDraftScheduleDate = computed(() => {
  if (draftScheduleDate.value) return draftScheduleDate.value;
  if (store.scope === "day") return store.selectedDate;
  if (linkAnchorOnCreate.value && canLinkSelectedDate.value) return store.selectedDate;
  return "";
});

const hasDraftTiming = computed(
  () =>
    Boolean(draftScheduleTime.value) ||
    Boolean(draftDeadlineDate.value) ||
    (Boolean(draftScheduleDate.value) && draftScheduleDate.value !== store.selectedDate),
);

const composerTrayVisible = computed(
  () =>
    composerFocused.value ||
    scheduleTrayForced.value ||
    draftDeadlineOpen.value ||
    Boolean(draftContent.value.trim()) ||
    hasDraftTiming.value,
);

const composerValidation = computed(() =>
  validateScheduleAndDeadline(
    effectiveDraftScheduleDate.value || null,
    draftScheduleTime.value || null,
    draftDeadlineDate.value || null,
    draftDeadlineTime.value || null,
  ),
);

const composerTargetPeriod = computed(() => {
  const targetDate = effectiveDraftScheduleDate.value;
  if (store.scope === "day") {
    return targetDate || store.selectedDate;
  }
  return targetDate ? periodKeyForDate(store.scope, targetDate) : store.activePeriodKey;
});

const composerWillPlaceElsewhere = computed(
  () => Boolean(effectiveDraftScheduleDate.value) && composerTargetPeriod.value !== store.activePeriodKey,
);

const composerSubmitLabel = computed(() => {
  if (store.saving) return "保存中…";
  return hasDraftTiming.value ? "定下日程" : "添加";
});

const editValidation = computed(() =>
  validateScheduleAndDeadline(
    editScheduleDate.value || null,
    editScheduleTime.value || null,
    editDeadlineDate.value || null,
    editDeadlineTime.value || null,
  ),
);

// ---- Global cross-scope deadline reminders (always visible before deadline) ----
const overdueTotal = computed(() => store.deadlineReminders?.overdue?.total ?? 0);
const upcomingTotal = computed(() => store.deadlineReminders?.upcoming?.total ?? 0);
const overdueLoaded = computed(() => store.deadlineReminders?.overdue?.items.length ?? 0);
const upcomingLoaded = computed(() => store.deadlineReminders?.upcoming?.items.length ?? 0);
const totalReminders = computed(() => overdueTotal.value + upcomingTotal.value);

const reminderEntries = computed(() => {
  const r = store.deadlineReminders;
  if (!r) return [];
  const list = [...(r.overdue?.items ?? []), ...(r.upcoming?.items ?? [])];
  return list.map((task) => ({
    task,
    status: computeDeadlineStatus(task.deadline_date, task.deadline_time, store.nowDate),
  }));
});

const hasMoreReminders = computed(() => totalReminders.value > reminderEntries.value.length);
const nearestReminderSummary = computed(() => {
  const first = reminderEntries.value[0];
  if (!first?.status) return "";
  const clean = first.task.content_md.replace(/[*`~]/g, "").slice(0, 18);
  return `${first.status.shortTag} · ${clean}`;
});

watch(
  () => [store.scope, store.selectedDate] as const,
  ([nextScope, nextDate]) => {
    editingId.value = null;
    linkAnchorOnCreate.value = true;
    crossPeriodNotice.value = null;
    // Sync resting composer date with navigation unless user explicitly started drafting a different time.
    if (!draftContent.value.trim() && !draftScheduleTime.value && !draftDeadlineDate.value) {
      draftScheduleDate.value = nextScope === "day" ? nextDate : nextDate;
    }
  },
);

onMounted(() => {
  store.attachClock();
});

onBeforeUnmount(() => {
  store.detachClock();
});

function onComposerFocusIn(): void {
  composerFocused.value = true;
}

function onComposerFocusOut(event: FocusEvent): void {
  const nextTarget = event.relatedTarget as Node | null;
  if (nextTarget && composerFormRef.value?.contains(nextTarget)) return;
  composerFocused.value = false;
  if (!draftContent.value.trim() && !hasDraftTiming.value) {
    scheduleTrayForced.value = false;
    draftDeadlineOpen.value = false;
  }
}

function toggleScheduleTray(): void {
  if (composerTrayVisible.value && !draftContent.value.trim() && !hasDraftTiming.value) {
    scheduleTrayForced.value = false;
    draftDeadlineOpen.value = false;
    composerFocused.value = false;
    return;
  }
  scheduleTrayForced.value = true;
  if (!draftScheduleDate.value) {
    draftScheduleDate.value = store.selectedDate;
  }
  void nextTick(() => composerInputRef.value?.focus());
}

function pickScheduleDatePreset(offsetDays: number): void {
  const target = shiftAnchorDate("day", today.value, offsetDays);
  draftScheduleDate.value = target;
  linkAnchorOnCreate.value = true;
  scheduleTrayForced.value = true;
}

function toggleQuickScheduleTime(timeStr: string): void {
  if (draftScheduleTime.value === timeStr) {
    draftScheduleTime.value = "";
    return;
  }
  if (!draftScheduleDate.value) {
    draftScheduleDate.value = store.selectedDate;
  }
  linkAnchorOnCreate.value = true;
  draftScheduleTime.value = timeStr;
  scheduleTrayForced.value = true;
}

function onDraftScheduleTimeInput(): void {
  if (draftScheduleTime.value && !draftScheduleDate.value) {
    draftScheduleDate.value = store.selectedDate;
    linkAnchorOnCreate.value = true;
  }
}

function clearDraftSchedule(): void {
  draftScheduleTime.value = "";
  draftScheduleDate.value = store.scope === "day" ? store.selectedDate : "";
  if (store.scope !== "day") linkAnchorOnCreate.value = false;
}

function openDraftDeadline(): void {
  draftDeadlineOpen.value = true;
  if (!draftDeadlineDate.value) {
    draftDeadlineDate.value = effectiveDraftScheduleDate.value || today.value;
  }
}

function pickDraftDeadlinePreset(kind: "today18" | "tomorrow" | "plus3" | "monthEnd"): void {
  draftDeadlineOpen.value = true;
  const baseDate = effectiveDraftScheduleDate.value || today.value;
  if (kind === "today18") {
    draftDeadlineDate.value = today.value >= baseDate ? today.value : baseDate;
    draftDeadlineTime.value = "18:00";
  } else if (kind === "tomorrow") {
    const tom = shiftAnchorDate("day", today.value, 1);
    draftDeadlineDate.value = tom >= baseDate ? tom : shiftAnchorDate("day", baseDate, 1);
    draftDeadlineTime.value = "";
  } else if (kind === "plus3") {
    draftDeadlineDate.value = shiftAnchorDate("day", baseDate, 3);
    draftDeadlineTime.value = "";
  } else {
    const eom = endOfMonthDate(baseDate);
    draftDeadlineDate.value = eom >= baseDate ? eom : endOfMonthDate(shiftAnchorDate("month", baseDate, 1));
    draftDeadlineTime.value = "";
  }
}

function onDraftDeadlineTimeInput(): void {
  if (draftDeadlineTime.value && !draftDeadlineDate.value) {
    draftDeadlineDate.value = effectiveDraftScheduleDate.value || today.value;
  }
}

function clearDraftDeadline(): void {
  draftDeadlineDate.value = "";
  draftDeadlineTime.value = "";
  draftDeadlineOpen.value = false;
}

async function submitComposer(): Promise<void> {
  const raw = draftContent.value.trim();
  if (!raw || store.saving) return;
  if (!composerValidation.value.valid) {
    toast(composerValidation.value.message, "error");
    return;
  }
  const targetDate = effectiveDraftScheduleDate.value || null;
  const targetPeriod = composerTargetPeriod.value;
  const placedElsewhere = composerWillPlaceElsewhere.value;
  const scheduledTime = draftScheduleTime.value.trim() || null;
  const deadlineDate = draftDeadlineDate.value.trim() || null;
  const deadlineTime = deadlineDate ? (draftDeadlineTime.value.trim() || null) : null;

  try {
    if (isMultiLineMarkdown(raw)) {
      const linkedForBatch =
        store.scope === "day"
          ? store.selectedDate
          : linkAnchorOnCreate.value && canLinkSelectedDate.value
            ? store.selectedDate
            : null;
      const res = await store.importMarkdown(raw, { linked_date: linkedForBatch });
      draftContent.value = "";
      toast(`已导入 ${res.created_count} 条 Markdown 待办`);
    } else {
      await store.createTask({
        scope: store.scope,
        period_key: targetPeriod,
        linked_date: targetDate,
        scheduled_time: scheduledTime,
        deadline_date: deadlineDate,
        deadline_time: deadlineTime,
        content_md: raw,
      });
      draftContent.value = "";
      draftScheduleTime.value = "";
      draftDeadlineDate.value = "";
      draftDeadlineTime.value = "";
      draftDeadlineOpen.value = false;
      draftScheduleDate.value = store.selectedDate;
      scheduleTrayForced.value = false;
      if (placedElsewhere && targetDate) {
        const timePart = scheduledTime ? ` ${scheduledTime}` : "";
        crossPeriodNotice.value = {
          text: `已定下 ${shortMonthDay(targetDate)}${timePart} 日程`,
          scope: store.scope,
          date: targetDate,
        };
      } else {
        crossPeriodNotice.value = null;
        if (scheduledTime || deadlineDate) {
          const parts: string[] = [];
          if (targetDate && scheduledTime) parts.push(`日程 ${shortMonthDay(targetDate)} ${scheduledTime}`);
          if (deadlineDate) parts.push(`截止 ${shortMonthDay(deadlineDate)}${deadlineTime ? ` ${deadlineTime}` : ""}`);
          if (parts.length) toast(`已保存：${parts.join(" · ")}`);
        }
      }
    }
    await nextTick();
    composerInputRef.value?.focus();
  } catch {
    // Error is already surfaced via store.error.
  }
}

async function onComposerPaste(event: ClipboardEvent): Promise<void> {
  const pasted = event.clipboardData?.getData("text/plain") ?? "";
  if (!isMultiLineMarkdown(pasted)) return;
  event.preventDefault();
  if (store.saving) return;
  // Multi-line checklist paste intentionally does not stamp a single schedule/deadline across all items.
  const linked =
    store.scope === "day"
      ? store.selectedDate
      : linkAnchorOnCreate.value && canLinkSelectedDate.value
        ? store.selectedDate
        : null;
  try {
    const res = await store.importMarkdown(pasted, { linked_date: linked });
    draftContent.value = "";
    toast(`已粘贴导入 ${res.created_count} 条 Markdown 待办`);
  } catch {
    // Error is already surfaced via store.error.
  }
}

async function onToggleTask(task: HomeTaskItem): Promise<void> {
  if (store.saving) return;
  try {
    await store.toggleTask(task);
  } catch {
    // Error is already surfaced via store.error.
  }
}

async function onSnoozeTask(task: HomeTaskItem): Promise<void> {
  if (store.saving) return;
  const plan = getSnoozePlan(task, store.nowDate);
  if (!plan.allowed) {
    toast(plan.reason, "error");
    return;
  }
  try {
    const { targetDate } = await store.snoozeTask(task);
    const timePart = task.scheduled_time ? ` ${task.scheduled_time}` : "";
    toast(`已将日程顺延至 ${shortMonthDay(targetDate)}${timePart}`);
  } catch {
    // Error surfaced via store.error.
  }
}

async function startEdit(task: HomeTaskItem, focusNote = false): Promise<void> {
  editingId.value = task.id;
  editContent.value = task.content_md;
  editNote.value = task.note_md || "";
  editScheduleDate.value = task.linked_date ?? (task.scope === "day" ? task.period_key : "");
  editScheduleTime.value = task.scheduled_time ?? "";
  editDeadlineDate.value = task.deadline_date ?? "";
  editDeadlineTime.value = task.deadline_time ?? "";
  editDeadlineOpen.value = Boolean(task.deadline_date);
  editNoteVisible.value = focusNote || Boolean(task.note_md?.trim());
  await nextTick();
  if (!focusNote) {
    editInputRef.value?.focus();
    editInputRef.value?.select();
  }
}

function cancelEdit(): void {
  editingId.value = null;
}

function onEditScheduleTimeInput(): void {
  if (editScheduleTime.value && !editScheduleDate.value) {
    editScheduleDate.value = store.selectedDate;
  }
}

function onEditDeadlineTimeInput(): void {
  if (editDeadlineTime.value && !editDeadlineDate.value) {
    editDeadlineDate.value = editScheduleDate.value || today.value;
  }
}

function clearEditDeadline(): void {
  editDeadlineDate.value = "";
  editDeadlineTime.value = "";
  editDeadlineOpen.value = false;
}

async function saveEdit(task: HomeTaskItem): Promise<void> {
  const trimmed = editContent.value.trim();
  if (!trimmed) {
    toast("待办内容不能为空", "error");
    return;
  }
  if (!editValidation.value.valid) {
    toast(editValidation.value.message, "error");
    return;
  }
  const nextDate = editScheduleDate.value.trim();
  const nextSchedTime = editScheduleTime.value.trim();
  const nextDeadlineDate = editDeadlineDate.value.trim();
  const nextDeadlineTime = nextDeadlineDate ? editDeadlineTime.value.trim() : "";

  const patch: Parameters<typeof store.updateTask>[1] = {
    content_md: trimmed,
    note_md: editNote.value.trim(),
    scheduled_time: nextSchedTime || null,
    deadline_date: nextDeadlineDate || null,
    deadline_time: nextDeadlineTime || null,
  };
  if (task.scope === "day") {
    const resolvedDay = nextDate || task.period_key;
    if (resolvedDay !== task.period_key) {
      patch.period_key = resolvedDay;
      patch.linked_date = resolvedDay;
    }
  } else {
    patch.linked_date = nextDate || null;
    if (nextDate && !isDateInPeriod(nextDate, task.scope, task.period_key)) {
      patch.period_key = periodKeyForDate(task.scope, nextDate);
    }
  }
  try {
    await store.updateTask(task.id, patch);
    editingId.value = null;
  } catch {
    // Error surfaced via store.error.
  }
}

function toggleNoteExpand(taskId: string): void {
  expandedNotes.value = {
    ...expandedNotes.value,
    [taskId]: !expandedNotes.value[taskId],
  };
}

async function removeTask(task: HomeTaskItem): Promise<void> {
  if (store.saving) return;
  try {
    const { task: deleted, undo_token } = await store.deleteTask(task.id);
    if (editingId.value === task.id) editingId.value = null;
    showUndoSnackbar("已删除 1 条待办", async () => {
      await store.restoreByToken(undo_token, [deleted]);
    });
  } catch {
    // Error surfaced via store.error.
  }
}

async function clearCompletedTasks(): Promise<void> {
  if (store.saving || !store.counts.completed) return;
  try {
    const { deleted_tasks, undo_token } = await store.clearCompleted();
    if (!deleted_tasks.length) return;
    showUndoSnackbar(`已清理 ${deleted_tasks.length} 条已完成待办`, async () => {
      await store.restoreByToken(undo_token, deleted_tasks);
    });
  } catch {
    // Error surfaced via store.error.
  }
}

async function copyMarkdown(): Promise<void> {
  if (!store.tasks.length) {
    toast("当前周期暂无可复制的待办");
    return;
  }
  const md = formatTasksAsMarkdown(`${heading.value.title}（${heading.value.subtitle}）`, store.tasks);
  if (!navigator.clipboard?.writeText) {
    toast("当前浏览器环境不支持自动复制，请手动选择文本。", "error");
    return;
  }
  try {
    await navigator.clipboard.writeText(md);
    toast("已复制当前周期 Markdown 清单");
  } catch {
    toast("复制失败，请检查剪贴板权限。", "error");
  }
}

function focusDate(dateStr: string | null | undefined): void {
  if (!dateStr) return;
  store.selectDate(dateStr);
}

function focusReminderTask(task: HomeTaskItem): void {
  store.focusScopeDate(task.scope, taskScopeDate(task, store.selectedDate));
}

function selectScope(scope: HomeTaskScope): void {
  store.setScope(scope);
}

function taskCompletedDisplay(task: HomeTaskItem) {
  return formatCompletedTimestamp(task.completed_at, task.completed_date, store.nowDate);
}

function taskDeadlineStatus(task: HomeTaskItem) {
  return computeDeadlineStatus(task.deadline_date, task.deadline_time, store.nowDate);
}

function taskSnoozePlan(task: HomeTaskItem) {
  return getSnoozePlan(task, store.nowDate);
}

function taskDeadlineChipText(task: HomeTaskItem): string {
  const status = taskDeadlineStatus(task);
  if (!status) return "";
  if (task.completed) {
    return `截止 ${status.deadlineLabel}`;
  }
  if (status.state === "overdue") return status.countdown;
  if (status.state === "due-now") return `今日 ${status.countdown}`;
  if (status.state === "today") {
    return task.deadline_time ? `今日 ${status.countdown} 截止` : "今日截止";
  }
  if (status.state === "soon") {
    return task.deadline_time ? `${status.deadlineLabel} 截止` : `${status.countdown}`;
  }
  return `${status.deadlineLabel} 截止`;
}

function taskDeadlineTooltip(task: HomeTaskItem): string {
  const status = taskDeadlineStatus(task);
  if (!status || !task.deadline_date) return "";
  const exact = task.deadline_time ? `${task.deadline_date} ${task.deadline_time}` : `${task.deadline_date}（全天）`;
  if (task.completed) return `原定截止：${exact}`;
  return `截止：${exact} · ${status.countdown}（点击在日历查看）`;
}
</script>

<template>
  <section class="home-tasks" aria-label="周期任务清单">
    <header class="home-tasks__head">
      <div class="home-tasks__title-group">
        <h1>{{ heading.title }}</h1>
        <p class="home-tasks__sub">{{ heading.subtitle }}</p>
      </div>

      <div class="home-scope-tabs" role="tablist" aria-label="任务时间维度">
        <button
          v-for="item in HOME_TASK_SCOPES"
          :key="item.id"
          type="button"
          role="tab"
          class="home-scope-tab"
          :class="{ 'is-active': store.scope === item.id }"
          :aria-selected="store.scope === item.id"
          @click="selectScope(item.id)"
        >
          <span>{{ item.shortLabel }}</span>
          <span
            v-if="store.scopeCounts[item.id]?.pending"
            class="home-scope-tab__count"
            :aria-label="`${item.label}未完成 ${store.scopeCounts[item.id].pending} 项`"
          >{{ store.scopeCounts[item.id].pending }}</span>
        </button>
      </div>
    </header>

    <div class="home-tasks__bar">
      <div class="home-tasks__nav" role="group" aria-label="切换周期">
        <button
          type="button"
          class="home-quiet-btn"
          aria-label="上一周期"
          v-tooltip="'上一周期'"
          :disabled="store.loading"
          @click="store.stepPeriod(-1)"
        >‹</button>
        <button
          type="button"
          class="home-quiet-btn home-quiet-btn--text"
          :disabled="store.loading || (isCurrentPeriod && store.selectedDate === today)"
          @click="store.jumpToday()"
        >今天</button>
        <button
          type="button"
          class="home-quiet-btn"
          aria-label="下一周期"
          v-tooltip="'下一周期'"
          :disabled="store.loading"
          @click="store.stepPeriod(1)"
        >›</button>
        <span class="home-tasks__progress-text">
          <template v-if="store.counts.total">
            已完成 <strong>{{ store.counts.completed }}</strong> / {{ store.counts.total }}
          </template>
          <template v-else-if="store.loading">正在读取…</template>
          <template v-else-if="!store.error">本周期暂无待办</template>
        </span>
      </div>

      <div class="home-tasks__tools">
        <button
          v-if="store.counts.completed > 0"
          type="button"
          class="home-text-action"
          :aria-pressed="store.hideCompleted"
          @click="store.hideCompleted = !store.hideCompleted"
        >{{ store.hideCompleted ? `显示已完成（${store.counts.completed}）` : "隐藏已完成" }}</button>
        <button
          v-if="store.tasks.length > 0"
          type="button"
          class="home-text-action"
          @click="copyMarkdown"
        >复制 Markdown</button>
        <button
          v-if="store.counts.completed > 0"
          type="button"
          class="home-text-action home-text-action--muted"
          :disabled="store.saving"
          @click="clearCompletedTasks"
        >清理已完成</button>
      </div>
    </div>

    <div class="home-tasks__meter" aria-hidden="true">
      <div class="home-tasks__meter-fill" :style="{ width: `${completionRatio}%` }" />
    </div>

    <!-- Global cross-scope deadline reminder section (persists before deadline across all scopes) -->
    <section
      v-if="totalReminders > 0"
      class="home-deadlines"
      :class="{ 'is-collapsed': store.deadlineCollapsed }"
      aria-label="截止提醒"
    >
      <header class="home-deadlines__head">
        <div class="home-deadlines__title">
          <h2>截止提醒</h2>
          <span class="home-deadlines__summary">
            <span v-if="overdueTotal > 0" class="home-deadlines__overdue">{{ overdueTotal }} 项逾期</span>
            <span v-if="overdueTotal > 0 && upcomingTotal > 0" aria-hidden="true">·</span>
            <span v-if="upcomingTotal > 0">{{ upcomingTotal }} 项截止前提醒</span>
          </span>
          <span v-if="store.deadlineCollapsed && nearestReminderSummary" class="home-deadlines__peek muted">
            最近：{{ nearestReminderSummary }}
          </span>
        </div>

        <div class="home-deadlines__actions">
          <button
            v-if="!store.deadlineCollapsed && !store.deadlineExpanded && hasMoreReminders"
            type="button"
            class="home-text-action"
            @click="store.setDeadlineExpanded(true)"
          >展开更多（共 {{ totalReminders }} 项）</button>
          <button
            v-else-if="!store.deadlineCollapsed && store.deadlineExpanded && totalReminders > 3"
            type="button"
            class="home-text-action home-text-action--muted"
            @click="store.setDeadlineExpanded(false)"
          ><span v-if="hasMoreReminders">已显示 {{ reminderEntries.length }} / {{ totalReminders }} · </span>收起部分</button>
          <button
            type="button"
            class="home-text-action home-text-action--muted"
            :aria-expanded="!store.deadlineCollapsed"
            @click="store.deadlineCollapsed = !store.deadlineCollapsed"
          >{{ store.deadlineCollapsed ? "展开" : "收起" }}</button>
        </div>
      </header>

      <ul v-if="!store.deadlineCollapsed" class="home-deadlines__list">
        <li
          v-for="{ task, status } in reminderEntries"
          :key="`dl-${task.id}`"
          class="home-deadlines__row"
          :class="status ? `is-${status.state}` : ''"
        >
          <button
            type="button"
            role="checkbox"
            class="home-task-check home-task-check--sm"
            :aria-checked="false"
            :aria-label="`直接划去完成：${task.content_md}`"
            :disabled="store.saving"
            @click="onToggleTask(task)"
          >
            <svg viewBox="0 0 16 16" aria-hidden="true">
              <path d="M3.5 8.3 6.6 11.4 12.6 4.8" />
            </svg>
          </button>

          <span class="home-deadlines__tag" :class="status ? `is-${status.state}` : ''">
            {{ status?.shortTag ?? "" }}
          </span>

          <button
            type="button"
            class="home-deadlines__text"
            v-tooltip="`定位到「${scopeShortLabel(task.scope)}」清单查看`"
            @click="focusReminderTask(task)"
          >
            <HomeMarkdownText :text="task.content_md" />
          </button>

          <span class="home-deadlines__countdown" :class="status ? `is-${status.state}` : ''">
            {{ status?.countdown ?? "" }}
          </span>
        </li>
      </ul>
      <div
        v-if="!store.deadlineCollapsed && store.deadlineExpanded && (overdueLoaded < overdueTotal || upcomingLoaded < upcomingTotal)"
        class="home-deadlines__more"
      >
        <button
          v-if="overdueLoaded < overdueTotal"
          type="button"
          class="home-text-action"
          :disabled="store.loadingMoreOverdue"
          :aria-busy="store.loadingMoreOverdue"
          @click="store.loadMoreReminders('overdue')"
        >{{ store.loadingMoreOverdue ? "加载逾期中…" : `加载更多逾期（剩余 ${overdueTotal - overdueLoaded} 项）` }}</button>
        <button
          v-if="upcomingLoaded < upcomingTotal"
          type="button"
          class="home-text-action"
          :disabled="store.loadingMoreUpcoming"
          :aria-busy="store.loadingMoreUpcoming"
          @click="store.loadMoreReminders('upcoming')"
        >{{ store.loadingMoreUpcoming ? "加载提醒中…" : `加载更多截止提醒（剩余 ${upcomingTotal - upcomingLoaded} 项）` }}</button>
      </div>
    </section>

    <p v-if="store.error" class="banner banner--error home-tasks__alert" role="alert">{{ store.error }}</p>

    <div v-if="store.loading && !store.tasks.length" class="home-tasks__empty muted" aria-busy="true">
      正在读取本周期任务清单…
    </div>

    <ul v-else-if="store.visibleTasks.length" class="home-task-list" aria-label="Markdown 待办列表">
      <li
        v-for="task in store.visibleTasks"
        :key="task.id"
        class="home-task-row"
        :class="{ 'is-done': task.completed, 'is-editing': editingId === task.id }"
      >
        <button
          type="button"
          role="checkbox"
          class="home-task-check"
          :class="{ 'is-checked': task.completed }"
          :aria-checked="task.completed"
          :aria-label="task.completed ? `取消完成：${task.content_md}` : `标记完成：${task.content_md}`"
          :disabled="store.saving"
          @click="onToggleTask(task)"
        >
          <svg viewBox="0 0 16 16" aria-hidden="true">
            <path d="M3.5 8.3 6.6 11.4 12.6 4.8" />
          </svg>
        </button>

        <div v-if="editingId === task.id" class="home-task-edit">
          <input
            ref="editInputRef"
            v-model="editContent"
            type="text"
            class="home-task-edit__input"
            aria-label="编辑待办 Markdown 内容"
            maxlength="500"
            @keydown.enter.prevent="saveEdit(task)"
            @keydown.esc.prevent="cancelEdit"
          />
          <textarea
            v-if="editNoteVisible"
            v-model="editNote"
            rows="2"
            class="home-task-edit__note"
            aria-label="编辑待办备注"
            placeholder="补充备注（支持行内 Markdown）…"
            maxlength="2000"
            @keydown.esc.prevent="cancelEdit"
          />
          <div class="home-time-fields">
            <div class="home-time-row">
              <span class="home-time-row__label">日程</span>
              <input
                v-model="editScheduleDate"
                type="date"
                class="home-time-input"
                aria-label="编辑日程日期"
              />
              <input
                v-model="editScheduleTime"
                type="time"
                class="home-time-input home-time-input--clock"
                aria-label="编辑日程时刻"
                @input="onEditScheduleTimeInput"
              />
              <button
                v-if="editScheduleTime || (task.scope !== 'day' && editScheduleDate)"
                type="button"
                class="home-text-action home-text-action--muted"
                @click="editScheduleTime = ''; if (task.scope !== 'day') editScheduleDate = ''"
              >清除</button>
              <button
                v-if="!editDeadlineOpen"
                type="button"
                class="home-text-action"
                @click="editDeadlineOpen = true; if (!editDeadlineDate) editDeadlineDate = editScheduleDate || today"
              >+ 设置截止</button>
            </div>

            <div v-if="editDeadlineOpen" class="home-time-row">
              <span class="home-time-row__label">截止</span>
              <input
                v-model="editDeadlineDate"
                type="date"
                class="home-time-input"
                aria-label="编辑截止日期"
              />
              <input
                v-model="editDeadlineTime"
                type="time"
                class="home-time-input home-time-input--clock"
                aria-label="编辑截止时刻"
                @input="onEditDeadlineTimeInput"
              />
              <button
                type="button"
                class="home-text-action home-text-action--muted"
                @click="clearEditDeadline"
              >清除</button>
            </div>
            <p v-if="!editValidation.valid" class="home-time-error" role="alert">{{ editValidation.message }}</p>
          </div>

          <div class="home-task-edit__foot">
            <button
              v-if="!editNoteVisible"
              type="button"
              class="home-text-action"
              @click="editNoteVisible = true"
            >+ 补充备注</button>
            <div class="home-task-edit__btns">
              <button type="button" class="home-text-action" @click="cancelEdit">取消</button>
              <button
                type="button"
                class="primary home-task-edit__save"
                :disabled="store.saving || !editValidation.valid"
                @click="saveEdit(task)"
              >保存</button>
            </div>
          </div>
        </div>

        <div v-else class="home-task-body">
          <div class="home-task-line">
            <span
              v-if="task.scheduled_time"
              class="home-task-time"
              :title="`日程时刻 ${task.linked_date ?? ''} ${task.scheduled_time}`"
            >{{ task.scheduled_time }}</span>

            <button
              type="button"
              class="home-task-text"
              :title="'点击编辑待办、日程或截止时间'"
              @click="startEdit(task)"
            >
              <HomeMarkdownText :text="task.content_md" />
            </button>

            <span class="home-task-meta">
              <span v-if="task.source_kind === 'tax_calendar'" class="home-task-meta__origin">办税日历</span>
              <button
                v-if="task.scope !== 'day' && task.linked_date"
                type="button"
                class="home-task-meta__link"
                v-tooltip="`日程日期 ${task.linked_date}（点击在日历定位）`"
                @click="focusDate(task.linked_date)"
              >{{ compactDateTag(task.linked_date) }}</button>
              <button
                v-if="task.deadline_date"
                type="button"
                class="home-task-meta__deadline"
                :class="[
                  task.completed ? 'is-muted' : `is-${taskDeadlineStatus(task)?.state ?? 'upcoming'}`,
                ]"
                v-tooltip="taskDeadlineTooltip(task)"
                @click="focusDate(task.deadline_date)"
              >{{ taskDeadlineChipText(task) }}</button>
              <button
                v-if="task.completed"
                type="button"
                class="home-task-meta__done"
                v-tooltip="taskCompletedDisplay(task).tooltip"
                @click="focusDate(task.completed_date)"
              >{{ taskCompletedDisplay(task).shortLabel }}</button>
            </span>

            <span class="home-task-actions">
              <button
                v-if="taskSnoozePlan(task).visible"
                type="button"
                class="home-task-act"
                :disabled="store.saving || !taskSnoozePlan(task).allowed"
                v-tooltip="taskSnoozePlan(task).reason"
                @click="onSnoozeTask(task)"
              >{{ taskSnoozePlan(task).label }}</button>
              <button
                type="button"
                class="home-task-act"
                v-tooltip="task.note_md ? '查看或编辑备注' : '添加备注'"
                :aria-label="task.note_md ? '编辑备注' : '添加备注'"
                @click="task.note_md && !expandedNotes[task.id] ? toggleNoteExpand(task.id) : startEdit(task, true)"
              >备注</button>
              <button
                type="button"
                class="home-task-act home-task-act--danger"
                v-tooltip="'删除待办'"
                :aria-label="`删除待办：${task.content_md}`"
                :disabled="store.saving"
                @click="removeTask(task)"
              ><WorkspaceIcon name="x" /></button>
            </span>
          </div>

          <div v-if="task.note_md && expandedNotes[task.id] !== false" class="home-task-note">
            <HomeMarkdownText :text="task.note_md" />
          </div>
        </div>
      </li>
    </ul>

    <p v-else-if="store.counts.total > 0 && store.hideCompleted" class="home-tasks__empty muted">
      当前周期 {{ store.counts.completed }} 项待办已全部完成。
    </p>
    <p v-else-if="!store.error" class="home-tasks__empty muted">
      输入待办并确认时间即可定下日程，支持 <code>**加粗**</code>、<code>`代码`</code> 或粘贴多行 <code>- [ ]</code> 清单。
    </p>

    <form
      ref="composerFormRef"
      class="home-task-composer"
      :class="{ 'is-expanded': composerTrayVisible }"
      @focusin="onComposerFocusIn"
      @focusout="onComposerFocusOut"
      @submit.prevent="submitComposer"
    >
      <div class="home-task-composer__row">
        <span class="home-task-composer__box" aria-hidden="true" />
        <input
          ref="composerInputRef"
          v-model="draftContent"
          type="text"
          class="home-task-composer__input"
          placeholder="添加待办或日程…"
          aria-label="新建 Markdown 待办"
          maxlength="500"
          :disabled="store.saving"
          @paste="onComposerPaste"
        />
        <button
          type="button"
          class="home-composer-clock"
          :class="{ 'is-active': composerTrayVisible || hasDraftTiming }"
          :aria-expanded="composerTrayVisible"
          aria-label="设置日程时间与截止日期"
          v-tooltip="'确认日程时间与截止期限'"
          @click="toggleScheduleTray"
        >
          <svg viewBox="0 0 16 16" aria-hidden="true">
            <circle cx="8" cy="8" r="6" />
            <path d="M8 4.6V8l2.4 1.5" />
          </svg>
          <span>{{ hasDraftTiming ? "已定时" : "定时间" }}</span>
        </button>
        <button
          v-if="draftContent.trim()"
          type="submit"
          class="primary home-task-composer__submit"
          :disabled="store.saving || !composerValidation.valid"
        >{{ composerSubmitLabel }}</button>
      </div>

      <div v-if="composerTrayVisible" class="home-task-composer__tray">
        <div class="home-time-row">
          <span class="home-time-row__label">日程</span>
          <input
            v-model="draftScheduleDate"
            type="date"
            class="home-time-input"
            aria-label="确认日程日期"
            @change="linkAnchorOnCreate = Boolean(draftScheduleDate)"
          />
          <input
            v-model="draftScheduleTime"
            type="time"
            class="home-time-input home-time-input--clock"
            aria-label="确认日程时刻"
            @input="onDraftScheduleTimeInput"
          />
          <span class="home-time-presets" role="group" aria-label="快捷日程时间">
            <button
              type="button"
              class="home-time-preset"
              :class="{ 'is-active': draftScheduleDate === today }"
              @click="pickScheduleDatePreset(0)"
            >今天</button>
            <button
              type="button"
              class="home-time-preset"
              :class="{ 'is-active': draftScheduleDate === shiftAnchorDate('day', today, 1) }"
              @click="pickScheduleDatePreset(1)"
            >明天</button>
            <button
              v-for="t in QUICK_TIMES"
              :key="t"
              type="button"
              class="home-time-preset"
              :class="{ 'is-active': draftScheduleTime === t }"
              @click="toggleQuickScheduleTime(t)"
            >{{ t }}</button>
          </span>
          <button
            v-if="draftScheduleTime || (draftScheduleDate && draftScheduleDate !== store.selectedDate)"
            type="button"
            class="home-text-action home-text-action--muted"
            @click="clearDraftSchedule"
          >重置</button>
          <button
            v-if="!draftDeadlineOpen"
            type="button"
            class="home-text-action home-time-row__push"
            @click="openDraftDeadline"
          >+ 设置截止</button>
        </div>

        <div v-if="draftDeadlineOpen" class="home-time-row">
          <span class="home-time-row__label">截止</span>
          <input
            v-model="draftDeadlineDate"
            type="date"
            class="home-time-input"
            aria-label="设置截止日期"
          />
          <input
            v-model="draftDeadlineTime"
            type="time"
            class="home-time-input home-time-input--clock"
            aria-label="设置截止时刻"
            @input="onDraftDeadlineTimeInput"
          />
          <span class="home-time-presets" role="group" aria-label="快捷截止预设">
            <button type="button" class="home-time-preset" @click="pickDraftDeadlinePreset('today18')">今日 18:00</button>
            <button type="button" class="home-time-preset" @click="pickDraftDeadlinePreset('tomorrow')">明天</button>
            <button type="button" class="home-time-preset" @click="pickDraftDeadlinePreset('plus3')">3 天后</button>
            <button type="button" class="home-time-preset" @click="pickDraftDeadlinePreset('monthEnd')">本月末</button>
          </span>
          <button
            type="button"
            class="home-text-action home-text-action--muted home-time-row__push"
            @click="clearDraftDeadline"
          >清除</button>
        </div>

        <p v-if="!composerValidation.valid" class="home-time-error" role="alert">{{ composerValidation.message }}</p>

        <div class="home-task-composer__hint">
          <span v-if="composerWillPlaceElsewhere" class="home-task-composer__target">
            将定下 <strong>{{ shortMonthDay(effectiveDraftScheduleDate) }}<template v-if="draftScheduleTime"> {{ draftScheduleTime }}</template></strong> 日程
          </span>
          <label v-else-if="canLinkSelectedDate && !draftScheduleDate" class="home-task-composer__anchor">
            <input v-model="linkAnchorOnCreate" type="checkbox" />
            <span>同步关联到日历 {{ shortMonthDay(store.selectedDate) }}</span>
          </label>
          <span v-else class="muted">
            <template v-if="draftDeadlineDate">截止前将持续在顶部提醒，勾选后以划去时刻记录完成</template>
            <template v-else>可不填时刻直接按 Enter 添加，或粘贴多行 - [ ] 批量导入</template>
          </span>
        </div>
      </div>

      <div v-if="crossPeriodNotice" class="home-composer-placed" role="status">
        <span>{{ crossPeriodNotice.text }}</span>
        <button
          type="button"
          class="home-text-action"
          @click="store.focusScopeDate(crossPeriodNotice.scope, crossPeriodNotice.date); crossPeriodNotice = null"
        >立即查看 →</button>
      </div>
    </form>
  </section>
</template>
