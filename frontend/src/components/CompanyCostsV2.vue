<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { getActivePinia } from "pinia";
import { request } from "../api/client";
import { costBase, today, warningText, type CostSnapshot } from "../api/costV2";
import type { Company } from "../api/types";
import { errorText } from "../format";
import { companySourceKey, useCompaniesStore } from "../stores/companies";
import CostAnalysis from "./CostAnalysis.vue";
import CostInventorySetup from "./CostInventorySetup.vue";
import CostItems from "./CostItems.vue";
import CostQuote from "./CostQuote.vue";
import CostRecords from "./CostRecords.vue";
import CostRules from "./CostRules.vue";
import CostServiceCosts from "./CostServiceCosts.vue";
import CostStockInvoicing from "./CostStockInvoicing.vue";

type WorkflowGroup = "invoicing" | "review" | "setup";
type Tab = "stock" | "quote" | "analysis" | "monitor" | "records" | "rules" | "items" | "inventory" | "service";

const WORKFLOW_GROUPS: { id: WorkflowGroup; label: string; hint: string; tabs: { id: Tab; label: string }[] }[] = [
  {
    id: "invoicing",
    label: "库存与开票参考",
    hint: "总表看结存、参考价与开票预估，勾选即可预检开票",
    tabs: [
      { id: "stock", label: "库存与开票" },
      { id: "quote", label: "定价助手" },
    ],
  },
  {
    id: "review",
    label: "毛利与风控",
    hint: "复盘已开票实际毛利、采购波动与历史报价归档",
    tabs: [
      { id: "analysis", label: "毛利分析" },
      { id: "monitor", label: "价格监控" },
      { id: "records", label: "报价记录" },
    ],
  },
  {
    id: "setup",
    label: "规则与台账设置",
    hint: "维护定价规则、品目别名、账面库存对照与服务成本",
    tabs: [
      { id: "rules", label: "定价规则" },
      { id: "items", label: "品目与迁移" },
      { id: "inventory", label: "库存对照" },
      { id: "service", label: "服务成本" },
    ],
  },
];

// Unified company cost workbench (COST-09): consolidates the former 9 flat tabs into
// 3 human workflow levels with the Stock & Invoicing main table as the default landing
// view so users immediately see inventory, reference prices, and invoicing status.
const props = withDefaults(defineProps<{ company: Company; active?: boolean; showClassicEntry?: boolean }>(), {
  active: true,
  showClassicEntry: false,
});
const emit = defineEmits<{ openClassic: [] }>();
const companies = getActivePinia() ? useCompaniesStore() : null;
const group = ref<WorkflowGroup>("invoicing");
const lastTabByGroup = ref<Record<WorkflowGroup, Tab>>({
  invoicing: "stock",
  review: "analysis",
  setup: "rules",
});
const tab = ref<Tab>("stock");
const opened = ref(new Set<Tab>(["stock"]));
const pricingDate = ref(today());
const snapshot = ref<CostSnapshot | null>(null);
const loading = ref(false);
const error = ref("");
const base = computed(() => costBase(props.company.id));
const refreshState = computed(() => companies?.refreshStates[props.company.id]);
const refreshing = computed(() => refreshState.value?.status === "running");
const currentGroup = computed(() => WORKFLOW_GROUPS.find(g => g.id === group.value) ?? WORKFLOW_GROUPS[0]!);
// Records and analysis keep their own reads; bumping this after a save tells them to reload.
const saved = ref(0);
let generation = 0;
let disposed = false;

function selectGroup(nextGroup: WorkflowGroup): void {
  group.value = nextGroup;
  const nextTab = lastTabByGroup.value[nextGroup];
  tab.value = nextTab;
  opened.value.add(nextTab);
}

function select(value: Tab): void {
  const owner = WORKFLOW_GROUPS.find(g => g.tabs.some(t => t.id === value));
  if (owner) {
    group.value = owner.id;
    lastTabByGroup.value[owner.id] = value;
  }
  tab.value = value;
  opened.value.add(value);
}

