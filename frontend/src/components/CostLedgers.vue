<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { ApiError, request } from "../api/client";
import { costBase, unitCost, type CostSnapshot, type StockInvoicingView } from "../api/costV2";
import { lineRules, stockVersion, type Basis, type Ledger, type LedgerView, type Reference, type Selection } from "../api/costWorkbench";
import type { Company } from "../api/types";
import { errorText, money, wan } from "../format";
import { toast } from "../toast";
import CostEdit from "./CostEdit.vue";
import CostCart from "./CostCart.vue";
import CostEvidence from "./CostEvidence.vue";
import WsModal from "./WsModal.vue";

const props = defineProps<{ company: Company; active: boolean; view: LedgerView | "business"; date: string; snapshot: CostSnapshot | null; saved: number }>();
const emit = defineEmits<{ changed: []; source: [remote: boolean] }>();
const modes = { smart: "智能核销", actual_only: "仅看已开实票", manual_only: "仅看人工预填" };
const basis = ref<Basis>("smart");
const search = ref("");
const query = ref("");
const size = ref(30);
const data = ref<Ledger>();
const summary = computed(() => data.value?.summary);
const rows = computed(() => data.value?.items as Reference[] ?? []);
const pageCount = computed(() => Math.max(1, Math.ceil((data.value?.total ?? 0) / size.value)));
const busy = ref(false);
const error = ref("");
const notice = ref("");
const batchNotice = ref("");
const base = costBase(props.company.id);
const writable = computed(() => data.value?.remote === false && data.value.complete && props.active && !busy.value && !error.value);
const cart = ref<Selection[]>([]);
const cartOpen = ref(false);
const ticketCount = ref<number | null>(null);
const selected = (row: Reference) => cart.value.some(i => i.row.key === row.key);
// Ledger rates are percent strings. Profile + recommendations use fractions.
function fraction(percent: string) {
  const [whole, tail] = percent.split(".");
  if (!/^\d+(\.\d+)?$/.test(percent) || !whole || whole.length > 2) return "";
  return ("0." + whole.padStart(2,"0") + (tail ?? "")).replace(/0+$/, "").replace(/\.$/, "");
}
function toggle(row: Reference) {
  if (selected(row)) cart.value = cart.value.filter(i => i.row.key !== row.key);
  else cart.value.push({ row, unit: row.unit, quantity: "", netPrice: row.reference_net_price ?? "", grossPrice: row.reference_gross_price ?? "",
    tax_code: "", tax_rate: fraction(row.output_tax_rate_percent), official_short_cat: "", group: 0 });
}
const origin = ref<{ row: Reference; history: boolean }>();
const edit = ref<{ row: Reference; kind: "alias" | "estimate" | "markup"; value: string }>();
const pending = ref(false);
const applied = computed(() => props.snapshot && props.snapshot.revision === data.value?.source_revision &&
  props.snapshot.pricing_date === props.date ? lineRules(props.snapshot) : undefined);

// COST-10: only attach opening inventory basis when snapshot revision & pricing_date match ledger.
const openingContext = computed(() => {
  const snap = props.snapshot;
  const ledger = data.value;
  if (!snap || !ledger || snap.revision !== ledger.source_revision || snap.pricing_date !== props.date) {
    return null;
  }
  const opening = snap.inventory?.opening;
  const source = opening?.source ?? "";
  const month = opening?.month || snap.inventory?.first_month || "";
  const label = source === "ledger"
    ? `账套读回${month ? ` · ${month}` : ""}`
    : source === "confirmed_snapshot"
      ? `人工确认期初${month ? ` · ${month}` : ""}`
      : source === "zero"
        ? "期初按 0 起算"
        : "期初来源待核";
  const byCategory = new Map((snap.inventory?.items ?? []).map((item) => [item.key, item]));
  const categoryByItemKey = new Map((snap.items ?? []).map((item) => [item.key, item.category_key]));
  return { label, source, month, byCategory, categoryByItemKey };
});

