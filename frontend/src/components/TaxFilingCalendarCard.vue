<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, useId, watch } from "vue";
import { ApiError } from "../api/client";
import { errorText } from "../format";
import {
  type HomeTaskCalendarDaySummary,
  type HomeTaskItem,
  type HomeTaskScope,
  formatCompletedTimestamp,
  formatLocalDate,
  isoWeekRangeForDate,
  parseLocalDate,
  scopeShortLabel,
  shiftAnchorDate,
  shortMonthDay,
  taskScopeDate,
} from "../homeTasksMarkdown";
import {
  TAX_KB_REGIONS,
  normalizeTaxKbProvinceCode,
  regionLabel,
  type TaxKbCalendarItem,
  useTaxKbStore,
} from "../stores/taxKb";
import { sanitizeHttpsUrl } from "../taxKbMarkdown";
import { toast } from "../toast";
import HomeMarkdownText from "./HomeMarkdownText.vue";
import WorkspaceIcon from "./WorkspaceIcon.vue";

// Reusable 12366 login-free monthly tax filing calendar (TAX-01).
// Mounted both on the redesigned Home Start workbench (home-linked interactive mode)
// and inside the Tax Knowledge Base "月度办税日历" tab (full mode).
const props = withDefaults(
  defineProps<{
    defaultRegionCode?: string;
    compact?: boolean;
    showShortcuts?: boolean;
    localOnly?: boolean;
    companyName?: string | null;
    interactiveDays?: boolean;
    selectedDate?: string;
    todayDate?: string;
    nowDate?: Date;
    taskDays?: Record<string, HomeTaskCalendarDaySummary>;
    dateActivity?: HomeTaskItem[];
    embedded?: boolean;
    embeddedExpanded?: boolean;
  }>(),
  {
    defaultRegionCode: "",
    compact: false,
    showShortcuts: false,
    localOnly: false,
    companyName: null,
    interactiveDays: false,
    selectedDate: "",
    todayDate: "",
    nowDate: undefined,
    taskDays: () => ({}),
    dateActivity: () => [],
    embedded: false,
    embeddedExpanded: false,
  },
);

const emit = defineEmits<{
  openTaxKb: [];
  openCompanyTax: [];
  openSettings: [];
  enableOnline: [];
  selectDate: [date: string];
  monthChange: [month: string];
  needMonthSummary: [month: string];
  "update:embeddedExpanded": [expanded: boolean];
  addDeadlineTask: [payload: { date: string; item: TaxKbCalendarItem }];
  toggleActivityTask: [task: HomeTaskItem];
  focusTaskScope: [payload: { scope: HomeTaskScope; date: string }];
}>();

const store = useTaxKbStore();

function formatYearMonth(date: Date): string {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  return `${year}-${month}`;
}

function shiftYearMonth(ym: string, delta: number): string {
  const match = /^(\d{4})-(\d{2})$/.exec(ym);
  if (!match) return formatYearMonth(new Date());
  const date = new Date(Number(match[1]), Number(match[2]) - 1 + delta, 1);
  return formatYearMonth(date);
}

const fallbackNow = new Date();
const effectiveNow = computed(() => props.nowDate ?? fallbackNow);
const todayKey = computed(() =>
  props.todayDate && /^\d{4}-\d{2}-\d{2}$/.test(props.todayDate)
    ? props.todayDate
    : formatLocalDate(effectiveNow.value),
);
const currentMonth = computed(() => todayKey.value.slice(0, 7));
const selectedMonth = ref(
  props.selectedDate && /^\d{4}-\d{2}-\d{2}$/.test(props.selectedDate)
    ? props.selectedDate.slice(0, 7)
    : todayKey.value.slice(0, 7),
);
const selectedRegion = ref(
  normalizeTaxKbProvinceCode(props.defaultRegionCode || store.status?.settings?.default_region_code || "000000"),
);
const regionTouched = ref(false);
const toggleBusy = ref(false);
const localError = ref("");
const detailsId = useId();
const weekdays = ["一", "二", "三", "四", "五", "六", "日"];
const openDate = ref("");
const pinned = ref(false);
const agendaDeadlinesExpanded = ref(false);
const AGENDA_DEADLINE_LIMIT = 4;
const floatingStyle = ref<Record<string, string>>({});
let anchor: HTMLButtonElement | null = null;
let hoverTimer: ReturnType<typeof setTimeout> | undefined;
let closeTimer: ReturnType<typeof setTimeout> | undefined;

const activeCalendar = computed(() => {
  const data = store.calendarData;
  if (!data) return null;
  if (data.month !== selectedMonth.value || normalizeTaxKbProvinceCode(data.region_code) !== selectedRegion.value) {
    return null;
  }
  return data;
});

// 12366 also reports "offline" for failed requests. Only the user's mode
// disables refresh. A source outage should never invite a settings change.
const isOffline = computed(() => props.localOnly || store.status?.mode === "offline_only");