async function load(): Promise<void> {
  const mine = ++generation;
  if (!/^\d{4}-\d{2}-\d{2}$/.test(pricingDate.value)) { error.value = "计划开票日期须为 YYYY-MM-DD。"; return; }
  loading.value = true;
  try {
    const result = await request<CostSnapshot>(`${base.value}?pricing_date=${pricingDate.value}`, { timeoutMs: 120_000 });
    if (disposed || mine !== generation) return;
    snapshot.value = result;
    error.value = "";
  } catch (cause) {
    if (disposed || mine !== generation) return;
    error.value = errorText(cause);
    // A failed read for another planning date (e.g. before the confirmed stock opening)
    // must not leave the previous date's prices under the new date.
    if (snapshot.value && snapshot.value.pricing_date !== pricingDate.value) snapshot.value = null;
  } finally { if (mine === generation) loading.value = false; }
}

function changed(): void { saved.value += 1; void load(); }

function onCompanyRefreshed(event: Event): void {
  const detail = (event as CustomEvent).detail;
  if (!detail?.companyId || detail.companyId === props.company.id) void load();
}
function refreshSources(): void {
  void companies?.refreshData(props.company.id, { keys: ["cost_invoice_dir", "issued_invoice_dir"] });
}

onMounted(() => window.addEventListener("workspace:company-refreshed", onCompanyRefreshed));
watch(pricingDate, () => { void load(); });
watch(() => companySourceKey(props.company, ["cost_invoice_dir", "issued_invoice_dir"]), () => {
  // Never keep another company's prices, rules or drafts visible while the new one loads.
  generation += 1;
  snapshot.value = null;
  error.value = "";
  void load();
}, { immediate: true });
onBeforeUnmount(() => { disposed = true; generation += 1; window.removeEventListener("workspace:company-refreshed", onCompanyRefreshed); });

const sourceNotes = computed(() => Object.entries(snapshot.value?.sources ?? {})
  .filter(([, source]) => source.freshness && !["fresh", "monitored"].includes(source.freshness.state))
  .map(([side, source]) => `${side === "input" ? "成本发票" : "开具发票"}：${source.freshness?.message || source.freshness?.state}`));
</script>

