<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { ApiError } from "../../api/client";
import { mappingFields, mappingText, type Preview, type PlanRequest, type Profile, type Stock, type StockRow } from "../../api/invoicingDrafts";
import { etaxApi, type EtaxCreditQuota } from "../../api/etaxReadonly";
import type { Mapping } from "../../api/costWorkbench";
import { useDraft } from "./useDraft";
import PlanTable from "./PlanTable.vue";

const props = defineProps<{profile:Profile;stock:Stock;transfer?:import("../../api/invoicingDrafts").CartTransfer}>();
const {api,run,advance} = useDraft();
const {pricing_date,source_revision,revision} = props.stock;
const version = {pricing_date,source_revision,revision};
const picked = ref<string[]>([]);
const quantities = ref<Record<string,string>>({});
const tax = ref(""), name = ref(""), credit = ref("");
const approvedBuyer = computed(()=>props.profile.buyers[tax.value]);
const invoiceType = ref("special"), mode = ref("tax_exclusive"), basis = ref("total_with_tax");
interface Line {key:string; label:string; quantity:string; unit_price:string; override:boolean; mapping:Partial<Mapping>}
const lines = ref<Line[]>([]);
const preview = ref<{result:Preview;request:PlanRequest}>();
const checked = ref<number[]>([]);
// Read-only reference from the company's AUTO-04 e-tax staging. It never feeds the
// PlanRequest: `available_credit` stays an explicit user-entered value.
const quota = ref<EtaxCreditQuota>();
const quotaRevision = ref<number>();
const quotaState = ref<"idle" | "loading" | "ready" | "none" | "error" | "recovery">("idle");
let quotaTurn = 0;
onBeforeUnmount(() => { quotaTurn += 1; });
async function loadQuota() {
  const turn = ++quotaTurn;
  quota.value = undefined;
  quotaRevision.value = undefined;
  quotaState.value = "loading";
  try {
    const state = await etaxApi(props.stock.company_id).state();
    if (turn !== quotaTurn) return;
    quota.value = state.snapshots.credit_quota;
    quotaRevision.value = state.revision;
    quotaState.value = quota.value ? "ready" : "none";
  } catch (cause) {
    if (turn !== quotaTurn) return;
    quota.value = undefined;
    quotaRevision.value = undefined;
    quotaState.value = cause instanceof ApiError && cause.code === "ETAX_RECOVERY_REQUIRED" ? "recovery" : "error";
  }
}
const quotaCurrent = computed(() => quota.value?.period === props.stock.pricing_date.slice(0, 7));
// Load when the user enters the per-invoice fields step (after selecting lines), so
// the quota is shown next to 可用额度 without delaying the selection table.
watch(() => lines.value.length, (count) => { if (count > 0) void loadQuota(); });
function reason(r:StockRow) {
  if (r.state==="actual_only") return "已有销项，请先在成本分析核对已开数量";
  if (r.draft_confirmed) return "确认回执未核销，请先核对销项实票";
  if (r.batch_pending) return "待核销批次占位";
  if (r.highlight_danger || !["unissued","estimate_only","auto_reconciled"].includes(r.state))
    return r.mismatch_reason || r.state_label || "请先核对预估与销项";
  const available = r.state==="estimate_only" ? r.estimated_quantity : r.remaining_quantity;
  return !available || /^(-|0+(\.0+)?$)/.test(available) ? "无可开数量" : "";
}
function importTicket() {
  const t = props.transfer;
  if (!t) return;
  void run(async()=>{
    // A split ticket is an input suggestion only. Rebind quantities against
    // current server stock before making any plan or reservation available.
    if (t.company_id!==props.stock.company_id || t.source_revision!==source_revision ||
        t.revision!==revision || t.pricing_date!==pricing_date)
      throw Error("公司、日期或库存版本已变化，请返回清单重新预检。");
    const inv = t.invoice;
    const keys = new Set(inv.lines.map(l=>l.key));
    if (!inv.lines.length || keys.size !== inv.lines.length) throw Error("同票重复品目请先在清单合并。");
    for (const l of inv.lines) {
      const r = props.stock.items.find(i=>i.key===l.key);
      if (!r || r.unit!==l.unit) throw Error("品目或单位已变化，请核对库存。");
      if (reason(r)) throw Error(r.name+" · "+reason(r));
    }
    if (props.profile.buyers[inv.buyer_tax_id] && props.profile.buyers[inv.buyer_tax_id]!==inv.buyer_name)
      throw Error("购方与核准档案不符，请先核对。");
    const bound = await api.select({...version,selections:inv.lines.map(({key,quantity})=>({key,quantity}))});
    if (bound.company_id!==t.company_id || bound.stage!=="selection_preview" || bound.source_revision!==source_revision ||
        bound.revision!==revision || bound.pricing_date!==pricing_date || bound.lines.length!==keys.size)
      throw Error("选行版本已变化，请重新预检。");
    const next = inv.lines.map(l=>{
      const row = bound.lines.find(b=>b.source_key===l.key);
      if (!row || row.unit!==l.unit) throw Error("选行品目与原清单不一致。");
      const previous = props.profile.items[l.key] ?? {};
      const mapping:Partial<Mapping> = {};
      const proposed = {tax_code:l.tax_code, tax_rate:l.tax_rate, official_short_cat:t.categories[l.key]};
      for (const k of Object.keys(proposed) as (keyof Mapping)[]) {
        if (previous[k] && proposed[k] && previous[k]!==proposed[k]) throw Error("税收编码或税率与档案不一致，请人工复核。");
        if (!previous[k] && proposed[k]) mapping[k] = proposed[k];
      }
      return {key:l.key,label:[row.item_name,row.spec,row.unit].join(" "),quantity:row.quantity,unit_price:l.unit_price,override:false,mapping};
    });
    tax.value=inv.buyer_tax_id; name.value=inv.buyer_name; invoiceType.value=inv.invoice_type;
    mode.value=inv.price_mode; basis.value=inv.credit_basis; credit.value=inv.available_credit;
    lines.value=next;
  });
}
function select() {
  void run(async()=>{
    const selections = picked.value.map(key=>({key,quantity:quantities.value[key] ?? props.stock.estimates[key] ?? ""}));
    const bound = await api.select({...version,selections});
    if (bound.company_id!==props.stock.company_id || bound.stage!=="selection_preview" ||
        bound.source_revision!==source_revision || bound.revision!==revision || bound.pricing_date!==pricing_date)
      throw Error("选行版本已变化，请重新读取");
    lines.value = bound.lines.map(r=>({key:r.source_key,label:[r.item_name,r.spec,r.unit].join(" "),quantity:r.quantity,
      unit_price:"",override:false,mapping:{}}));
  });
}
function rehearse() {
  const request:PlanRequest = {...version,buyer_tax_id:tax.value,...(approvedBuyer.value?{}:{buyer_name:name.value}),
    invoice_type:invoiceType.value,price_mode:mode.value,credit_basis:basis.value,available_credit:credit.value,
    lines:lines.value.map(r=>({key:r.key,quantity:r.quantity,unit_price:r.unit_price,...r.mapping,
      ...(r.override?{override_tax_code:true as const}:{})}))};
  void run(async()=>{
    const result = await api.preview(request);
    if (!result.plan_hash || result.plan.company_id!==props.stock.company_id || result.plan.profile_revision!==props.profile.revision)
      throw Error("核准档案已变化，请重新读取");
    checked.value = [];
    preview.value = {request,result};
  });
}
function confirm() {
  const {request,result} = preview.value!;
  if (checked.value.length!==result.plan.supplements.length) return;
  void advance(result.plan_hash,{action:"plan",request,confirm:true,...(checked.value.length?{confirm_supplements:true as const}:{})});
}
</script>
<template>
  <div class="draft-block">
    <h3>1 · 选行与预演</h3>
    <button v-if="transfer && !lines.length" class="primary" @click="importTicket">核对并带入 {{ transfer.invoice.buyer_name }} · {{ transfer.invoice.lines.length }} 行</button>
    <template v-if="!lines.length">
      <p v-if="!stock.items.length">该日期没有成本品目。</p>
      <div v-else class="overview-table-wrap">
        <table class="grid" aria-label="可开品目">
          <thead><tr><th>品目 / 规格</th><th>单位</th><th class="num">剩余可开量</th><th>本票数量</th><th>核销状态</th></tr></thead>
          <tbody><tr v-for="r in stock.items" :key="r.key">
            <td><label><input v-model="picked" type="checkbox" :disabled="!!reason(r)" :value="r.key" /> {{ r.name }} {{ r.spec }}</label></td>
            <td>{{ r.unit }}</td><td class="num">{{ r.remaining_quantity ?? '—' }}</td>
            <td><span v-if="r.state==='estimate_only'">沿用预估 {{ r.estimated_quantity }}</span>
              <input v-else v-model="quantities[r.key]" :aria-label="'拟开数量 '+r.name+' '+r.spec" :disabled="!picked.includes(r.key)" :placeholder="'上限 '+(r.remaining_quantity ?? '—')" inputmode="decimal" /></td>
            <td :class="{blocked:reason(r)}">{{ r.state_label }} {{ reason(r) }}</td>
          </tr></tbody>
        </table>
      </div>
      <div><button class="primary" :disabled="!picked.length || picked.length>500" @click="select">校验选行</button></div>
    </template>
    <template v-else-if="!preview">
      <div class="draft-actions">
        <button @click="lines=[]">返回选行</button>
        <button v-for="(buyer,id) in profile.buyers" :key="id" @click="tax=id; name=''">{{ buyer }}</button>
      </div>
      <div class="draft-fields">
        <label>购方税号<input v-model="tax" @input="name=''" /></label>
        <label>购方名称<input v-if="approvedBuyer" :value="approvedBuyer" readonly /><input v-else v-model="name" /></label>
        <label>票种<select v-model="invoiceType"><option value="special">专票</option><option value="ordinary">普票</option></select></label>
        <label>单价口径<select v-model="mode"><option value="tax_exclusive">除税</option><option value="tax_inclusive">含税</option></select></label>
        <label>额度口径<select v-model="basis"><option value="total_with_tax">价税合计</option><option value="amount_without_tax">除税金额</option></select></label>
        <label>可用额度<input v-model="credit" inputmode="decimal" /></label>
      </div>
      <p
        v-if="quotaState === 'ready' && quota"
        class="overview-notice"
        :class="{ 'overview-notice--warn': !quotaCurrent }"
        data-testid="etax-credit-quota"
      >
        电税只读暂存参考（{{ quota.period }}，版本 {{ quotaRevision }}）：可用额度 {{ quota.available ?? "未知" }} / 授信总额度 {{ quota.total ?? "未知" }}。
        {{ quotaCurrent ? "与计划开票日同月。" : "非本期，仅参考。" }}此参考不会自动写入可用额度。
      </p>
      <p v-else-if="quotaState === 'none'" class="muted">暂无电税只读暂存可用额度，可手动填写。</p>
      <p v-else-if="quotaState === 'recovery'" class="overview-notice overview-notice--warn">
        电税只读暂存存在未清理的回写中断残留，请先到「电税只读取数与对账」人工核对；本票可用额度仍可手动填写。
      </p>
      <p v-else-if="quotaState === 'error'" class="muted">暂无法读取电税只读暂存额度，可手动填写。</p>
      <div v-for="(r,i) in lines" :key="r.key" class="draft-row">
        <strong>{{ i+1 }} · {{ r.label }} · 数量 {{ r.quantity }}</strong>
        <span v-if="profile.items[r.key]">只读值来自本公司核准档案，空缺项请逐票补充。</span>
        <label v-if="profile.items[r.key]?.tax_code"><input v-model="r.override" type="checkbox" @change="r.mapping={}" /> 仅本票改码，不改档案</label>
        <p v-if="r.override">原映射 {{ mappingText(profile.items[r.key]) }} → 新映射 {{ mappingText(r.mapping) }}</p>
        <div class="draft-fields">
          <label>单价<input v-model="r.unit_price" inputmode="decimal" /></label>
          <label v-for="(label,k) in mappingFields" :key="k">{{ label }}
            <input v-if="!r.override && profile.items[r.key]?.[k]" :value="profile.items[r.key]?.[k]" readonly />
            <input v-else v-model="r.mapping[k]" />
          </label>
        </div>
      </div>
      <div><button class="primary" @click="rehearse">预演单票计划</button></div>
    </template>
    <template v-else>
      <PlanTable :plan="preview.result.plan" />
      <p v-if="preview.result.plan.supplements.length">逐项核对本票补充，仅用于本票，不改档案。</p>
      <label v-for="(item,i) in preview.result.plan.supplements" :key="i" class="overview-notice draft-check">
        <input v-model="checked" type="checkbox" :value="i" />
        <span>
          <template v-if="item.buyer_tax_id">购方 {{ item.buyer_name }} · {{ item.buyer_tax_id }}</template>
          <template v-else>{{ lines.find(r=>r.key===item.key)?.label }} ·
            <template v-if="item.override">{{ mappingText(item.previous) }} → {{ mappingText(item.override) }}</template>
            <template v-else>补充编码 / 简称 / 税率 {{ mappingText(item) }}</template>
          </template>
        </span>
      </label>
      <div class="draft-actions"><button @click="preview=undefined">返回修改</button>
        <button class="primary" :disabled="checked.length!==preview.result.plan.supplements.length" @click="confirm">确认保存计划</button>
      </div>
    </template>
  </div>
</template>

<style scoped>
.draft-check { flex-wrap: nowrap; align-items: flex-start; }
.draft-check > input { flex: none; margin-top: 2px; }
.draft-check > span { min-width: 0; }
</style>