const monthLabel = computed(() => {
  const [y, m] = selectedMonth.value.split("-");
  return `${y} 年 ${Number(m)} 月`;
});

const items = computed(() => (isOffline.value ? [] : activeCalendar.value?.items ?? []));

// Cache fetched month items by "region:YYYY-MM" so cross-month embedded week strips
// (e.g. Dec 28 - Jan 3) preserve official deadlines from both adjacent months cleanly.
const cachedMonthItems = ref<Record<string, TaxKbCalendarItem[]>>({});
watch(
  () => store.calendarData,
  (data) => {
    if (!data || data.status === "offline") return;
    const key = `${normalizeTaxKbProvinceCode(data.region_code)}:${data.month}`;
    cachedMonthItems.value = {
      ...cachedMonthItems.value,
      [key]: data.items ?? [],
    };
  },
  { immediate: true },
);

const isEmbeddedCompact = computed(() => props.embedded && !props.embeddedExpanded);
const anchorDateKey = computed(() =>
  props.selectedDate && /^\d{4}-\d{2}-\d{2}$/.test(props.selectedDate) ? props.selectedDate : todayKey.value,
);
const embeddedWeekDays = computed(() => {
  const range = isoWeekRangeForDate(anchorDateKey.value);
  const start = parseLocalDate(range.start) ?? new Date();
  const reg = selectedRegion.value;
  return Array.from({ length: 7 }, (_, idx) => {
    const dt = new Date(start.getFullYear(), start.getMonth(), start.getDate() + idx);
    const key = formatLocalDate(dt);
    const ym = key.slice(0, 7);
    const monthEntries = isOffline.value ? [] : (cachedMonthItems.value[`${reg}:${ym}`] ?? (ym === selectedMonth.value ? items.value : []));
    const dayItems = monthEntries.filter((item) => item.end_date === key);
    const monthLoaded = isOffline.value ? false : Boolean(cachedMonthItems.value[`${reg}:${ym}`] || (ym === selectedMonth.value && activeCalendar.value));
    return {
      day: dt.getDate(),
      month: dt.getMonth() + 1,
      ym,
      key,
      weekday: weekdays[idx]!,
      items: dayItems,
      monthLoaded,
    };
  });
});
const embeddedWeekRangeLabel = computed(() => {
  const list = embeddedWeekDays.value;
  if (!list.length) return monthLabel.value;
  const first = list[0]!;
  const last = list[list.length - 1]!;
  if (first.ym === last.ym) {
    return `${first.ym.slice(0, 4)} 年 ${first.month} 月 ${first.day} 日 – ${last.day} 日`;
  }
  return `${shortMonthDay(first.key)} – ${shortMonthDay(last.key)}`;
});
const embeddedCrossMonthUnloaded = computed(() => {
  if (isOffline.value || !isEmbeddedCompact.value) return false;
  return embeddedWeekDays.value.some((day) => day.ym !== selectedMonth.value && !day.monthLoaded);
});

watch(
  embeddedWeekDays,
  (days) => {
    if (!props.embedded) return;
    const months = new Set(days.map((day) => day.ym));
    for (const ym of months) {
      if (ym !== selectedMonth.value) emit("needMonthSummary", ym);
    }
  },
  { immediate: true },
);

function stepEmbeddedWeek(delta: number): void {
  const next = shiftAnchorDate("week", anchorDateKey.value, delta);
  emit("selectDate", next);
}

function toggleEmbeddedExpanded(): void {
  emit("update:embeddedExpanded", !props.embeddedExpanded);
}
const calendar = computed(() => {
  const year = Number(selectedMonth.value.slice(0, 4));
  const month = Number(selectedMonth.value.slice(5));
  const dayCount = new Date(year, month, 0).getDate();
  const firstColumn = (new Date(year, month - 1, 1).getDay() + 6) % 7;
  const dates = Array.from({ length: dayCount }, (_, index) => {
    const day = index + 1;
    return { day, key: `${selectedMonth.value}-${String(day).padStart(2, "0")}`, items: [] as TaxKbCalendarItem[] };
  });
  const byDate = new Map(dates.map((date) => [date.key, date.items]));
  const supplementary: TaxKbCalendarItem[] = [];
  for (const item of items.value) {
    // Only a real date in the displayed month can mark a day. Official standing
    // or cross-period items remain visible in the supplementary list.
    const deadlines = byDate.get(item.end_date ?? "");
    (deadlines ?? supplementary).push(item);
  }
  const weekCount = Math.ceil((firstColumn + dayCount) / 7);
  const weeks = Array.from({ length: weekCount }, (_, week) =>
    weekdays.map((_, weekday) => dates[week * 7 + weekday - firstColumn] ?? null),
  );
  return { weeks, byDate, supplementary };
});
const monthlyDeadlineCount = computed(() => items.value.length - calendar.value.supplementary.length);
const nextDeadline = computed(() => {
  const upcoming = [...calendar.value.byDate].find(([date, entries]) => date >= todayKey.value && entries.length);
  if (!upcoming) return "";
  const [date, entries] = upcoming;
  const day = date === todayKey.value ? "今天" : Number(date.slice(-2)) + "日";
  return `${day}截止 · ${entries.length} 项`;
});
const region = computed(() => activeCalendar.value?.region_label || regionLabel(selectedRegion.value));
const openItems = computed(() => {
  if (!openDate.value) return [];
  const primary = calendar.value.byDate.get(openDate.value);
  if (primary?.length) return primary;
  const fromWeek = embeddedWeekDays.value.find((day) => day.key === openDate.value);
  return fromWeek?.items ?? [];
});
const selectedDateDeadlines = computed(() =>
  props.selectedDate ? calendar.value.byDate.get(props.selectedDate) ?? [] : [],
);
const showAgendaDeadlines = computed(
  () => selectedDateDeadlines.value.length > 0 && !(pinned.value && openDate.value === props.selectedDate),
);
const visibleAgendaDeadlines = computed(() =>
  agendaDeadlinesExpanded.value
    ? selectedDateDeadlines.value
    : selectedDateDeadlines.value.slice(0, AGENDA_DEADLINE_LIMIT),
);
const selectedDateHeading = computed(() => {
  if (!props.selectedDate) return "";
  const short = shortMonthDay(props.selectedDate);
  return props.selectedDate === todayKey.value ? `${short} · 今天` : short;
});