<template>
  <section class="panel cost-v2" :aria-label="`${company.name} 成本分析`">
    <header class="voucher__head cost-v2__head">
      <h3>成本分析</h3>
      <label class="field">计划开票日<input v-model.lazy="pricingDate" type="date" aria-label="计划开票日" :disabled="loading"></label>
      <button type="button" :disabled="refreshing" :aria-busy="refreshing" @click="refreshSources">{{ refreshing ? "读取中…" : "更新进销发票" }}</button>
      <button type="button" :disabled="loading" :aria-busy="loading" @click="load">{{ loading ? "刷新中…" : "刷新页面" }}</button>
      <button v-if="showClassicEntry" type="button" class="ghost cost-v2__classic-btn" @click="emit('openClassic')">历史兼容：经典表（v1）</button>
    </header>
    <p v-if="refreshing" class="banner banner--note" role="status" aria-busy="true">{{ refreshState?.message || "正在后台读取发票数据…" }}</p>
    <p class="overview-notice">① 在总表核对结存、参考价与开票预估 → ② 勾选品目做合规预检并导出官方模板或交付 Agent → ③ 开票归档后自动核销并复盘毛利。</p>
    <p v-if="error" class="banner banner--error" role="alert">{{ error }}</p>
    <template v-if="snapshot">
      <p v-if="!snapshot.complete" class="banner banner--note" role="status">部分发票目录未读取或有变动（来源投影不完整）：当前结存成本暂无法计算，报价会标“待核对”，可点上方“更新进销发票”。</p>
      <ul v-if="sourceNotes.length || snapshot.warnings.length" class="warnings"><li v-for="note in [...sourceNotes, ...snapshot.warnings.map(warningText)]" :key="note">{{ note }}</li></ul>
    </template>
    <div class="tabs cost-v2__groups" role="tablist" aria-label="成本分析工作流">
      <button
        v-for="item in WORKFLOW_GROUPS"
        :id="`cost-v2-group-${item.id}`"
        :key="item.id"
        type="button"
        role="tab"
        :aria-selected="group === item.id"
        @click="selectGroup(item.id)"
      >
        {{ item.label }}
      </button>
    </div>
    <div class="cost-v2__subbar">
      <div class="tabs cost-v2__subtabs" role="tablist" :aria-label="`${currentGroup.label}子视图`">
        <button
          v-for="item in currentGroup.tabs"
          :id="`cost-v2-tab-${item.id}`"
          :key="item.id"
          type="button"
          role="tab"
          :aria-selected="tab === item.id"
          @click="select(item.id)"
        >
          {{ item.label }}
        </button>
      </div>
      <span class="muted cost-v2__hint">{{ currentGroup.hint }}</span>
    </div>
    <div v-if="opened.has('stock')" v-show="tab === 'stock'" role="tabpanel" aria-labelledby="cost-v2-tab-stock">
      <CostStockInvoicing :company="company" :pricing-date="pricingDate" :saved="saved" :active="active && tab === 'stock'" :snapshot="snapshot" @changed="changed" />
    </div>
    <div v-if="opened.has('quote')" v-show="tab === 'quote'" role="tabpanel" aria-labelledby="cost-v2-tab-quote">
      <CostQuote :company="company" :snapshot="snapshot" :busy="loading" @changed="changed" @reload="load" />
    </div>
    <div v-if="opened.has('items')" v-show="tab === 'items'" role="tabpanel" aria-labelledby="cost-v2-tab-items">
      <CostItems :company="company" :snapshot="snapshot" :busy="loading" @changed="changed" @reload="load" />
    </div>
    <div v-if="opened.has('rules')" v-show="tab === 'rules'" role="tabpanel" aria-labelledby="cost-v2-tab-rules">
      <CostRules :company="company" :snapshot="snapshot" :busy="loading" @changed="changed" @reload="load" />
    </div>
    <div v-if="opened.has('analysis')" v-show="tab === 'analysis'" role="tabpanel" aria-labelledby="cost-v2-tab-analysis">
      <CostAnalysis :company="company" mode="analysis" :saved="saved" />
    </div>
    <div v-if="opened.has('monitor')" v-show="tab === 'monitor'" role="tabpanel" aria-labelledby="cost-v2-tab-monitor">
      <CostAnalysis :company="company" mode="monitor" :saved="saved" :items="snapshot?.items ?? []" />
    </div>
    <div v-if="opened.has('inventory')" v-show="tab === 'inventory'" role="tabpanel" aria-labelledby="cost-v2-tab-inventory">
      <CostInventorySetup :company="company" :snapshot="snapshot" :saved="saved" @changed="changed" />
    </div>
    <div v-if="opened.has('records')" v-show="tab === 'records'" role="tabpanel" aria-labelledby="cost-v2-tab-records">
      <CostRecords :company="company" :saved="saved" />
    </div>
    <div v-if="opened.has('service')" v-show="tab === 'service'" role="tabpanel" aria-labelledby="cost-v2-tab-service">
      <CostServiceCosts :company="company" :saved="saved" @changed="changed" />
    </div>
  </section>
</template>

<style scoped>
.cost-v2__classic-btn { margin-left: auto; font-size: 12px; }
.cost-v2 :deep(.tabs) { flex-wrap: wrap; }
.cost-v2 :deep(.tabs [role="tab"]) { white-space: nowrap; }
.cost-v2__subbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 10px;
  padding: 6px 10px;
  border-radius: 6px;
  background: var(--surface-alt, var(--bg-soft, transparent));
  border: 1px solid var(--line);
}
.cost-v2__subtabs { margin: 0; border-bottom: none; }
.cost-v2__hint { font-size: 12px; }
</style>
