<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { request } from "../api/client";
import type { Company, LedgerPayload } from "../api/types";
import { SUBDIR_STATUS_LABELS, errorText, ledgerSourceGap, ledgerSourceHint, money, wan } from "../format";
import { visibleSubdirs as visibleCompanySubdirs } from "../relations";
import { companySourceKey, useCompaniesStore } from "../stores/companies";
import { useWorkspaceStore } from "../stores/workspace";
import WorkspaceIcon from "./WorkspaceIcon.vue";
import WsInfoTip from "./WsInfoTip.vue";
import LedgerGuide from "./LedgerGuide.vue";

// Slim executive CompanyOverview (v1.2 refined Swiss ledger layout):
// Single primary CTA (月度资料核对), asymmetric face-value ledger + tax KV rail,
// proportional 6-month rhythm strip sourced directly from backend ledger.periods,
// hairline-divided action queue & bank accounts without nested card cages.
const props = withDefaults(defineProps<{ company: Company; active?: boolean }>(), { active: true });
const emit = defineEmits<{ section: [name: "directories" | "ledger" | "projects" | "settings"] }>();
const companies = useCompaniesStore();
const workspace = useWorkspaceStore();
const refreshState = computed(() => companies.refreshStates[props.company.id]);
const refreshing = computed(() => refreshState.value?.status === "running");
const ledger = ref<LedgerPayload | null>(null);
const period = ref<"latest" | "quarter" | "year" | "all">("all");
const latestDataMonth = ref("");
const error = ref("");
const loading = ref(false);
let controller: AbortController | undefined;
let generation = 0;
const tax = ref<{ totals: Record<string, string | null> } | null>(null);

const totals = computed(() => ledger.value?.totals);
function figure(key: "input" | "output") {
  const source = ledger.value?.sources?.[key];
  const data = totals.value?.[key];
  const available = ledger.value?.checks_ok !== false && !ledgerSourceGap(source) && data?.count != null;
  return {
    key, label: key === "output" ? "销项" : "进项", hint: ledgerSourceHint(source),
    data: available ? data : null,
  };
}
const figures = computed(() => ({ output: figure("output"), input: figure("input") }));
const comparable = computed(() => Boolean(ledger.value?.checks_ok && figures.value.input.data && figures.value.output.data));
const visibleSubdirs = computed(() => visibleCompanySubdirs(props.company));
const localSubdirs = computed(() => visibleSubdirs.value.filter(item => item.source_kind !== "server_source"));
const complete = computed(() => localSubdirs.value.filter((item) => item.status === "present").length);
const missing = computed(() => localSubdirs.value.filter(item => item.kind !== "custom" && item.status === "missing").length);
const bankSubdir = computed(() => visibleSubdirs.value.find((item) => item.key === "bank_flow_dir"));

