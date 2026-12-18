<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, useId, watch } from "vue";
import { ApiError } from "../api/client";
import { errorText } from "../format";
import {
  TAX_KB_REGIONS,
  normalizeTaxKbProvinceCode,
  regionLabel,
  type TaxKbCalendarItem,
  useTaxKbStore,
} from "../stores/taxKb";
import { sanitizeHttpsUrl } from "../taxKbMarkdown";
import { toast } from "../toast";
import WorkspaceIcon from "./WorkspaceIcon.vue";

// Reusable 12366 login-free monthly tax filing calendar card (TAX-01).
// Mounted both at the top of the workspace start page (compact mode) and inside
// the Tax Knowledge Base "月度办税日历" tab (full mode).
const props = withDefaults(
  defineProps<{
    defaultRegionCode?: string;
    compact?: boolean;
    showShortcuts?: boolean;
    localOnly?: boolean;
    companyName?: string | null;
  }>(),
  {
    defaultRegionCode: "",
    compact: false,
    showShortcuts: false,
    localOnly: false,
    companyName: null,
  },
);

const emit = defineEmits<{
  openTaxKb: [];
  openCompanyTax: [];
  openSettings: [];
  enableOnline: [];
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

const today = new Date();
const currentMonth = formatYearMonth(today);
const todayKey = `${currentMonth}-${String(today.getDate()).padStart(2, "0")}`;
const selectedMonth = ref(currentMonth);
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

const items = computed(() => isOffline.value ? [] : activeCalendar.value?.items ?? []);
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
  const upcoming = [...calendar.value.byDate].find(([date, entries]) => date >= todayKey && entries.length);
  if (!upcoming) return "";
  const [date, entries] = upcoming;
  const day = date === todayKey ? "今天" : Number(date.slice(-2)) + "日";
  return `${day}截止 · ${entries.length} 项`;
});
const region = computed(() => activeCalendar.value?.region_label || regionLabel(selectedRegion.value));
const openItems = computed(() => calendar.value.byDate.get(openDate.value) ?? []);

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

function onDateClick(date: string, event: MouseEvent): void {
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
watch(() => props.localOnly, (localOnly) => {
  if (!localOnly && store.status?.settings.online_enabled) void fetchCalendar();
});

const safeSourceUrl = computed(() =>
  sanitizeHttpsUrl(activeCalendar.value?.source_url || "https://12366.chinatax.gov.cn/bsfw/calendar/main"),
);

const statusBadge = computed<{ text: string; tone: "pill-ok" | "pill-warn" | "pill-danger" | "" }>(() => {
  if (isOffline.value) return { text: "本地缓存", tone: "" };
  if (store.calendarLoading) return { text: "正在查询 12366…", tone: "" };
  if (store.calendarError || activeCalendar.value?.status === "offline") {
    return { text: "12366 暂不可达", tone: "pill-warn" };
  }
  if (activeCalendar.value?.status === "available") {
    if (nextDeadline.value) return { text: nextDeadline.value, tone: "pill-ok" };
    if (monthlyDeadlineCount.value > 0) {
      return { text: `本月已列截止日均已过`, tone: "pill-ok" };
    }
    return { text: `参考事项 ${items.value.length} 项`, tone: "pill-ok" };
  }
  if (activeCalendar.value?.status === "unannounced") {
    return { text: "本月暂未公布", tone: "pill-warn" };
  }
  return { text: store.statusError ? "设置读取失败" : "按需联网读取", tone: "" };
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
  if (selectedMonth.value === currentMonth) return;
  selectedMonth.value = currentMonth;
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

onMounted(async () => {
  window.addEventListener("resize", positionDetails);
  window.addEventListener("scroll", positionDetails, true);
  // Defensively load Tax KB status first; if a test stub returns a non-TaxKB shape,
  // stay quiet without issuing unguarded requests or throwing.
  const loaded = store.status ?? (await store.loadStatus(false));
  if (!loaded) {
    localError.value = "无法读取联网设置，请在联网与缓存设置中重试。";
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
});
</script>

<template>
  <section
    class="tax-cal-card"
    :class="{ 'tax-cal-card--compact': compact }"
    aria-label="月度办税日历"
  >
    <header class="tax-cal-card__head">
      <div class="tax-cal-card__title-wrap">
        <span class="tax-cal-card__icon" aria-hidden="true">
          <WorkspaceIcon name="cal" />
        </span>
        <div class="tax-cal-card__heading">
          <div class="tax-cal-card__title-row">
            <h2>月度办税日历</h2>
            <span class="tag" :class="statusBadge.tone">{{ statusBadge.text }}</span>
          </div>
          <p class="muted">
            12366 · {{ region }}<template v-if="activeCalendar?.mode === 'cache_fresh' && !isOffline"> · 近期缓存</template>
            <template v-if="monthlyDeadlineCount"> · {{ monthlyDeadlineCount }} 项，点日期查看</template>
          </p>
        </div>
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
        <p class="muted">仅向 12366 查询所选地区和月份。</p>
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
              v-if="date?.items.length"
              type="button"
              class="tax-cal-day tax-cal-day--due"
              :class="{ 'is-open': openDate === date.key }"
              :aria-current="date.key === todayKey ? 'date' : undefined"
              :aria-label="`${date.key}，${date.items.length} 项申报截止`"
              :aria-expanded="openDate === date.key"
              :aria-controls="openDate === date.key ? detailsId : undefined"
              @pointerenter="onDateEnter(date.key, $event)"
              @pointerleave="onDateLeave"
              @focus="onDateFocus(date.key, $event)"
              @blur="!pinned && closeDetails()"
              @click="onDateClick(date.key, $event)"
            >
              <span>{{ date.day }}</span>
              <small class="tax-cal-day__count" aria-hidden="true">{{ date.items.length }}</small>
            </button>
            <span v-else-if="date" class="tax-cal-day" :aria-current="date.key === todayKey ? 'date' : undefined">
              {{ date.day }}
            </span>
          </td>
        </tr>
      </tbody>
    </table>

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
          <strong>{{ item.tax_item }}</strong>
          <span v-if="item.start_date" class="muted">{{ formatRange(item) }}</span>
          <span v-if="item.authority_name" class="muted">{{ item.authority_name }}</span>
          <span v-if="item.note" class="muted">{{ item.note }}</span>
        </li>
      </ul>
    </section>

    <details v-if="calendar.supplementary.length" class="tax-cal-supplement">
      <summary>常年与其他参考事项（{{ calendar.supplementary.length }} 项）</summary>
      <ul>
        <li v-for="(item, index) in calendar.supplementary" :key="index">
          <strong>{{ item.tax_item }}</strong>
          <span class="muted">{{ [formatRange(item), item.authority_name, item.note].filter(Boolean).join(" · ") }}</span>
        </li>
      </ul>
    </details>

    <footer v-if="showShortcuts || safeSourceUrl" class="tax-cal-card__foot">
      <div v-if="showShortcuts" class="tax-cal-card__shortcuts">
        <button type="button" class="primary" @click="emit('openTaxKb')">
          <WorkspaceIcon name="book" />打开税费知识库 →
        </button>
        <button v-if="companyName" type="button" class="ghost" @click="emit('openCompanyTax')">
          查看 {{ companyName }} 税费
        </button>
        <button type="button" class="ghost" @click="emit('openSettings')">
          联网与缓存设置
        </button>
      </div>
      <div class="tax-cal-card__source">
        <span class="muted">征期仅供参考，以主管税务机关公告为准</span>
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