function rowOpeningSummary(row: Reference): string {
  const ctx = openingContext.value;
  if (!ctx) return "";
  const catKey = ctx.categoryByItemKey.get(row.key);
  if (!catKey) return "";
  const inv = ctx.byCategory.get(catKey);
  if (!inv || (inv.open_qty == null && inv.open_amount == null)) return "";
  return `品类期初 ${inv.open_qty ?? "—"} ${inv.unit || row.unit}${inv.open_amount != null ? ` / ¥${money(inv.open_amount)}` : ""}（品类共用）`;
}
function parameter(row: Reference) {
  const rule = applied.value?.get(row.key)?.[1];
  return rule?.kind === "markup" ? rule.value : undefined;
}
function start(row: Reference, kind: "alias" | "estimate" | "markup") {
  edit.value = { row, kind, value: (kind === "alias" ? row.search_alias : kind === "estimate" ? row.estimated_quantity : parameter(row) ?? row.markup_percent) ?? "" };
}
const change = computed(() => {
  if (!edit.value) return;
  const { kind, value } = edit.value;
  return kind === "alias" ? { alias: value.trim() } : kind === "estimate" ? { estimate: value.trim() } : { markup: value.trim() };
});
function clearTransient() {
  pending.value = false; edit.value = undefined; origin.value = undefined;
  cartOpen.value = false; showAlerts.value = false;
}
const alerts = ref<StockInvoicingView["unacknowledged_alerts"]>([]);
const showAlerts = ref(false);
const ackBusy = ref(false);
const ackError = ref("");
let sequence = 0;
let timer: ReturnType<typeof setTimeout>;
async function read(page = 1, retry = true, continuation = false): Promise<void> {
  const mine = ++sequence;
  clearTransient();
  busy.value = false;
  if (!props.active || !props.date) return;
  // A fast tab switch can precede the first ledger response. Resolve the source
  // before enabling local business tools, even if the ledger is already hidden.
  if (props.view === "business" && data.value && data.value.pricing_date === props.date) return;
  const params = new URLSearchParams({ view: props.view === "business" ? "reference" : props.view, basis: basis.value, q: query.value, page: String(page),
    page_size: String(size.value), pricing_date: props.date });
  if (data.value && continuation && retry) params.set("revision", data.value.revision);
  busy.value = true; error.value = "";
  if (retry) notice.value = "";
  try {
    const ledger = await request<Ledger>(base + "/ledger?" + params, { timeoutMs: 120000 });
    if (mine !== sequence) return;
    if (ledger.company_id !== props.company.id || ledger.pricing_date !== props.date) throw new Error("台账来源已变化，请刷新。");
    const refreshAlerts = ledger.stock_revision !== data.value?.stock_revision || ledger.source_revision !== data.value?.source_revision ||
      ledger.pricing_date !== data.value?.pricing_date || data.value?.view !== "reference";
    data.value = ledger;
    emit("source", ledger.remote);
    if (ledger.remote) cart.value = [];
    if (props.view === "reference" && ledger.view === "reference" && !ledger.remote && (refreshAlerts || ledger.summary?.danger_count)) {
      alerts.value = [];
      const stock = await request<StockInvoicingView>(base + "/stock-invoicing?pricing_date=" + props.date);
      if (mine !== sequence) return;
      if (stock.revision !== ledger.stock_revision || stock.source_revision !== ledger.source_revision) throw new ApiError("库存版本已变化", 409);
      alerts.value = stock.unacknowledged_alerts;
      showAlerts.value = alerts.value.length > 0;
    }
  } catch (e) {
    if (mine !== sequence) return;
    if (retry && e instanceof ApiError && e.status === 409) {
      notice.value = "来源或版本变化，已重新读取第一页。";
      return read(1, false);
    }
    error.value = errorText(e);
  } finally { if (mine === sequence) busy.value = false; }
}
async function acknowledge() {
  const ledger = data.value;
  if (!ledger || !writable.value || ackBusy.value) return;
  const mine = sequence;
  ackBusy.value = true; ackError.value = "";
  try {
    await request(base + "/stock-invoicing/acknowledge", { method: "POST", body: { ...stockVersion(ledger),
      fingerprints: Object.fromEntries(alerts.value.map(a => [a.key, a.diff_fingerprint])), confirm: true } });
    if (mine === sequence) { toast("差异已阅，标红保留"); emit("changed"); }
  } catch (e) {
    if (mine === sequence) { ackError.value = errorText(e) + "，请重新核对已阅状态。"; emit("changed"); }
  } finally { ackBusy.value = false; }
}
watch(search, value => { clearTimeout(timer); timer = setTimeout(() => { query.value = value.trim(); }, 240); });
watch([() => props.active, () => props.view, () => props.date, () => props.saved, basis, query, size], () => { void read(); }, { immediate: true });
onBeforeUnmount(() => { sequence++; clearTimeout(timer); });
</script>