function dayTaskSummary(dateKey: string): HomeTaskCalendarDaySummary | null {
  return props.taskDays?.[dateKey] ?? null;
}

function hasDayMarkers(dateKey: string): boolean {
  const s = dayTaskSummary(dateKey);
  if (!s) return false;
  return (
    s.pending > 0 ||
    (s.deadline_pending ?? 0) > 0 ||
    s.completed_on_day > 0 ||
    s.completed > 0
  );
}

function dayAriaLabel(date: { key: string; items: TaxKbCalendarItem[] }): string {
  const parts = [date.key];
  if (date.items.length) parts.push(`${date.items.length} 项申报截止`);
  const summary = dayTaskSummary(date.key);
  if (summary && hasDayMarkers(date.key)) {
    if (summary.pending > 0) parts.push(`${summary.pending} 项待办`);
    if ((summary.scheduled_pending ?? 0) > 0) parts.push(`${summary.scheduled_pending} 项定时日程`);
    if ((summary.deadline_pending ?? 0) > 0) parts.push(`${summary.deadline_pending} 项截止`);
    if (summary.completed_on_day > 0) parts.push(`当日完成 ${summary.completed_on_day} 项`);
  }
  return parts.join("，");
}

function agendaCompletedLabel(task: HomeTaskItem): string {
  const info = formatCompletedTimestamp(task.completed_at, task.completed_date, effectiveNow.value);
  if (task.completed_date === props.selectedDate) {
    return info.shortLabel.includes(":") ? `当日 ${info.shortLabel}` : "当日完成";
  }
  return `完成于 ${info.shortLabel.replace(/ 完成$/, "")}`;
}

function clearHoverTimers(): void {
  clearTimeout(hoverTimer);
  clearTimeout(closeTimer);
}

function closeDetails(): void {
  clearHoverTimers();
  openDate.value = "";
  pinned.value = false;
  anchor = null;
}

function positionDetails(): void {
  if (!anchor || pinned.value) return;
  const rect = anchor.getBoundingClientRect();
  const { clientWidth: width, clientHeight: height } = document.documentElement;
  if (!width || !height) return;
  const margin = 12;
  if (rect.bottom < margin || rect.top > height - margin) {
    closeDetails();
    return;
  }
  const panelWidth = Math.min(360, width - margin * 2);
  const left = Math.min(Math.max(rect.left, margin), width - panelWidth - margin);
  const spaceBelow = height - rect.bottom - margin;
  const spaceAbove = rect.top - margin;
  const below = spaceBelow >= 220 || spaceBelow >= spaceAbove;
  floatingStyle.value = {
    width: `${panelWidth}px`,
    left: `${left}px`,
    maxHeight: `${Math.max(0, below ? spaceBelow : spaceAbove)}px`,
    ...(below ? { top: `${rect.bottom}px` } : { bottom: `${height - rect.top}px` }),
  };
}

function showDetails(date: string, button: HTMLButtonElement, keepOpen = false): void {
  clearHoverTimers();
  anchor = button;
  openDate.value = date;
  pinned.value = keepOpen;
  positionDetails();
}

function onDateEnter(date: string, event: PointerEvent): void {
  if (event.pointerType !== "mouse" || pinned.value) return;
  clearHoverTimers();
  if (openDate.value === date) return;
  const button = event.currentTarget as HTMLButtonElement;
  openDate.value = "";
  hoverTimer = setTimeout(() => showDetails(date, button), 300);
}

function onDateLeave(): void {
  clearHoverTimers();
  if (!pinned.value && !anchor?.matches(":focus-visible")) {
    // Give the pointer time to cross from the date into the floating panel.
    closeTimer = setTimeout(closeDetails, 120);
  }
}