const today = new Date();
const currentYearMonth = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}`;
const activeMonthOption = computed(() => latestDataMonth.value || currentYearMonth);

const periods = computed(() => [
  { id: "latest" as const, label: activeMonthOption.value },
  { id: "quarter" as const, label: `${"一二三四"[Math.floor(today.getMonth() / 3)]}季度` },
  { id: "year" as const, label: "今年" },
  { id: "all" as const, label: "全部" },
]);

const range = computed(() => {
  if (period.value === "all") return { start: "", end: "" };
  if (period.value === "latest") {
    const m = activeMonthOption.value;
    return { start: m, end: m };
  }
  const now = new Date();
  const year = now.getFullYear();
  const month = now.getMonth() + 1;
  const start = period.value === "quarter" ? Math.floor((month - 1) / 3) * 3 + 1 : 1;
  return {
    start: `${year}-${String(start).padStart(2, "0")}`,
    end: `${year}-${String(month).padStart(2, "0")}`,
  };
});

const periodLabel = computed(() => {
  if (period.value === "all") {
    return latestDataMonth.value ? `全部期间（最近 ${latestDataMonth.value}）` : "全部期间";
  }
  if (period.value === "latest") return `${activeMonthOption.value} 单月`;
  return `${range.value.start} 至 ${range.value.end}`;
});

// Pure display proportions from backend-provided monthly ledger.periods (never recalculates totals).
const rhythmBars = computed(() => {
  if (!ledger.value || !comparable.value) return [];
  const monthly = (ledger.value.periods ?? [])
    .filter((item) => /^\d{4}-(0[1-9]|1[012])$/.test(item.period))
    .sort((a, b) => a.period.localeCompare(b.period))
    .slice(-6);
  if (!monthly.length) return [];
  const numeric = monthly.map((item) => {
    const outNum = Number(item.output?.pretax ?? 0) || 0;
    const inNum = Number(item.input?.pretax ?? 0) || 0;
    return {
      period: item.period,
      shortLabel: `${item.period.slice(5)}月`,
      outVal: Math.abs(outNum),
      inVal: Math.abs(inNum),
      outNeg: outNum < 0,
      inNeg: inNum < 0,
      outRaw: item.output?.pretax ?? "0",
      inRaw: item.input?.pretax ?? "0",
    };
  });
  const peak = Math.max(...numeric.flatMap((row) => [row.outVal, row.inVal]), 1);
  return numeric.map((row) => ({
    ...row,
    outPct: row.outVal > 0 ? Math.max(12, Math.round((row.outVal / peak) * 100)) : 0,
    inPct: row.inVal > 0 ? Math.max(12, Math.round((row.inVal / peak) * 100)) : 0,
  }));
});

async function load(): Promise<void> {
  const mine = ++generation;
  controller?.abort();
  controller = new AbortController();
  const signal = controller.signal;
  loading.value = true;
  error.value = "";
  ledger.value = null;
  const query = new URLSearchParams({ granularity: "month" });
  if (range.value.start) query.set("start", range.value.start);
  if (range.value.end) query.set("end", range.value.end);
  const base = `/api/v1/companies/${encodeURIComponent(props.company.id)}`;
  tax.value = null;
  const taxQuery = new URLSearchParams(range.value);
  void request<{ totals: Record<string, string | null> }>(`${base}/vat-filing?${taxQuery}`, { signal })
    .then((value) => {
      if (mine === generation) tax.value = value;
    })
    .catch(() => {});
  try {
    const book = await request<LedgerPayload>(`${base}/ledger?${query}`, { signal });
    if (mine !== generation || signal.aborted) return;
    if (book.totals) {
      ledger.value = book;
      if (period.value === "all") {
        const discovered = [
          ...(book.periods ?? []).map((p) => p.period),
          ...(book.bank?.periods ?? []).map((p) => p.period),
        ]
          .filter((m) => /^\d{4}-(0[1-9]|1[012])$/.test(m))
          .sort()
          .at(-1);
        latestDataMonth.value = discovered || "";
      }
    } else {
      error.value = "账簿结果暂不可用。";
    }
  } catch (cause) {
    if (mine !== generation || signal.aborted) return;
    error.value = errorText(cause);
  } finally {
    if (mine === generation && !signal.aborted) loading.value = false;
  }
}

interface PriorityTodo {
  id: string;
  level: "error" | "warn" | "info";
  title: string;
  detail: string;
  actionLabel: string;
  run: () => void;
}

function navigateTo(path: string): void {
  window.dispatchEvent(new CustomEvent("workspace:navigate", { detail: { path } }));
}

function openBankDir(): void {
  if (bankSubdir.value && bankSubdir.value.status === "present") {
    workspace.open({ kind: "directory", companyId: props.company.id, dirKey: bankSubdir.value.key });
    navigateTo("/data");
  } else {
    emit("section", "directories");
  }
}

const priorityTodos = computed<PriorityTodo[]>(() => {
  const list: PriorityTodo[] = [];
  if (ledger.value?.checks_ok === false) {
    list.push({
      id: "ledger-checks",
      level: "error",
      title: "票面金额核对存在出入",
      detail: (ledger.value.checks ?? []).filter((c) => c.ok === false).map((c) => c.message).join("；") || "请打开完整账簿复核。",
      actionLabel: "查看账簿",
      run: () => emit("section", "ledger"),
    });
  }
  const excludedCount = ledger.value?.excluded?.length ?? 0;
  if (excludedCount > 0) {
    list.push({
      id: "excluded-invoices",
      level: "warn",
      title: `${excludedCount} 张发票未计入票面汇总`,
      detail: "存在金额不一致或字段待核对的发票，需人工复核。",
      actionLabel: "去账簿查看",
      run: () => emit("section", "ledger"),
    });
  }
  for (const [key, label] of [["input", "成本发票"], ["output", "开具发票"]] as const) {
    const source = ledger.value?.sources?.[key];
    const hint = ledgerSourceHint(source);
    if (source && hint) {
      const remote = source.source_kind === "server_source";
      const canOpen = source.status === "present" && !source.hidden;
      list.push({
        id: `freshness-${key}`,
        level: "warn",
        title: `${label} · ${hint}`,
        detail: remote ? "请在服务器来源核对绑定及最近一次完整汇总。"
          : !canOpen ? "请核对目录对应路径和显示状态。"
          : source.active ? "当前监控目录需单独点「更新 → 增量更新」。" : "请打开目录检查文件并按提示读取或更新数据。",
        actionLabel: canOpen ? "查看目录" : "管理目录",
        run: () => {
          if (!canOpen) return emit("section", "directories");
          workspace.open({ kind: "directory", companyId: props.company.id, dirKey: source.key });
          navigateTo("/data");
        },
      });
    }
  }
  const bank = ledger.value?.bank;
  if (bank && bank.state === "ok" && (bank.checks_ok === false || (bank.issues?.length ?? 0) > 0)) {
    // 整月资料不全是单独的提示。余额校验失败时优先呈现实际错误，避免被首条提示遮住。
    const failed = bank.checks_ok === false;
    const incompleteOnly = bank.issues?.every((issue) => issue.code === "MONTH_CONTROLS_INCOMPLETE");
    const detail = bank.issues?.find((issue) => issue.level === "错误")?.message
      || bank.checks?.find((check) => !check.ok)?.message
      || bank.issues?.find((issue) => issue.level === "警告")?.message
      || bank.issues?.[0]?.message;
    list.push({
      id: "bank-issues",
      level: failed ? "error" : "warn",
      title: failed ? "银行对账单校验未通过" : incompleteOnly ? "银行对账单整月资料待核实" : "银行对账单有待核对事项",
      detail: detail || "打开银行流水工作台核对连续性与余额链。",
      actionLabel: "查银行流水",
      run: () => openBankDir(),
    });
  } else if (bank && bank.state === "no_statements" && (bank.file_count ?? 0) > 0) {
    list.push({
      id: "bank-unrecognized",
      level: "warn",
      title: "银行目录有文件，尚未识别到对账单",
      detail: "请确认已放入对账单，并检查版式和属期。",
      actionLabel: "查银行版式",
      run: () => openBankDir(),
    });
  }
  if (missing.value > 0) {
    list.push({
      id: "missing-subdirs",
      level: "info",
      title: `尚有 ${missing.value} 个标准资料目录缺失`,
      detail: "可在资料目录页预览补建，或调整映射位置。",
      actionLabel: "管理目录",
      run: () => emit("section", "directories"),
    });
  }
  return list;
});

const bankAccounts = computed(() => ledger.value?.bank?.accounts ?? []);

function onCompanyRefreshed(event: Event): void {
  const detail = (event as CustomEvent).detail;
  if (!detail?.companyId || detail.companyId === props.company.id) void load();
}

function openTax(): void {
  navigateTo("/bookkeeping?workflow=tax");
}

function openMonthlyReview(month?: string): void {
  const targetMonth = month || range.value.end || latestDataMonth.value;
  const suffix = targetMonth ? `?until=${encodeURIComponent(targetMonth)}` : "";
  navigateTo(`/review/monthly${suffix}`);
}

function openConsistency(): void {
  navigateTo("/consistency");
}

function refreshInvoices(): void {
  void companies.refreshData(props.company.id);
}

onMounted(() => window.addEventListener("workspace:company-refreshed", onCompanyRefreshed));
watch(
  () => companySourceKey(props.company),
  () => {
    period.value = "all";
    latestDataMonth.value = "";
    ledger.value = null;
    void load();
  },
  { immediate: true },
);
watch(period, () => {
  ledger.value = null;
  void load();
});
onBeforeUnmount(() => {
  ++generation;
  controller?.abort();
  window.removeEventListener("workspace:company-refreshed", onCompanyRefreshed);
});
</script>

<template>
  <section class="company-overview" aria-label="公司总览">
    <div class="overview-control-bar" data-guide-anchor="overview-period">
      <div class="overview-control-bar__status">
        <span class="muted">本地路径可用 {{ complete }}/{{ localSubdirs.length }} 个<template v-if="visibleSubdirs.length > localSubdirs.length"> · 只读绑定 {{ visibleSubdirs.length - localSubdirs.length }} 个</template></span>
        <span class="overview-sep" aria-hidden="true">/</span>
        <span class="muted">{{ periodLabel }}</span>
        <span class="overview-sep" aria-hidden="true">/</span>
        <button
          type="button"
          class="overview-inline-action"
          :disabled="refreshing"
          :aria-busy="refreshing"
          @click="refreshInvoices"
        >{{ refreshing ? "读取中…" : "更新发票数据" }}</button>
        <button type="button" class="overview-inline-action" @click="emit('section', 'directories')">查看资料夹</button>
      </div>
      <div class="overview-control-bar__right">
        <div class="period-segment" role="group" aria-label="总览期间">
          <button
            v-for="item in periods"
            :key="item.id"
            type="button"
            :aria-pressed="period === item.id"
            @click="period = item.id"
          >{{ item.label }}</button>
        </div>
        <button type="button" class="primary" @click="openMonthlyReview()">月度资料核对</button>
      </div>
    </div>

    <p v-if="refreshing" class="banner banner--note" role="status" aria-busy="true">
      {{ refreshState?.message || "正在后台读取发票数据…" }}
    </p>
    <p v-if="error" class="banner banner--error" role="alert">{{ error }}</p>
    <p v-if="ledger?.checks_ok === false" class="banner banner--error" role="alert">
      金额核对有出入，结果暂不可用。{{ (ledger.checks ?? []).filter((item) => item.ok === false).map((item) => item.message).join("；") }}
    </p>

    <section class="overview-ledger-band" aria-label="票面指标" data-guide-anchor="overview-ledger">
      <div class="overview-ledger-main">
        <header class="overview-band-head">
          <div class="overview-band-head__title">
            <h3>票面往来</h3>
            <WsInfoTip
              label="票面口径与账簿说明"
              text="只取成本发票和开具发票两个主来源的已有汇总，按开票日期归期。查看明细请到「资料 → 发票账簿」。"
            />
          </div>
          <div class="overview-band-head__links">
            <button type="button" class="overview-text-link" @click="emit('section', 'ledger')">发票账簿 →</button>
            <button type="button" class="overview-text-link" @click="emit('section', 'projects')">项目汇总 →</button>
          </div>
        </header>

        <div class="overview-figure-trio">
          <div v-for="item in figures" :key="item.key" class="overview-figure" :class="{ 'overview-figure--key': item.key === 'output' }">
            <span class="overview-figure__label">{{ item.label }}票面（不含税）</span>
            <strong class="overview-figure__val" :title="item.data ? money(item.data.pretax) : undefined">
              {{ item.data ? wan(item.data.pretax) : "—" }}
            </strong>
            <small class="overview-figure__sub">
              {{ item.data ? `${item.data.count} 张 · 税额 ${wan(item.data.tax)}` : item.hint || "待核对" }}
              <span v-if="item.data && item.hint"> · {{ item.hint }}</span>
            </small>
          </div>
          <div class="overview-figure">
            <span class="overview-figure__label">票面进销差额</span>
            <strong class="overview-figure__val" :title="totals && comparable ? money(totals.face_difference_pretax) : undefined">
              {{ totals && comparable ? wan(totals.face_difference_pretax) : "—" }}
            </strong>
            <small class="overview-figure__sub">{{ ledger && !comparable ? "待进销项核对后显示" : "票面参考，非会计利润" }}</small>
          </div>
        </div>

        <LedgerGuide v-if="ledger" :ledger="ledger" />
        <div v-if="rhythmBars.length" class="overview-rhythm" aria-label="近 6 个月票面节奏">
          <div class="overview-rhythm__meta">
            <strong>近 {{ rhythmBars.length }} 个月票面节奏</strong>
            <span>强调色为销项，灰柱为进项，点月核对</span>
          </div>
          <div class="overview-rhythm__bars">
            <button
              v-for="bar in rhythmBars"
              :key="bar.period"
              type="button"
              class="overview-rhythm__item"
              :class="{ 'is-selected': period === 'latest' && bar.period === activeMonthOption }"
              :aria-label="`${bar.period}，销项 ${money(bar.outRaw)}，进项 ${money(bar.inRaw)}，点击核对`"
              :title="`${bar.period} · 销项 ${money(bar.outRaw)} / 进项 ${money(bar.inRaw)} · 点击核对`"
              @click="openMonthlyReview(bar.period)"
            >
              <span class="overview-rhythm__pair" aria-hidden="true">
                <span
                  class="overview-rhythm__bar overview-rhythm__bar--out"
                  :class="{ 'overview-rhythm__bar--zero': bar.outPct === 0, 'overview-rhythm__bar--neg': bar.outNeg }"
                  :style="{ height: `${bar.outPct}%` }"
                />
                <span
                  class="overview-rhythm__bar overview-rhythm__bar--in"
                  :class="{ 'overview-rhythm__bar--zero': bar.inPct === 0, 'overview-rhythm__bar--neg': bar.inNeg }"
                  :style="{ height: `${bar.inPct}%` }"
                />
              </span>
              <span class="overview-rhythm__label">{{ bar.shortLabel }}</span>
            </button>
          </div>
        </div>
      </div>

      <div class="overview-tax-col" aria-label="税务台账" data-guide-anchor="overview-tax">
        <header class="overview-band-head">
          <h3>税务台账</h3>
          <button type="button" class="overview-text-link" @click="openTax">税费记录 →</button>
        </header>
        <div class="overview-kv-ledger">
          <div class="overview-kv-row">
            <span>进项勾选情况</span>
            <button type="button" class="overview-text-link" @click="navigateTo('/review?view=deduction')">抵扣核对 →</button>
          </div>
          <div class="overview-vat">
            <div v-for="(label, key) in { estimated: '增值税 · 手工测算', declared: '本期已申报', paid: '本期已缴' }" :key="key" class="overview-kv-row">
              <span>{{ label }}</span>
              <strong :class="{ 'is-muted': tax?.totals?.[key] == null }">
                {{ tax?.totals?.[key] != null ? `¥${money(tax.totals[key])}` : tax?.totals ? (key === "estimated" ? "未测算" : "未录入") : "暂不可用" }}
              </strong>
            </div>
          </div>
          <div class="overview-kv-row">
            <span>计入票面张数</span>
            <strong>进 {{ figures.input.data?.count ?? "—" }} / 销 {{ figures.output.data?.count ?? "—" }}</strong>
          </div>
        </div>
      </div>
    </section>

    <section class="overview-ops-split" aria-label="待核对事项与银行账户" data-guide-anchor="overview-ops">
      <div class="overview-ops-col" aria-label="优先待办与快捷入口">
        <header class="overview-band-head">
          <h3>待核对事项 <span v-if="priorityTodos.length" class="overview-count">{{ priorityTodos.length }}</span></h3>
          <button type="button" class="overview-text-link" @click="openConsistency">一致性检查 →</button>
        </header>

        <ul v-if="priorityTodos.length" class="overview-action-list">
          <li v-for="todo in priorityTodos" :key="todo.id">
            <button type="button" class="overview-action-row" @click="todo.run()">
              <span class="overview-sev-dot" :class="`overview-sev-dot--${todo.level}`" aria-hidden="true" />
              <span class="overview-action-row__body">
                <strong>{{ todo.title }}</strong>
                <small>{{ todo.detail }}</small>
              </span>
              <span class="overview-action-row__cta">{{ todo.actionLabel }} →</span>
            </button>
          </li>
        </ul>
        <p v-else-if="loading" class="overview-calm-empty">正在读取待核对事项…</p>
        <p v-else-if="!ledger" class="overview-calm-empty">账簿暂不可用，待核对事项尚未确定。</p>
        <p v-else-if="ledger.bank?.state !== 'ok'" class="overview-calm-empty">银行资料尚未核对，请先查看银行账户的读取状态。</p>
        <p v-else class="overview-calm-empty">当前摘要暂无待办。进入「月度资料核对」可按月查验回单、抵扣与社保覆盖。</p>
      </div>

      <div class="overview-ops-col" aria-label="银行流水摘要">
        <header class="overview-band-head">
          <h3>银行账户</h3>
          <button type="button" class="overview-text-link" @click="openBankDir">打开银行流水 →</button>
        </header>

        <div v-if="ledger?.bank?.state === 'ok' && bankAccounts.length" class="overview-bank-list">
          <article v-for="acc in bankAccounts" :key="acc.account_no" class="overview-bank-entry">
            <div class="overview-bank-entry__head">
              <strong>{{ acc.label }}</strong>
              <span class="overview-dot-status" :class="acc.totals.ok ? 'overview-dot-status--ok' : 'overview-dot-status--warn'">
                {{ acc.totals.ok ? "期间余额相符" : "期间余额待核" }}
              </span>
            </div>
            <p class="overview-bank-entry__meta">{{ range.start || acc.first_month }} 至 {{ range.end || acc.last_month }} · {{ acc.totals.rows }} 笔流水</p>
            <div class="overview-bank-nums">
              <div>
                <span>期间收入</span>
                <strong class="bank-num--in">{{ money(acc.totals.inflow) }}</strong>
              </div>
              <div>
                <span>期间支出</span>
                <strong>{{ money(acc.totals.outflow) }}</strong>
              </div>
              <div>
                <span>期末余额</span>
                <strong>{{ acc.totals.closing === null ? "—" : money(acc.totals.closing) }}</strong>
              </div>
            </div>
            <p v-if="acc.totals.missing_months?.length" class="check--failed overview-bank-entry__warn">
              缺月：{{ acc.totals.missing_months.join("、") }}
            </p>
          </article>
        </div>
        <p v-else-if="loading" class="overview-calm-empty">正在读取银行流水摘要…</p>
        <p v-else-if="!ledger?.bank" class="overview-calm-empty">银行流水摘要暂不可用。</p>
        <p v-else class="overview-calm-empty">
          {{ ledger?.bank?.message || "尚未识别到银行对账单；打开银行流水目录可查看文件与导入。" }}
        </p>
      </div>
    </section>

    <section class="overview-sources-band" aria-label="资料目录快捷入口">
      <header class="overview-band-head">
        <h3>资料目录</h3>
      </header>
      <div class="overview-sources">
        <button
          v-for="dir in visibleSubdirs"
          :key="dir.key"
          type="button"
          class="overview-source-link"
          :disabled="dir.status !== 'present'"
          @click="workspace.open({ kind: 'directory', companyId: company.id, dirKey: dir.key }); navigateTo('/data')"
        >
          <WorkspaceIcon :name="(dir.role || dir.key) === 'bank_flow_dir' ? 'bank' : 'folder'" />
          <span>{{ dir.label }}</span>
          <small>{{ dir.source_kind === "server_source" ? "服务器只读" : dir.status === "present" ? "→" : SUBDIR_STATUS_LABELS[dir.status] }}</small>
        </button>
      </div>
    </section>
  </section>
</template>
