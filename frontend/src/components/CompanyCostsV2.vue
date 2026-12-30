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
import "../costWorkbench.css";
import CostLedgers from "./CostLedgers.vue";
import type { LedgerView } from "../api/costWorkbench";

const views = { reference: "开票参考", details: "成本发票明细", project: "项目规格汇总", checks: "发票校验", business: "经营分析与规则" };
const tools = { analysis: "毛利分析", monitor: "价格监控", records: "报价记录", rules: "定价规则",
  items: "品目与迁移", inventory: "库存对照", service: "服务成本", quote: "定价助手" };
type Tab = keyof typeof tools;
const props = withDefaults(defineProps<{ company: Company; active?: boolean }>(), { active: true });
const companies = getActivePinia() ? useCompaniesStore() : null;
const view = ref<LedgerView | "business">("reference");
const business = computed(() => view.value === "business");
const tab = ref<Tab>("analysis");
const opened = ref(new Set<Tab>());
const remote = ref<boolean | null>(null);
const available = (id: Tab) => id === "analysis" || id === "monitor" || remote.value === false;
const identity = computed(() => JSON.stringify([companySourceKey(props.company, ["cost_invoice_dir", "issued_invoice_dir"]),
  props.company.bound_source_roles]));
function select(id: Tab) {
  tab.value = id;
  opened.value.add(id);
}
function navigate(id: keyof typeof views) {
  view.value = id;
  if (id === "business") select(available(tab.value) ? tab.value : "analysis");
}
function sourceChanged(value: boolean) {
  remote.value = value;
  if (value) {
    if (!available(tab.value)) select("analysis");
    opened.value = new Set([...opened.value].filter(available));
  }
}
const pricingDate = ref(today());
const snapshot = ref<CostSnapshot | null>(null);
const loading = ref(false);
const error = ref("");
const base = computed(() => costBase(props.company.id));
const refreshState = computed(() => companies?.refreshStates[props.company.id]);
const refreshing = computed(() => refreshState.value?.status === "running");
// Records and analysis keep their own reads; bumping this after a save tells them to reload.
const saved = ref(0);
let generation = 0;
let disposed = false;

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
  if (!detail?.companyId || detail.companyId === props.company.id) changed();
}
function refreshSources(): void {
  void companies?.refreshData(props.company.id, { keys: ["cost_invoice_dir", "issued_invoice_dir"] });
}

onMounted(() => window.addEventListener("workspace:company-refreshed", onCompanyRefreshed));
watch(pricingDate, () => { void load(); });
watch(identity, () => {
  // Never keep another company's prices, rules or drafts visible while the new one loads.
  generation += 1;
  remote.value = null;
  opened.value.clear();
  view.value = "reference";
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
    <div class="tabs cost-v2__groups" role="tablist" aria-label="成本分析工作台" data-guide-anchor="cost-views">
      <button v-for="(label, id) in views" :key="id" role="tab" :aria-selected="view === id" @click="navigate(id)">{{ label }}</button>
    </div>
    <p v-if="remote" class="overview-notice overview-notice--warn">只读服务器来源 · 可查台账与经营分析，编辑、导出及占位已关闭。</p>
    <p v-if="refreshing" class="banner banner--note" role="status">{{ refreshState?.message || "正在后台读取发票数据…" }}</p>
    <p v-if="error" class="banner banner--error" role="alert">{{ error }}</p>
    <template v-if="snapshot">
      <p v-if="!snapshot.complete" class="overview-notice overview-notice--warn">来源投影不完整，结存成本待核对。请先更新进销发票。</p>
      <ul v-if="sourceNotes.length || (snapshot.warnings?.length ?? 0)" class="warnings"><li v-for="note in [...sourceNotes, ...(snapshot.warnings ?? []).map(warningText)]" :key="note">{{ note }}</li></ul>
    </template>
    <CostLedgers :key="identity" :company="company" :active="active" :view="view" :snapshot="snapshot" :date="pricingDate"
      :saved="saved" @changed="changed" @source="sourceChanged">
      <label class="field">计划开票日<input v-model.lazy="pricingDate" type="date" aria-label="计划开票日"></label>
      <button v-if="remote === false" :disabled="refreshing || !companies" :aria-busy="refreshing" @click="refreshSources">{{ refreshing ? "读取中…" : "更新进销发票" }}</button>
      <button :disabled="loading" :aria-busy="loading" @click="changed">{{ loading ? "刷新中…" : "刷新页面" }}</button>
    </CostLedgers>
    <div v-if="business" class="tabs cost-v2__subtabs" role="tablist" aria-label="经营分析与规则">
      <template v-for="(label, id) in tools" :key="id">
        <button v-if="available(id)" :id="`cost-v2-tab-${id}`" role="tab" :aria-selected="tab === id" @click="select(id)">{{ label }}</button>
      </template>
    </div>
    <div v-if="opened.has('quote')" v-show="business && tab === 'quote'" role="tabpanel" aria-labelledby="cost-v2-tab-quote">
      <CostQuote :company="company" :snapshot="snapshot" :busy="loading" @changed="changed" @reload="load" />
    </div>
    <div v-if="opened.has('items')" v-show="business && tab === 'items'" role="tabpanel" aria-labelledby="cost-v2-tab-items">
      <CostItems :company="company" :snapshot="snapshot" :busy="loading" @changed="changed" @reload="load" />
    </div>
    <div v-if="opened.has('rules')" v-show="business && tab === 'rules'" role="tabpanel" aria-labelledby="cost-v2-tab-rules">
      <CostRules :company="company" :snapshot="snapshot" :busy="loading" @changed="changed" @reload="load" />
    </div>
    <div v-if="opened.has('analysis')" v-show="business && tab === 'analysis'" role="tabpanel" aria-labelledby="cost-v2-tab-analysis">
      <CostAnalysis :company="company" mode="analysis" :saved="saved" />
    </div>
    <div v-if="opened.has('monitor')" v-show="business && tab === 'monitor'" role="tabpanel" aria-labelledby="cost-v2-tab-monitor">
      <CostAnalysis :company="company" mode="monitor" :saved="saved" :items="snapshot?.items ?? []" />
    </div>
    <div v-if="opened.has('inventory')" v-show="business && tab === 'inventory'" role="tabpanel" aria-labelledby="cost-v2-tab-inventory">
      <CostInventorySetup :company="company" :snapshot="snapshot" :saved="saved" @changed="changed" />
    </div>
    <div v-if="opened.has('records')" v-show="business && tab === 'records'" role="tabpanel" aria-labelledby="cost-v2-tab-records">
      <CostRecords :company="company" :saved="saved" />
    </div>
    <div v-if="opened.has('service')" v-show="business && tab === 'service'" role="tabpanel" aria-labelledby="cost-v2-tab-service">
      <CostServiceCosts :company="company" :saved="saved" @changed="changed" />
    </div>
  </section>
</template>
<style scoped>
.cost-v2__groups { flex-wrap: nowrap; overflow-x: auto; gap: 4px; margin-bottom: 10px; }
.cost-v2__groups [role="tab"] { white-space: nowrap; flex: none; font-size: 14.5px; }
.cost-v2__subtabs { flex-wrap: nowrap; overflow-x: auto; gap: 2px; margin: 10px 0 6px; }
.cost-v2__subtabs [role="tab"] { white-space: nowrap; flex: none; font-size: 13px; padding: 6px 10px; }
</style>