function onDateFocus(date: string, event: FocusEvent): void {
  const button = event.currentTarget as HTMLButtonElement;
  if (button.matches(":focus-visible")) showDetails(date, button);
}

function onDateClick(date: string, event: MouseEvent, hasDeadlines: boolean): void {
  if (props.interactiveDays) {
    emit("selectDate", date);
  }
  if (!hasDeadlines) {
    closeDetails();
    return;
  }
  if (pinned.value && openDate.value === date) closeDetails();
  else showDetails(date, event.currentTarget as HTMLButtonElement, true);
}

function onDetailsEscape(event: KeyboardEvent): void {
  if (!openDate.value) return;
  event.stopPropagation();
  anchor?.focus();
  closeDetails();
}

watch([selectedMonth, selectedRegion, activeCalendar, isOffline], closeDetails);
watch(selectedMonth, (ym) => {
  emit("monthChange", ym);
});
watch(
  () => props.selectedDate,
  (nextDate) => {
    agendaDeadlinesExpanded.value = false;
    if (!nextDate || !/^\d{4}-\d{2}-\d{2}$/.test(nextDate)) return;
    const nextMonth = nextDate.slice(0, 7);
    if (nextMonth !== selectedMonth.value) {
      selectedMonth.value = nextMonth;
      if (!isOffline.value) void fetchCalendar(true);
    }
  },
);
watch(
  () => store.status,
  (loaded) => {
    if (!loaded) return;
    if (localError.value) localError.value = "";
    if (!regionTouched.value) {
      selectedRegion.value = normalizeTaxKbProvinceCode(
        props.defaultRegionCode || loaded.settings.default_region_code || "000000",
      );
    }
    if (loaded.settings.online_enabled && !props.localOnly && !activeCalendar.value) {
      void fetchCalendar(false);
    }
  },
);
watch(
  () => props.localOnly,
  (localOnly) => {
    if (!localOnly && store.status?.settings.online_enabled) void fetchCalendar();
  },
);

const safeSourceUrl = computed(() =>
  sanitizeHttpsUrl(activeCalendar.value?.source_url || "https://12366.chinatax.gov.cn/bsfw/calendar/main"),
);

const statusSummary = computed<{ text: string; tone: "ok" | "warn" | "muted" }>(() => {
  if (isOffline.value) return { text: "本地缓存", tone: "muted" };
  if (store.calendarLoading) return { text: "正在查询 12366…", tone: "muted" };
  if (store.calendarError || activeCalendar.value?.status === "offline") {
    return { text: "12366 暂不可达", tone: "warn" };
  }
  if (activeCalendar.value?.status === "available") {
    if (nextDeadline.value) return { text: nextDeadline.value, tone: "ok" };
    if (monthlyDeadlineCount.value > 0) {
      return { text: "本月已列截止日均已过", tone: "ok" };
    }
    return { text: `参考事项 ${items.value.length} 项`, tone: "ok" };
  }
  if (activeCalendar.value?.status === "unannounced") {
    return { text: "本月暂未公布", tone: "warn" };
  }
  return { text: store.statusError ? "设置读取失败" : "按需联网读取", tone: "muted" };
});

function formatRange(item: TaxKbCalendarItem): string {
  if (item.start_date && item.end_date) return `${item.start_date} 至 ${item.end_date}`;
  if (item.end_date) return `截止 ${item.end_date}`;
  if (item.start_date) return `自 ${item.start_date} 起`;
  return "";
}

async function fetchCalendar(force = false): Promise<void> {
  localError.value = "";
  if (isOffline.value || store.calendarLoading) return;
  if (!force && activeCalendar.value && activeCalendar.value.status !== "offline") return;
  await store.loadCalendar(selectedMonth.value, selectedRegion.value);
}

function stepMonth(delta: number): void {
  selectedMonth.value = shiftYearMonth(selectedMonth.value, delta);
  if (!isOffline.value) void fetchCalendar(true);
}

function resetToCurrentMonth(): void {
  if (selectedMonth.value === currentMonth.value) return;
  selectedMonth.value = currentMonth.value;
  if (!isOffline.value) void fetchCalendar(true);
}

function onRegionChange(): void {
  regionTouched.value = true;
  if (!isOffline.value) void fetchCalendar(true);
}

async function enableOnlineAndLoad(): Promise<void> {
  if (toggleBusy.value) return;
  toggleBusy.value = true;
  localError.value = "";
  try {
    const status = store.status ?? (await store.loadStatus(false));
    if (!status) {
      localError.value = "暂时无法读取税务知识库设置，请稍后重试。";
      return;
    }
    if (props.localOnly) {
      emit("enableOnline");
      return;
    }
    await store.updateSettings({
      revision: status.settings.revision,
      cache_budget_mib: status.settings.cache_budget_mib,
      online_enabled: true,
      default_region_code: status.settings.default_region_code,
    });
    toast("已开启联网模式，正在读取 12366 月度办税日历");
    await fetchCalendar(true);
  } catch (cause) {
    localError.value = cause instanceof ApiError ? cause.message : errorText(cause);
  } finally {
    toggleBusy.value = false;
  }
}