<template>
  <div class="cost-tools">
    <template v-if="view !== 'business'">
      <div class="period-segment" aria-label="已开数量口径" data-guide-anchor="cost-basis">
        <button v-for="(label, id) in modes" :key="id" :aria-pressed="basis === id" @click="basis = id">{{ label }}</button>
      </div>
      <input v-model="search" type="search" aria-label="检索台账" maxlength="240" placeholder="品名、别名、规格 · 空格分词" @keydown.enter="query = search.trim()">
    </template>
    <slot />
  </div>
  <div v-if="view !== 'business'" class="cost-ledger" :aria-busy="busy">
    <p v-if="batchNotice" class="banner banner--error" role="alert">{{ batchNotice }} <button @click="batchNotice = ''">知道了</button></p>
    <p v-if="notice || ackError" class="overview-notice" role="status">{{ notice }} {{ ackError }}</p>
    <p v-if="error" class="banner banner--error" role="alert">{{ error }} <button @click="read()">重试读取</button></p>
    <p v-if="busy" role="status">正在读取台账…</p>
    <template v-else-if="data && !error && data.view === view && date === data.pricing_date">
      <template v-if="view === 'reference'">
        <div class="cost-metrics" aria-label="台账统计" data-guide-anchor="cost-metrics">
          <div class="overview-kpi"><span>货物品目数</span><strong>{{ summary?.item_count ?? data.total }}</strong><small>未开 {{ summary?.unissued_count ?? "—" }} · 已开 {{ summary?.issued_count ?? "—" }}</small></div>
          <div class="overview-kpi"><span>进项价税合计（元）</span><strong :title="money(summary?.purchase_gross)">{{ wan(summary?.purchase_gross) }}</strong><small>按购入原票统计<template v-if="openingContext"> · {{ openingContext.label }}</template></small></div>
          <div class="overview-kpi"><span>已开库存合计金额</span><strong :title="money(summary?.issued_gross)">{{ wan(summary?.issued_gross) }}</strong>
            <small v-if="summary && (summary.issued_actual_gross != null || summary.issued_estimated_gross != null)">
              实票 {{ summary.issued_actual_gross != null ? wan(summary.issued_actual_gross) : "—" }}（{{ summary.source_counts.sales_invoices ?? 0 }} 项）· 预填估 {{ summary.issued_estimated_gross != null ? wan(summary.issued_estimated_gross) : "—" }}（{{ summary.source_counts.manual_estimate ?? 0 }} 项）
            </small>
            <small v-else-if="summary">实票 {{ summary.source_counts.sales_invoices ?? 0 }} 项 · 预填 {{ summary.source_counts.manual_estimate ?? 0 }} 项</small>
          </div>
          <div class="overview-kpi"><span>未开库存合计金额</span><strong :title="money(summary?.remaining_gross)">{{ wan(summary?.remaining_gross) }}</strong><small>含税参考估算 · 待核对 {{ summary?.unknown_count ?? "—" }} 项</small></div>
          <div class="overview-kpi"><span>销项核对状态</span><strong :class="{ 'cost-danger': summary?.danger_count }">{{ !summary ? "待更新" : summary.danger_count ? "异常警示" : summary.unknown_count || summary.source_counts.manual_estimate ? "待更新" : "一致" }}</strong>
            <button v-if="alerts.length && writable" class="cost-link" @click="showAlerts = true">未阅差异 {{ alerts.length }} 项</button><small v-else>异常 {{ summary?.danger_count ?? "—" }} 项</small></div>
          <button class="overview-kpi cost-cart-open" data-guide-anchor="cost-cart" :disabled="!writable" @click="cartOpen = true"><span>待开票清单 →</span><strong>已选 {{ cart.length }} 项</strong><small>{{ data.remote ? "只读来源" : ticketCount === null ? "预计拆票待预检" : "预计拆 " + ticketCount + " 张" }}</small></button>
        </div>
        <div class="overview-table-wrap cost-reference-wrap">
          <table class="grid cost-reference" aria-label="开票参考">
            <colgroup><col style="width:4%"><col style="width:20%"><col style="width:8%"><col style="width:13%"><col style="width:10%"><col style="width:17%"><col style="width:17%"><col style="width:11%"></colgroup>
            <thead><tr><th>选</th><th>品名 · 规格 · 单位</th><th class="num">购入量</th><th class="num">已开量</th><th class="num">剩余未开</th><th class="num">成本 / 历史开票均价</th><th class="num">参考单价 / 加价率</th><th>操作</th></tr></thead>
            <tbody>
              <template v-for="r in rows" :key="r.key"><tr :class="{ 'cost-selected': selected(r), 'cost-alert': r.highlight_danger }">
                <td><input type="checkbox" :checked="selected(r)" :disabled="!writable" :aria-label="'勾选开票 ' + r.name + ' ' + r.spec" @change="toggle(r)"></td>
                <td><b>{{ r.name }}</b> · {{ r.spec || "无规格" }} · {{ r.unit }}
                  <div><span v-if="r.search_alias" class="tag">{{ r.search_alias }}</span>
                    <button v-if="writable" class="cost-link" @click="start(r, 'alias')">编辑别名</button>
                    <button class="cost-link" @click="origin = { row:r, history:false }">{{ r.sources.length }} 张来源</button></div>
                  <small v-if="rowOpeningSummary(r)" class="muted">{{ rowOpeningSummary(r) }}</small>
                </td>
                <td class="num">{{ money(r.purchase_quantity) }}</td>
                <td class="num"><b>{{ money(r.display_issued_quantity) }}</b>
                  <div><span class="tag" :class="r.highlight_danger ? 'tag--danger' : r.display_source === 'sales_invoices' ? 'pill-ok' : r.display_source === 'manual_estimate' ? 'pill-warn' : ''">{{ r.highlight_danger ? '差异·卖超' : r.display_source === 'sales_invoices' ? '实票' : r.display_source === 'manual_estimate' ? '预填' : r.state === 'needs_review' ? '待核对' : '未开' }}</span></div>
                  <small v-if="r.highlight_danger" class="cost-danger">{{ r.state_label }} {{ r.alert_acknowledged ? '已阅标红' : '' }}</small>
                  <small v-if="r.has_sales_invoices">实开 {{ r.actual_issued_quantity ?? "待核" }}<template v-if="r.actual_gross != null"> · ¥{{ money(r.actual_gross) }}</template></small>
                  <small v-if="r.estimated_quantity != null" :title="r.estimated_gross_unit_price != null ? `预填含税估算单价 ¥${unitCost(r.estimated_gross_unit_price)}` : undefined">累计预填 {{ r.estimated_quantity }}<template v-if="r.estimated_gross != null"> · 估 ¥{{ money(r.estimated_gross) }}</template></small>
                  <small v-if="r.batch_pending || r.draft_confirmed">待核销</small>
                  <button v-else-if="writable" class="cost-link" @click="start(r,'estimate')">编辑预填</button>
                </td>
                <td class="num"><b>{{ money(r.display_remaining_quantity) }}</b>
                  <small v-if="r.remaining_gross != null" title="按当前含税参考价估算">含税估 ¥{{ money(r.remaining_gross) }}</small>
                </td>
                <td class="num"><span :title="r.closing_weighted_unit_cost ?? ''">结存 {{ unitCost(r.closing_weighted_unit_cost) }}</span>
                  <template v-if="r.history.invoices.length">
                    <div><button class="cost-link" @click="origin = { row:r, history:true }">历史均价 {{ unitCost(r.history.net_average) }}</button></div>
                    <small>实际加价 {{ r.history.actual_markup_percent ?? '—' }}%</small>
                    <small v-if="r.history.ranges.net.min !== r.history.ranges.net.max">{{ unitCost(r.history.ranges.net.min) }} ~ {{ unitCost(r.history.ranges.net.max) }}</small>
                    <small v-if="r.history.needs_review" class="cost-warn">红字 {{ r.history.red_invoice_count }} 张 · 待核对</small>
                  </template><small v-else>暂无销项</small>
                </td>
                <td class="num"><b>含税 {{ money(r.reference_gross_price) }}</b><small>除税 {{ money(r.reference_net_price) }}</small>
                  <button v-if="writable" class="cost-link" @click="start(r,'markup')">加价率 {{ parameter(r) ?? r.markup_percent ?? '—' }}%</button><small v-else>加价率 {{ r.markup_percent ?? '—' }}%</small>
                  <small v-if="writable && parameter(r)">按参考价 {{ r.markup_percent ?? "—" }}%</small>
                  <small v-if="r.below_cost" class="cost-danger">低于结存成本</small><small v-if="r.below_latest" class="cost-warn">低于最近进价</small>
                </td>
                <td><button v-if="writable" class="cost-add" @click="selected(r) ? cartOpen = true : toggle(r)">{{ selected(r) ? "已加购" : "+ 待开票" }}</button><small v-else>只读</small></td>
              </tr>
              <tr v-if="edit?.row.key === r.key && writable"><td colspan="8">
                <form class="cost-inline" @submit.prevent="pending = true">
                  <label>{{ edit.kind === "alias" ? "自定义检索别名" : edit.kind === "markup" ? "单行加价率 %" : "预填已开量" }}
                    <input v-model="edit.value" maxlength="80" :aria-label="edit.kind === 'alias' ? '检索别名' : edit.kind === 'markup' ? '加价率' : '预填数量'"></label>
                  <span v-if="edit.kind === 'alias'">仅助记，不改法定品名。品目合并请编辑标准名称。</span>
                  <template v-if="edit.kind === 'estimate'">
                    <button v-if="r.actual_issued_quantity != null" type="button" @click="edit.value = r.actual_issued_quantity">按销项对齐</button>
                    <button v-if="r.legacy_v1_invoiced_quantity != null" type="button" @click="edit.value = r.legacy_v1_invoiced_quantity">带入经典表数量</button>
                  </template>
                  <button class="primary">预览变更</button><button type="button" @click="edit = undefined">取消</button>
                </form>
              </td></tr></template>
            </tbody>
          </table>
        </div>
      </template>
      <CostEvidence v-else :ledger="data" />
      <p v-if="!data.total" class="empty-state">{{ query ? "没有匹配记录，请调整检索词。" : "暂无记录，请核对日期或更新进销发票。" }}</p>
      <div class="cost-pages">
        <span>共 {{ data.total }} 条</span>
        <label>每页 <select v-model.number="size" aria-label="每页条数"><option v-for="n in [30,60,100]" :key="n">{{ n }}</option></select> 条</label>
        <button :disabled="data.page <= 1" @click="read(data.page - 1,true,true)">上一页</button>
        <span>{{ data.page }} / {{ pageCount }}</span>
        <button :disabled="data.page >= pageCount" @click="read(data.page + 1,true,true)">下一页</button>
      </div>
      <CostEvidence v-if="origin" :ledger="data" :origin="origin" @close="origin = undefined" />
      <CostEdit v-if="pending && change && edit && writable" :change="change" :row="edit.row" :snapshot="snapshot" :ledger="data"
        @close="pending = false" @refresh="clearTransient(); emit('changed')" />
      <WsModal v-if="showAlerts && writable" title="销项核对差异" :closable="!ackBusy" @close="showAlerts = false">
        <p v-for="a in alerts" :key="a.key" class="cost-danger">{{ a.message }}</p>
        <div class="actions"><button :disabled="ackBusy" @click="showAlerts = false">稍后处理</button>
          <button class="primary" :disabled="ackBusy" :aria-busy="ackBusy" @click="acknowledge">{{ ackBusy ? "确认中…" : "已知晓，标红保留" }}</button></div>
      </WsModal>
    </template>
  </div>
  <CostCart v-if="data && !data.remote" v-model="cart" :open="cartOpen && writable" :ledger="data" :company="company" :snapshot="snapshot"
    @close="cartOpen = false" @count="ticketCount = $event" @refresh="batchNotice = $event ?? ''; emit('changed')" />
</template>
