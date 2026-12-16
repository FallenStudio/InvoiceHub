<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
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
    companyName?: string | null;
  }>(),
  {
    defaultRegionCode: "",
    compact: false,
    showShortcuts: false,
    companyName: null,
  },
);

const emit = defineEmits<{
  openTaxKb: [];
  openCompanyTax: [];
  openSettings: [];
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

const currentMonth = formatYearMonth(new Date());
const selectedMonth = ref(currentMonth);
const selectedRegion = ref(
  normalizeTaxKbProvinceCode(props.defaultRegionCode || store.status?.settings?.default_region_code || "000000"),
);
const regionTouched = ref(false);
const expanded = ref(false);
const toggleBusy = ref(false);
const localError = ref("");

const activeCalendar = computed(() => {
  const data = store.calendarData;
  if (!data) return null;
  if (data.month !== selectedMonth.value || normalizeTaxKbProvinceCode(data.region_code) !== selectedRegion.value) {
    return null;
  }
  return data;
});

const isOffline = computed(() => {
  if (store.status?.mode === "offline_only") return true;
  return activeCalendar.value?.status === "offline";
});

const monthLabel = computed(() => {
  const [y, m] = selectedMonth.value.split("-");
  return `${y} 年 ${Number(m)} 月`;
});

const isMonthDeadline = (item: TaxKbCalendarItem): boolean =>
  Boolean(item.end_date && item.end_date.startsWith(`${selectedMonth.value}-`));

const items = computed(() => activeCalendar.value?.items ?? []);
const monthlyDeadlineCount = computed(() => items.value.filter(isMonthDeadline).length);
const COMPACT_LIMIT = 4;
const visibleItems = computed(() => {
  if (!props.compact || expanded.value || items.value.length <= COMPACT_LIMIT) {
    return items.value;
  }
  return items.value.slice(0, COMPACT_LIMIT);
});
const hasMoreItems = computed(() => props.compact && items.value.length > COMPACT_LIMIT);

const safeSourceUrl = computed(() =>
  sanitizeHttpsUrl(activeCalendar.value?.source_url || "https://12366.chinatax.gov.cn/bsfw/calendar/main"),
);

const statusBadge = computed<{ text: string; tone: "pill-ok" | "pill-warn" | "pill-danger" | "" }>(() => {
  if (store.calendarLoading) return { text: "正在查询 12366…", tone: "" };
  if (isOffline.value) return { text: "仅离线模式", tone: "pill-warn" };
  if (store.calendarError || activeCalendar.value?.degraded_reason) {
    return { text: "12366 暂不可达", tone: "pill-warn" };
  }
  if (activeCalendar.value?.status === "available") {
    if (monthlyDeadlineCount.value > 0) {
      return { text: `已联网 · 本月 ${monthlyDeadlineCount.value} 项征期`, tone: "pill-ok" };
    }
    return { text: `已联网 · 共 ${items.value.length} 项事项`, tone: "pill-ok" };
  }
  if (activeCalendar.value?.status === "unannounced") {
    return { text: "已联网 · 本月暂未公布", tone: "pill-warn" };
  }
  return { text: store.status ? "已联网就绪" : "按需联网读取", tone: "" };
});

function formatDeadlinePill(item: TaxKbCalendarItem): { label: string; highlight: boolean } {
  const end = item.end_date || "";
  if (isMonthDeadline(item) && end.length >= 10) {
    return { label: `${end.slice(5, 10)} 截止`, highlight: true };
  }
  if (end.length >= 10) {
    return { label: "常年 / 跨期", highlight: false };
  }
  return { label: "参考事项", highlight: false };
}

function formatRange(item: TaxKbCalendarItem): string {
  if (item.start_date && item.end_date) return `${item.start_date} 至 ${item.end_date}`;
  if (item.end_date) return `截止 ${item.end_date}`;
  if (item.start_date) return `自 ${item.start_date} 起`;
  return "";
}

async function fetchCalendar(force = false): Promise<void> {
  localError.value = "";
  if (!force && isOffline.value) return;
  if (!force && activeCalendar.value) return;
  await store.loadCalendar(selectedMonth.value, selectedRegion.value);
}

function stepMonth(delta: number): void {
  selectedMonth.value = shiftYearMonth(selectedMonth.value, delta);
  expanded.value = false;
  if (!isOffline.value) void fetchCalendar(true);
}

function resetToCurrentMonth(): void {
  if (selectedMonth.value === currentMonth) return;
  selectedMonth.value = currentMonth;
  expanded.value = false;
  if (!isOffline.value) void fetchCalendar(true);
}

function onRegionChange(): void {
  regionTouched.value = true;
  expanded.value = false;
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
  // Defensively load Tax KB status first; if a test stub returns a non-TaxKB shape,
  // stay quiet without issuing unguarded requests or throwing.
  const loaded = store.status ?? (await store.loadStatus(false));
  if (!loaded) return;
  if (!regionTouched.value) {
    selectedRegion.value = normalizeTaxKbProvinceCode(
      props.defaultRegionCode || loaded.settings.default_region_code || "000000",
    );
  }
  if (loaded.settings.online_enabled) {
    await fetchCalendar(false);
  }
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
            免登录直读 12366 国家税务总局公开征期<span class="tax-cal-region-tag">（当前地区：{{ activeCalendar?.region_label || regionLabel(selectedRegion) }}）</span>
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
          :disabled="store.calendarLoading || isOffline"
          @click="fetchCalendar(true)"
        >{{ store.calendarLoading ? "刷新中…" : "刷新" }}</button>
      </div>
    </header>

    <p v-if="localError" class="banner banner--error" role="alert">{{ localError }}</p>
    <p v-else-if="store.calendarError" class="overview-notice overview-notice--warn" role="status">
      读取 12366 办税日历失败：{{ store.calendarError }}（点击「刷新」可重试，或直接打开 12366 官网核对）
    </p>

    <div v-if="isOffline" class="tax-cal-card__offline" role="status">
      <div>
        <strong>当前为「仅离线缓存」模式，未向 12366 发起联网请求</strong>
        <p class="muted">月度办税日历只读取官方公开征期，不外发任何公司名称、税号或发票数据。</p>
      </div>
      <div class="actions">
        <button
          type="button"
          class="primary"
          :disabled="toggleBusy || store.settingsSaving"
          @click="enableOnlineAndLoad"
        >{{ toggleBusy ? "开启中…" : "开启联网查看办税日历" }}</button>
        <button type="button" class="ghost" @click="emit('openSettings')">联网与缓存设置</button>
      </div>
    </div>

    <div v-else-if="store.calendarLoading && !items.length" class="tax-cal-card__empty muted" aria-busy="true">
      正在从 12366 官方公开接口读取 {{ monthLabel }} 办税日历…
    </div>

    <template v-else-if="items.length">
      <ul class="tax-cal-list">
        <li
          v-for="item in visibleItems"
          :key="`${item.calendar_id}-${item.tax_item}`"
          class="tax-cal-item"
          :class="{ 'is-deadline': isMonthDeadline(item) }"
        >
          <span
            class="tax-cal-item__badge"
            :class="formatDeadlinePill(item).highlight ? 'is-due' : ''"
          >{{ formatDeadlinePill(item).label }}</span>
          <div class="tax-cal-item__body">
            <strong class="tax-cal-item__title">{{ item.tax_item }}</strong>
            <span class="tax-cal-item__meta muted">
              <span v-if="formatRange(item)">{{ formatRange(item) }}</span>
              <span v-if="item.authority_name"> · {{ item.authority_name }}</span>
              <span v-if="item.note"> · {{ item.note }}</span>
            </span>
          </div>
        </li>
      </ul>

      <div v-if="hasMoreItems" class="tax-cal-card__more">
        <button type="button" class="link" @click="expanded = !expanded">
          {{ expanded ? "收起多余事项" : `展开全部（共 ${items.length} 项）` }}
        </button>
      </div>
    </template>

    <div v-else-if="activeCalendar" class="tax-cal-card__empty">
      <p class="muted">{{ activeCalendar.notice || "该月办税日历暂未公布，请以主管税务机关最新通知为准。" }}</p>
    </div>

    <div v-else class="tax-cal-card__empty">
      <p class="muted">点击「刷新」按需获取 {{ monthLabel }} 的 12366 官方办税征期。</p>
    </div>

    <footer v-if="showShortcuts || safeSourceUrl" class="tax-cal-card__foot">
      <div v-if="showShortcuts" class="tax-cal-card__shortcuts">
        <button type="button" class="primary" @click="emit('openTaxKb')">
          <WorkspaceIcon name="book" />查官方法规与 12366 问答 →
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