watch(
  () => [props.defaultRegionCode, store.status?.settings?.default_region_code] as const,
  ([propRegion, settingsRegion]) => {
    if (regionTouched.value) return;
    const candidate = normalizeTaxKbProvinceCode(propRegion || settingsRegion || "000000");
    if (candidate !== selectedRegion.value) {
      selectedRegion.value = candidate;
      if (store.status && !isOffline.value) void fetchCalendar(false);
    }
  },
);

function onExternalRefresh(): void {
  if (!isOffline.value) void fetchCalendar(true);
}

onMounted(async () => {
  window.addEventListener("resize", positionDetails);
  window.addEventListener("scroll", positionDetails, true);
  window.addEventListener("workspace:home-start-refresh", onExternalRefresh);
  // Defensively load Tax KB status first; if a concurrent loadStatus superseded ours,
  // reuse store.status so switching views never flashes a spurious load-error banner.
  const loaded = store.status ?? (await store.loadStatus(false)) ?? store.status;
  if (!loaded) {
    if (!store.statusLoading) {
      localError.value = "无法读取联网设置，请在联网与缓存设置中重试。";
    }
    return;
  }
  if (!regionTouched.value) {
    selectedRegion.value = normalizeTaxKbProvinceCode(
      props.defaultRegionCode || loaded.settings.default_region_code || "000000",
    );
  }
  if (loaded.settings.online_enabled && !props.localOnly) {
    await fetchCalendar(false);
  }
});

onUnmounted(() => {
  closeDetails();
  window.removeEventListener("resize", positionDetails);
  window.removeEventListener("scroll", positionDetails, true);
  window.removeEventListener("workspace:home-start-refresh", onExternalRefresh);
});
</script>

<template>
  <section
    class="tax-cal-card"
    :class="{
      'tax-cal-card--compact': compact,
      'tax-cal-card--linked': interactiveDays,
      'tax-cal-card--embedded': embedded,
      'tax-cal-card--embedded-compact': isEmbeddedCompact,
    }"
    aria-label="月度办税日历"
  >
    <template v-if="isEmbeddedCompact">
      <header class="tax-cal-embed__head">
        <div class="tax-cal-embed__nav">
          <button
            type="button"
            class="home-quiet-btn"
            aria-label="上一周"
            @click="stepEmbeddedWeek(-1)"
          >‹</button>
          <strong class="tax-cal-embed__range">{{ embeddedWeekRangeLabel }}</strong>
          <button
            type="button"
            class="home-quiet-btn"
            aria-label="下一周"
            @click="stepEmbeddedWeek(1)"
          >›</button>
          <span class="tax-cal-status" :class="`tax-cal-status--${statusSummary.tone}`">{{ statusSummary.text }}</span>
        </div>

        <div class="tax-cal-embed__actions">
          <button
            v-if="isOffline"
            type="button"
            class="home-text-action"
            :disabled="toggleBusy || store.settingsSaving"
            @click="enableOnlineAndLoad"
          >{{ toggleBusy ? "开启中…" : "开启联网查看办税日历" }}</button>
          <button
            type="button"
            class="home-text-action tax-cal-embed__toggle"
            :aria-expanded="false"
            @click="toggleEmbeddedExpanded"
          >展开月历 ⌄</button>
        </div>
      </header>

      <div class="tax-cal-week-strip" role="grid" :aria-label="`${embeddedWeekRangeLabel} 周历导航`" @keydown.esc="onDetailsEscape">
        <button
          v-for="day in embeddedWeekDays"
          :key="day.key"
          type="button"
          class="tax-cal-day tax-cal-day--selectable tax-cal-week-cell"
          :class="{
            'tax-cal-day--due': day.items.length > 0,
            'is-selected': selectedDate === day.key,
            'is-open': openDate === day.key,
            'is-other-month': day.ym !== selectedMonth,
          }"
          :aria-current="day.key === todayKey ? 'date' : undefined"
          :aria-pressed="selectedDate === day.key"
          :aria-label="dayAriaLabel(day)"
          :aria-expanded="day.items.length ? openDate === day.key : undefined"
          :aria-controls="day.items.length && openDate === day.key ? detailsId : undefined"
          @pointerenter="day.items.length ? onDateEnter(day.key, $event) : undefined"
          @pointerleave="day.items.length ? onDateLeave() : undefined"
          @focus="day.items.length ? onDateFocus(day.key, $event) : undefined"
          @blur="day.items.length && !pinned ? closeDetails() : undefined"
          @click="onDateClick(day.key, $event, day.items.length > 0)"
        >
          <span class="tax-cal-week-cell__wd">周{{ day.weekday }}</span>
          <span class="tax-cal-day__num">
            <span><template v-if="day.day === 1">{{ day.month }}/</template>{{ day.day }}</span>
            <small v-if="day.items.length" class="tax-cal-day__count" aria-hidden="true">{{ day.items.length }}</small>
          </span>
          <span
            v-if="hasDayMarkers(day.key)"
            class="tax-cal-day__dots"
            aria-hidden="true"
          >
            <span
              v-if="(dayTaskSummary(day.key)?.pending ?? 0) > 0"
              class="tax-cal-dot tax-cal-dot--pending"
              :class="{ 'tax-cal-dot--scheduled': (dayTaskSummary(day.key)?.scheduled_pending ?? 0) > 0 }"
            />
            <span
              v-if="(dayTaskSummary(day.key)?.deadline_pending ?? 0) > 0"
              class="tax-cal-dot tax-cal-dot--deadline"
            />
            <span
              v-if="(dayTaskSummary(day.key)?.completed_on_day ?? 0) > 0 || (dayTaskSummary(day.key)?.completed ?? 0) > 0"
              class="tax-cal-dot tax-cal-dot--done"
              :class="{ 'tax-cal-dot--done-other': (dayTaskSummary(day.key)?.completed_on_day ?? 0) === 0 }"
            />
          </span>
        </button>
      </div>

      <p v-if="embeddedCrossMonthUnloaded" class="tax-cal-embed__note muted">
        跨月日期的 12366 征期可点选该日或展开月历查看。
      </p>
    </template>

    <template v-else>
    <header class="tax-cal-card__head">
      <div class="tax-cal-card__heading">
        <div class="tax-cal-card__title-row">
          <h2>月度办税日历</h2>
          <span class="tax-cal-status" :class="`tax-cal-status--${statusSummary.tone}`">{{ statusSummary.text }}</span>
          <button
            v-if="embedded"
            type="button"
            class="home-text-action tax-cal-embed__toggle"
            :aria-expanded="true"
            @click="toggleEmbeddedExpanded"
          >收起为周历 ⌃</button>
        </div>
        <p class="muted">
          12366 · {{ region }}<template v-if="activeCalendar?.mode === 'cache_fresh' && !isOffline"> · 近期缓存</template>
          <template v-if="monthlyDeadlineCount"> · 本月 {{ monthlyDeadlineCount }} 项征期</template>
        </p>
      </div>

      <div class="tax-cal-card__controls">
        <div class="tax-cal-stepper" role="group" aria-label="切换办税月份">
          <button
            type="button"
            class="ghost"
            aria-label="上个月"
            :disabled="store.calendarLoading"
            @click="stepMonth(-1)"
          >上月</button>
          <span class="tax-cal-stepper__month">{{ monthLabel }}</span>
          <button
            type="button"
            class="ghost"
            aria-label="下个月"
            :disabled="store.calendarLoading"
            @click="stepMonth(1)"
          >下月</button>
          <button
            v-if="selectedMonth !== currentMonth"
            type="button"
            class="ghost"
            :disabled="store.calendarLoading"
            @click="resetToCurrentMonth"
          >本月</button>
        </div>

        <label class="tax-cal-region">
          <span class="sr-only">办税日历地区</span>
          <select
            v-model="selectedRegion"
            aria-label="办税日历地区"
            :disabled="store.calendarLoading"
            @change="onRegionChange"
          >
            <option v-for="reg in TAX_KB_REGIONS" :key="reg.code" :value="reg.code">{{ reg.label }}</option>
          </select>
        </label>

        <button
          type="button"
          class="ghost"
          :disabled="store.calendarLoading || isOffline || !store.status"
          @click="fetchCalendar(true)"
        >{{ store.calendarLoading ? "刷新中…" : "刷新" }}</button>
      </div>
    </header>

    <p v-if="localError" class="banner banner--error" role="alert">{{ localError }}</p>
    <p v-else-if="!isOffline && store.calendarError" class="overview-notice overview-notice--warn" role="status">
      {{ store.calendarError }} 请刷新重试，或前往 12366 官网核对征期。
    </p>

    <div v-if="isOffline" class="tax-cal-card__offline" role="status">
      <div>
        <strong>联网后可查看 {{ region }} 的申报截止日</strong>
        <p class="muted">仅向 12366 查询所选地区和月份，不影响本地待办记录。</p>
      </div>
      <div class="actions">
        <button
          type="button"
          class="primary"
          :disabled="toggleBusy || store.settingsSaving"
          @click="enableOnlineAndLoad"
        >{{ toggleBusy ? "开启中…" : "开启联网查看办税日历" }}</button>
        <button v-if="!showShortcuts" type="button" class="ghost" @click="emit('openSettings')">联网与缓存设置</button>
      </div>
    </div>

    <div v-else-if="store.calendarLoading && !items.length" class="tax-cal-card__empty muted" aria-busy="true">
      正在从 12366 官方公开接口读取 {{ monthLabel }} 办税日历…
    </div>

    <div v-else-if="!items.length && !store.calendarError && !localError" class="tax-cal-card__empty" role="status">
      <p v-if="activeCalendar" class="muted">{{ activeCalendar.notice || "该月办税日历暂未公布，请以主管税务机关最新通知为准。" }}</p>
      <p v-else class="muted">点击「刷新」按需获取 {{ monthLabel }} 的 12366 官方办税征期。</p>
    </div>

    <table class="tax-cal-grid" :aria-label="`${monthLabel}申报截止日`" @keydown.esc="onDetailsEscape">
      <thead>
        <tr>
          <th v-for="weekday in weekdays" :key="weekday" scope="col">周{{ weekday }}</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="(week, row) in calendar.weeks" :key="row">
          <td v-for="(date, column) in week" :key="column">
            <button
              v-if="date && (date.items.length || interactiveDays)"
              type="button"
              class="tax-cal-day"
              :class="{
                'tax-cal-day--due': date.items.length > 0,
                'tax-cal-day--selectable': interactiveDays,
                'is-selected': interactiveDays && selectedDate === date.key,
                'is-open': openDate === date.key,
              }"
              :aria-current="date.key === todayKey ? 'date' : undefined"
              :aria-pressed="interactiveDays ? selectedDate === date.key : undefined"
              :aria-label="dayAriaLabel(date)"
              :aria-expanded="date.items.length ? openDate === date.key : undefined"
              :aria-controls="date.items.length && openDate === date.key ? detailsId : undefined"
              @pointerenter="date.items.length ? onDateEnter(date.key, $event) : undefined"
              @pointerleave="date.items.length ? onDateLeave() : undefined"
              @focus="date.items.length ? onDateFocus(date.key, $event) : undefined"
              @blur="date.items.length && !pinned ? closeDetails() : undefined"
              @click="onDateClick(date.key, $event, date.items.length > 0)"
            >
              <span class="tax-cal-day__num">
                <span>{{ date.day }}</span>
                <small v-if="date.items.length" class="tax-cal-day__count" aria-hidden="true">{{ date.items.length }}</small>
              </span>
              <span
                v-if="interactiveDays && hasDayMarkers(date.key)"
                class="tax-cal-day__dots"
                aria-hidden="true"
              >
                <span
                  v-if="(dayTaskSummary(date.key)?.pending ?? 0) > 0"
                  class="tax-cal-dot tax-cal-dot--pending"
                  :class="{ 'tax-cal-dot--scheduled': (dayTaskSummary(date.key)?.scheduled_pending ?? 0) > 0 }"
                />
                <span
                  v-if="(dayTaskSummary(date.key)?.deadline_pending ?? 0) > 0"
                  class="tax-cal-dot tax-cal-dot--deadline"
                />
                <span
                  v-if="(dayTaskSummary(date.key)?.completed_on_day ?? 0) > 0 || (dayTaskSummary(date.key)?.completed ?? 0) > 0"
                  class="tax-cal-dot tax-cal-dot--done"
                  :class="{ 'tax-cal-dot--done-other': (dayTaskSummary(date.key)?.completed_on_day ?? 0) === 0 }"
                />
              </span>
            </button>
            <span v-else-if="date" class="tax-cal-day" :aria-current="date.key === todayKey ? 'date' : undefined">
              {{ date.day }}
            </span>
          </td>
        </tr>
      </tbody>
    </table>

    <div v-if="interactiveDays" class="tax-cal-legend" aria-hidden="true">
      <span><i class="tax-cal-legend__swatch tax-cal-legend__swatch--due" />征期截止</span>
      <span><i class="tax-cal-dot tax-cal-dot--pending tax-cal-dot--scheduled" />定时/待办</span>
      <span><i class="tax-cal-dot tax-cal-dot--deadline" />截止提醒</span>
      <span><i class="tax-cal-dot tax-cal-dot--done" />完成记录</span>
    </div>
    </template>

    <section
      v-if="openItems.length"
      :id="detailsId"
      class="tax-cal-details"
      :class="{ 'tax-cal-details--floating': !pinned }"
      :style="pinned ? undefined : floatingStyle"
      :aria-label="`${openDate} 申报事项`"
      @pointerenter="clearHoverTimers"
      @pointerleave="onDateLeave"
      @keydown.esc="onDetailsEscape"
    >
      <header>
        <strong><time :datetime="openDate">{{ openDate }}</time> 截止</strong>
        <span class="muted">{{ region }}</span>
        <button v-if="pinned" type="button" class="ghost" @click="anchor?.focus(); closeDetails()">收起明细</button>
      </header>
      <ul>
        <li v-for="(item, index) in openItems" :key="index">
          <div class="tax-cal-details__row">
            <strong>{{ item.tax_item }}</strong>
            <button
              v-if="interactiveDays"
              type="button"
              class="home-text-action"
              @click.stop="emit('addDeadlineTask', { date: openDate, item })"
            >+ 转为待办</button>
          </div>
          <span v-if="item.start_date" class="muted">{{ formatRange(item) }}</span>
          <span v-if="item.authority_name" class="muted">{{ item.authority_name }}</span>
          <span v-if="item.note" class="muted">{{ item.note }}</span>
        </li>
      </ul>
    </section>

    <section
      v-if="interactiveDays && selectedDate && !isEmbeddedCompact"
      class="tax-cal-agenda"
      :aria-label="`${selectedDate} 日历联动记录`"
    >
      <header class="tax-cal-agenda__head">
        <h3>{{ selectedDateHeading }} · 日历联动记录</h3>
        <span class="muted">{{ selectedDate }}</span>
      </header>

      <ul v-if="showAgendaDeadlines" class="tax-cal-agenda__deadlines">
        <li v-for="(item, idx) in visibleAgendaDeadlines" :key="`dl-${idx}`">
          <div class="tax-cal-agenda__item-main">
            <span class="tax-cal-agenda__kind tax-cal-agenda__kind--tax">征期</span>
            <span class="tax-cal-agenda__title">{{ item.tax_item }}</span>
          </div>
          <button
            type="button"
            class="home-text-action"
            @click="emit('addDeadlineTask', { date: selectedDate, item })"
          >+ 加入待办</button>
        </li>
      </ul>
      <button
        v-if="showAgendaDeadlines && selectedDateDeadlines.length > AGENDA_DEADLINE_LIMIT"
        type="button"
        class="home-text-action tax-cal-agenda__more"
        @click="agendaDeadlinesExpanded = !agendaDeadlinesExpanded"
      >{{ agendaDeadlinesExpanded ? "收起征期列表" : `展开全部 ${selectedDateDeadlines.length} 项征期` }}</button>

      <ul v-if="dateActivity.length" class="tax-cal-agenda__tasks">
        <li
          v-for="task in dateActivity"
          :key="task.id"
          :class="{ 'is-done': task.completed }"
        >
          <button
            type="button"
            role="checkbox"
            class="home-task-check home-task-check--sm"
            :class="{ 'is-checked': task.completed }"
            :aria-checked="task.completed"
            :aria-label="task.completed ? `取消完成：${task.content_md}` : `完成：${task.content_md}`"
            @click="emit('toggleActivityTask', task)"
          >
            <svg viewBox="0 0 16 16" aria-hidden="true">
              <path d="M3.5 8.3 6.6 11.4 12.6 4.8" />
            </svg>
          </button>
          <button
            type="button"
            class="tax-cal-agenda__task-btn"
            @click="emit('focusTaskScope', { scope: task.scope, date: taskScopeDate(task, selectedDate) })"
          >
            <span v-if="task.linked_date === selectedDate && task.scheduled_time" class="tax-cal-agenda__time">{{ task.scheduled_time }}</span>
            <HomeMarkdownText :text="task.content_md" />
          </button>
          <span class="tax-cal-agenda__meta">
            <span
              v-if="!task.completed && task.deadline_date === selectedDate"
              class="tax-cal-agenda__deadline"
            >{{ task.deadline_time ? `${task.deadline_time} 截止` : selectedDate === todayKey ? "今日截止" : "当日截止" }}</span>
            <span>{{ scopeShortLabel(task.scope) }}</span>
            <template v-if="task.completed"> · {{ agendaCompletedLabel(task) }}</template>
          </span>
        </li>
      </ul>

      <p v-if="!selectedDateDeadlines.length && !dateActivity.length" class="tax-cal-agenda__empty muted">
        当日未列出待办，可在待办清单中直接新建。
      </p>
    </section>

    <details v-if="!isEmbeddedCompact && calendar.supplementary.length" class="tax-cal-supplement">
      <summary>常年与其他参考事项（{{ calendar.supplementary.length }} 项）</summary>
      <ul>
        <li v-for="(item, index) in calendar.supplementary" :key="index">
          <strong>{{ item.tax_item }}</strong>
          <span class="muted">{{ [formatRange(item), item.authority_name, item.note].filter(Boolean).join(" · ") }}</span>
        </li>
      </ul>
    </details>

    <footer v-if="!isEmbeddedCompact && (showShortcuts || safeSourceUrl)" class="tax-cal-card__foot">
      <div v-if="showShortcuts" class="tax-cal-card__shortcuts">
        <button type="button" class="home-text-action" @click="emit('openTaxKb')">
          <WorkspaceIcon name="book" />税费知识库 →
        </button>
        <button v-if="companyName" type="button" class="home-text-action" @click="emit('openCompanyTax')">
          {{ companyName }} 税费
        </button>
        <button type="button" class="home-text-action" @click="emit('openSettings')">
          联网设置
        </button>
      </div>
      <div class="tax-cal-card__source">
        <span class="muted">征期仅供参考</span>
        <a
          v-if="safeSourceUrl"
          class="tax-cal-card__ext"
          :href="safeSourceUrl"
          target="_blank"
          rel="noopener noreferrer"
        >12366 官网 ↗</a>
      </div>
    </footer>
  </section>
</template>
