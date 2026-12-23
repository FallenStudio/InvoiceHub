<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { ApiError, request } from "../api/client";
import { costBase, decimalText, exportInvoicingTemplatePost, type CostSnapshot } from "../api/costV2";
import { invoiceBase, stockVersion, type Batch, type Batches, type BatchPackage, type BatchRequest,
  type Buyer, type InvoiceInput, type Ledger, type Recommendation, type Selection } from "../api/costWorkbench";
import type { Company } from "../api/types";
import { errorText, money, ratePercent } from "../format";
import { toast } from "../toast";
import CostEdit from "./CostEdit.vue";
import CostInvoicingModal from "./CostInvoicingModal.vue";
import DraftDesk from "./invoicing/DraftDesk.vue";
import WsModal from "./WsModal.vue";

const props = defineProps<{ open:boolean; company: Company; ledger: Ledger; snapshot: CostSnapshot | null }>();
const lines = defineModel<Selection[]>({ required: true });
const emit = defineEmits<{ close: []; refresh: [warning?:string]; count: [number | null] }>();
const base = costBase(props.company.id);
const invoice = invoiceBase(props.company.id);
const batchesUrl = base + "/pending-batches";
const bridge = base + "/invoicing-package";
const safety = "仅预检与导出，须人工复核。绝不自动点击「发票开具」或「批量开具」。";
const tiers = { 1:"本公司核准", 2:"历史销项", 3:"其他公司 · 脱敏" };
const statuses = { pending:"待核销", partial:"部分核销", reconciled:"已核销", cancelled:"已撤销占位", needs_review:"待核对" };
const buyers = ref<Buyer[]>([]);
const recommendations = ref<Record<string,Recommendation[]>>({});
const blank = (): Pick<InvoiceInput,"buyer_name"|"buyer_tax_id"|"invoice_type"> => ({ buyer_name:"", buyer_tax_id:"", invoice_type:"special" });
const groups = ref([blank()]);
const byRate = ref(false);
const priceMode = ref<InvoiceInput["price_mode"]>("tax_exclusive");
// Keep separate user drafts. Switching basis must never reinterpret a net
// value as gross or ask the client to calculate tax.
const priceField = computed(() => priceMode.value === "tax_exclusive" ? "netPrice" : "grossPrice");
const limit = ref("");
const limitBasis = ref("total_with_tax");
const credit = ref("");
const creditBasis = ref("total_with_tax");
const legacy = ref(false);
const archive = ref<Selection>();
const records = ref<Batches>();
const confirm = ref<"reserve" | Batch>();
const result = ref<{ body: BatchRequest; pack: BatchPackage }>();
const signals = ref<BatchPackage>();
const error = ref("");
const message = ref("");
const readError = ref("");
const loading = ref(false);
const writing = ref(false);
const uncertain = ref(false);
const exporting = ref(false);
const template = ref<File>();
const channel = ref("batch");
const locked = computed(() => writing.value || exporting.value || !!confirm.value || !!archive.value);
const acrossUnits = computed(() => lines.value.some(l => l.unit !== l.row.unit));
const transfer = ref<BatchPackage["invoices"][number]>();
const ready = computed(() => !!result.value && !result.value.pack.blocked);
let epoch = 0;
let run = 0;
let lookup = 0;
let timer: ReturnType<typeof setTimeout>;
let alive = true;
const label = (key:string) => {
  const item = props.snapshot?.items.find(i => i.key === key) ?? lines.value.find(l => l.row.key === key)?.row;
  return item ? item.name + " · " + item.spec : "历史品目 " + key.slice(-8);
};
function useBuyer(index:number, value:string) {
  const b = buyers.value[Number(value)];
  if (!value || !b) return;
  Object.assign(groups.value[index]!, { buyer_name:b.buyer_name, buyer_tax_id:b.buyer_tax_id ?? "" });
}
function fill(line: Selection, r: Recommendation) {
  line.tax_code = r.tax_code;
  line.official_short_cat = r.official_short_cat ?? "";
  line.tax_rate = r.tax_rate ?? "";
}
function addGroup() { groups.value.push(blank()); }
function divide(index: number) {
  const line = lines.value[index]!;
  groups.value.push({ ...groups.value[line.group]! });
  // Both quantities must be entered afresh; splitting must never double the requested stock.
  line.quantity = "";
  lines.value = [...lines.value.slice(0, index + 1), { ...line, group:groups.value.length - 1 }, ...lines.value.slice(index + 1)];
}
function remove(index:number) {
  lines.value = lines.value.filter((_, i) => i !== index);
}
function input(): BatchRequest {
  const invoices = new Map<string, InvoiceInput>();
  for (const l of lines.value) {
    const key = l.group + "/" + (byRate.value ? l.tax_rate : "");
    if (!invoices.has(key)) invoices.set(key, { ...groups.value[l.group]!, price_mode:priceMode.value,
      credit_basis:creditBasis.value, available_credit:credit.value, lines:[] });
    invoices.get(key)!.lines.push({ key:l.row.key, unit:l.unit, tax_code:l.tax_code, quantity:l.quantity,
      unit_price:l[priceField.value], rate_kind:"taxable", tax_rate:l.tax_rate });
  }
  return { ...stockVersion(props.ledger), invoices:[...invoices.values()],
    ...(limit.value ? { limit:limit.value, limit_basis:limitBasis.value } : {}) };
}
const draft = computed(input);
const canCheck = computed(() => !!lines.value.length && decimalText(credit.value) &&
  draft.value.invoices.every(i => i.buyer_name && i.buyer_tax_id && i.lines.every(l =>
    /^\d{19}$/.test(l.tax_code) && decimalText(l.quantity) && decimalText(l.unit_price) && decimalText(l.tax_rate ?? "") && l.unit)));
const evidence = computed(() => {
  const prices = new Map<Selection, BatchPackage["invoices"][number]["lines"][number]>();
  const remaining = [...lines.value];
  for (const inv of signals.value?.invoices ?? []) for (const line of inv.lines) {
    const index = remaining.findIndex(l => l.row.key === line.key && l.unit === line.unit && l[priceField.value] === line.unit_price);
    if (index >= 0) prices.set(remaining.splice(index, 1)[0]!, line);
  }
  return prices;
});
function invalidate() {
  transfer.value = undefined;
  run++; clearTimeout(timer); channel.value = "batch"; template.value = undefined;
  result.value = undefined; signals.value = undefined; confirm.value = undefined; loading.value = false;
  emit("count", null);
}
watch(draft, () => {
  invalidate();
  if (props.open && canCheck.value && !writing.value) timer = setTimeout(() => void check(true), 360);
}, { deep:true, flush:"sync" });
async function check(quiet = false) {
  if (!props.open || props.ledger.remote || !lines.value.length || locked.value) return;
  invalidate();
  const mine = run;
  const body = draft.value;
  error.value = "";
  loading.value = true;
  try {
    const pack = await request<BatchPackage>(bridge + "/preview", { method:"POST", body, timeoutMs:120000 });
    if (mine !== run || !props.open) return;
    if (pack?.schema !== "invoicehub.invoicing_task_package/2" || !pack.package_hash) throw new Error("预检数据不完整，请刷新。");
    signals.value = pack;
    emit("count", pack.invoices.length);
    // Background price hints alone must never unlock reservation or export.
    if (!quiet) result.value = { body, pack };
  } catch (e) {
    if (mine === run) error.value = errorText(e);
  } finally { if (mine === run) loading.value = false; }
}
async function getBatches() {
  const mine = ++lookup;
  try {
    const data = await request<Batches>(batchesUrl);
    if (!alive || mine !== lookup) return;
    if (data?.company_id !== props.company.id || !Array.isArray(data.batches)) throw new Error("批次列表不完整");
    records.value = data; uncertain.value = false; readError.value = "";
  } catch (e) {
    if (alive && mine === lookup) { records.value = undefined; readError.value = errorText(e); }
  }
}
async function codes(key: string) {
  const mine = epoch;
  try {
    const data = await request<{ recommendations:Recommendation[] }>(invoice + "/tax-code-recommendations?" +
      new URLSearchParams({ key, pricing_date:props.ledger.pricing_date }));
    if (mine === epoch) recommendations.value[key] = data.recommendations;
  } catch (e) { if (mine === epoch) error.value = errorText(e); }
}
watch(() => props.open, async open => {
  transfer.value = undefined;
  const mine = ++epoch;
  archive.value = undefined; legacy.value = false; template.value = undefined; channel.value = "batch";
  confirm.value = undefined; error.value = "";
  if (!open) { clearTimeout(timer); run++; loading.value = false; return; }
  buyers.value = []; recommendations.value = {}; records.value = undefined;
  void getBatches();
  try {
    const data = await request<{ buyers:Buyer[] }>(invoice + "/buyers?pricing_date=" + props.ledger.pricing_date);
    if (mine === epoch) buyers.value = data.buyers;
  } catch (e) { if (mine === epoch) error.value = errorText(e); }
}, { immediate:true });
watch(() => props.ledger, invalidate);
onBeforeUnmount(() => { alive = false; epoch++; lookup++; run++; clearTimeout(timer); });

async function write() {
  const action = confirm.value;
  const data = records.value;
  const check = result.value;
  if (!action || !props.open || writing.value || uncertain.value || props.ledger.remote || !data) return;
  if (action === "reserve" && (acrossUnits.value || !check?.pack.can_reserve || check.pack.blocked)) return;
  const body = action === "reserve" ? { request:check!.body, package_hash:check!.pack.package_hash, confirm:true } :
    { package_hash:action.package_hash, revision:data.revision, source_revision:data.source_revision, confirm:true };
  writing.value = true;
  lookup++;
  message.value = "";
  try {
    const response = await request<Batches>(batchesUrl + (action === "reserve" ? "" : "/cancel"), { method:"POST", body, timeoutMs:120000 });
    if (!alive) return;
    if (response?.company_id !== props.company.id || !response.batches?.some(b => b.package_hash === body.package_hash))
      throw new Error("批次结果不完整");
    records.value = response;
    if (action === "reserve") {
      lines.value = [];
      groups.value = [blank()];
      credit.value = "";
    }
    if (props.open) toast(action === "reserve" ? "已同步人工预填占位" : "已撤销未核销部分");
  } catch (e) {
    if (!alive) return;
    // A lost response can mean the atomic write succeeded. Only query the ledger;
    // invalidate the old package and require a fresh explicit preview.
    uncertain.value = true;
    message.value = (e instanceof ApiError && e.status === 409 ? "版本冲突" : "请核对写入结果") + " · " + errorText(e) + "。已请求重读批次，未重复提交。";
    await getBatches();
  } finally {
    writing.value = false;
    if (alive) { invalidate(); emit("refresh", message.value); }
  }
}
async function copyPackage() {
  if (!ready.value) return;
  try { await navigator.clipboard.writeText(JSON.stringify(result.value!.pack, null, 2)); toast("已复制多票任务包"); }
  catch { error.value = "无法复制，请检查剪贴板权限。"; }
}
function readFileAsBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = String(reader.result ?? "");
      const idx = result.indexOf(",");
      resolve(idx >= 0 ? result.slice(idx + 1) : result);
    };
    reader.onerror = () => reject(new Error("读取本地模板文件失败。"));
    reader.readAsDataURL(file);
  });
}


async function download() {
  const current = result.value;
  if (!template.value || !current || !ready.value || locked.value || props.ledger.remote) return;
  exporting.value = true;
  const mine = epoch;
  try {
    if (template.value.size > 10 * 1024 * 1024) throw new Error("请选择不超过 10 MiB 的官方空白模板。");
    const template_base64 = await readFileAsBase64(template.value);
    if (mine !== epoch || result.value !== current) return;
    const body = channel.value === "batch"
      ? { request:current.body, package_hash:current.pack.package_hash, confirm:true, template_base64 }
      : { ...current.body.invoices[0], pricing_date:current.body.pricing_date, template_mode:"blue_detail", template_base64 };
    await exportInvoicingTemplatePost(bridge + "/export-template", body, "开票清单.xlsx");
    if (mine === epoch) toast("模板已读回校验并下载");
  } catch (e) { if (mine === epoch) error.value = errorText(e); }
  finally { exporting.value = false; }
}
</script>
<template>
  <WsModal v-if="open && !transfer" drawer title="待开票清单" :subtitle="company.name + ' · ' + ledger.pricing_date" :closable="!locked" @close="emit('close')">
    <p class="overview-notice overview-notice--warn">{{ safety }}</p>
    <p v-if="message" class="banner banner--note" role="status">{{ message }}</p>
    <p v-if="error" class="banner banner--error" role="alert">{{ error }}</p>
    <div v-if="lines.length" class="cost-cart">
      <fieldset :disabled="locked">
        <legend>开票设置</legend>
        <div class="cost-fields">
          <label class="field">可用额度<input v-model.trim="credit" inputmode="decimal" aria-label="当月可用发票额度"></label>
          <label class="field">额度口径<select v-model="creditBasis"><option value="total_with_tax">价税合计</option><option value="amount_without_tax">除税金额</option></select></label>
          <label class="field">单价口径<select v-model="priceMode" aria-label="单价口径"><option value="tax_exclusive">除税单价</option><option value="tax_inclusive">含税单价</option></select></label>
          <label class="field">单张上限<input v-model.trim="limit" aria-label="单张上限" placeholder="不限" inputmode="decimal"></label>
          <label class="field">上限口径<select v-model="limitBasis"><option value="total_with_tax">价税合计</option><option value="amount_without_tax">除税金额</option></select></label>
          <label><input v-model="byRate" type="checkbox" aria-label="按税率分票"> 按税率分票</label>
        </div>
        <small>初始单价取除税参考价。切换口径不换算单价，请逐行确认。单行超限须手工调整。</small>
      </fieldset>
      <fieldset v-for="(g,i) in groups" :key="i" :disabled="locked">
        <legend>票组 {{ i+1 }} · {{ g.buyer_name || "待填购方" }}</legend>
        <div class="cost-fields">
          <label class="field">常用购方<select :aria-label="'常用购方 '+(i+1)" @change="useBuyer(i, ($event.target as HTMLSelectElement).value)">
            <option value="">手工填写</option><option v-for="(b,n) in buyers" :key="n" :value="n">{{ b.buyer_name }} · {{ b.invoice_count }} 张 · {{ b.buyer_tax_id || "需补税号" }}</option>
          </select></label>
          <label class="field">购买方名称<input v-model.trim="g.buyer_name" :aria-label="'购买方名称 '+(i+1)"></label>
          <label class="field">购方税号<input v-model.trim="g.buyer_tax_id" :aria-label="'购方税号 '+(i+1)" placeholder="请补填税号"></label>
          <label class="field">票种<select v-model="g.invoice_type"><option value="special">专票</option><option value="ordinary">普票</option></select></label>
        </div>
        <small v-if="g.buyer_name && !g.buyer_tax_id" class="cost-warn">请补填购方税号</small>
      </fieldset>
      <div class="actions"><button @click="addGroup" :disabled="groups.length >= 100">添加购方 / 票组</button>
        <button @click="legacy = true">单票高级预检与模板</button></div>
      <fieldset v-for="(l,i) in lines" :key="i" :disabled="locked">
        <legend>{{ l.row.name }} · {{ l.row.spec }} · 库存单位 {{ l.row.unit }}</legend>
        <div class="cost-fields">
          <label class="field">归入票组<select v-model.number="l.group" :aria-label="'票组 '+(i+1)"><option v-for="(g,n) in groups" :key="n" :value="n">{{ n+1 }} · {{ g.buyer_name || "待填购方" }}</option></select></label>
          <label class="field">数量<input v-model.trim="l.quantity" :aria-label="'数量 '+(i+1)" inputmode="decimal" :placeholder="'剩余 '+(l.row.remaining_quantity ?? '待核对')"></label>
          <label class="field">{{ priceMode === "tax_exclusive" ? "除税" : "含税" }}单价<input v-model.trim="l[priceField]" :aria-label="'单价 '+(i+1)" inputmode="decimal"></label>
          <label class="field">开票单位<input v-model.trim="l.unit" :aria-label="'开票单位 '+(i+1)"></label>
          <label class="field">税率（小数）<input v-model.trim="l.tax_rate" :aria-label="'税率 '+(i+1)" placeholder="如 0.13"></label>
          <label class="field">税收分类编码<input v-model.trim="l.tax_code" :aria-label="'税收分类编码 '+(i+1)" maxlength="19" placeholder="19 位数字"></label>
          <label class="field">官方简称<input v-model.trim="l.official_short_cat" :aria-label="'官方简称 '+(i+1)"></label>
        </div>
        <p v-if="l.unit !== l.row.unit" class="cost-warn">跨单位开票（不可自动占位），请人工核对折算。</p>
        <p v-if="evidence.get(l)?.below_cost" class="cost-danger">低于结存成本</p>
        <p v-if="evidence.get(l)?.below_latest" class="cost-warn">低于最近进价</p>
        <div class="actions">
          <button @click="codes(l.row.key)">查询商编推荐</button>
          <button :disabled="!l.tax_code || !l.official_short_cat || !l.tax_rate" @click="archive = l">保存到核准档案</button>
          <button @click="divide(i)" :disabled="groups.length >= 100">拆给另一购方</button>
          <button @click="remove(i)">移除</button>
        </div>
        <div v-if="recommendations[l.row.key]" class="cost-choices">
          <small>{{ recommendations[l.row.key]?.length ? "点选只填入草稿。核准时税率须为小数（如 0.13）。" : "暂无可核验商编" }}</small>
          <button v-for="r in recommendations[l.row.key]" :key="r.tax_code" @click="fill(l,r)">{{ tiers[r.source_tier] }} · {{ r.tax_code }} · {{ r.official_short_cat || '待补简称' }} · {{ ratePercent(r.tax_rate) }}</button>
        </div>
      </fieldset>
      <div class="actions"><button class="primary" :disabled="locked" :aria-busy="loading" @click="check()">{{ loading ? "预检中…" : "预检并预览拆票" }}</button>
        <small>填写完整后自动查询价格提醒</small></div>
      <section v-if="result" aria-label="拆票结果">
        <h3>预检{{ result.pack.blocked ? "阻断" : "通过" }} · {{ result.pack.invoices.length }} 张 · 价税合计 {{ money(result.pack.totals.total_with_tax) }}</h3>
        <p v-for="b in result.pack.blocks" :key="b" class="cost-danger">{{ b }}</p>
        <p v-for="w in result.pack.warnings" :key="w" class="cost-warn">{{ w }}</p>
        <article v-for="inv in result.pack.invoices" :key="inv.serial">
          <p v-if="ready && inv.lines.some(l=>lines.some(x=>x.row.key===l.key && x.row.state==='actual_only'))" class="cost-warn">已有销项，请先在成本分析核对已开数量，再带入单票草稿。</p>
          <button v-else-if="ready" type="button" :disabled="locked || uncertain" @click="transfer=inv">带入单票草稿</button>
          <h4>{{ inv.serial }} · {{ inv.buyer_name }} · {{ inv.invoice_type === 'special' ? '专票' : '普票' }}</h4>
          <p v-for="(f,i) in [...inv.gate.findings, ...inv.batch_findings]" :key="i" :class="f.severity === 'block' ? 'cost-danger' : 'cost-warn'">{{ f.code }} · {{ f.message }}</p>
          <p class="cost-cart__scroll-hint">表格共 6 列，窄屏可左右滑动查看完整税率、金额与税额。</p>
          <div class="overview-table-wrap"><table class="grid"><thead><tr><th>品目</th><th>数量</th><th>单价</th><th>税率</th><th>金额</th><th>税额</th></tr></thead>
            <tbody><tr v-for="(line,i) in inv.lines" :key="i"><td>{{ line.item_name }} {{ line.spec }}</td><td>{{ line.quantity }} {{ line.unit }}</td>
              <td>{{ money(line.unit_price) }}</td><td>{{ ratePercent(line.tax_rate) }}</td><td>{{ money(line.amount) }}</td><td>{{ money(line.tax_amount) }}</td></tr></tbody>
          </table></div>
          <p>除税 {{ money(inv.totals.amount_without_tax) }} · 税额 {{ money(inv.totals.tax) }} · 价税合计 {{ money(inv.totals.total_with_tax) }}</p>
        </article>
        <template v-if="ready">
          <div class="cost-fields">
            <label class="field">导出模板<select v-model="channel"><option value="batch">批量开票导入模板（pt:20260401）</option><option v-if="result.pack.invoices.length === 1" value="detail">项目明细导入模板（mx;20250501）</option></select></label>
            <label class="field">官方空白模板<input type="file" accept=".xlsx" @change="template = ($event.target as HTMLInputElement).files?.[0]"></label>
          </div>
          <div class="actions"><button :disabled="!template || locked" :aria-busy="exporting" @click="download">{{ exporting ? "导出中…" : "确认导出模板" }}</button>
            <button @click="copyPackage">复制 Agent 任务包 JSON</button></div>
          <h4>人工预填占位 · 原数量 → 本批增量 → 目标数量</h4>
          <p v-for="(line,key) in result.pack.reservation_preview" :key="key">{{ label(key) }} · {{ line.base }} → +{{ line.increment }} → {{ line.target }}</p>
          <button :disabled="acrossUnits || !result.pack.can_reserve || !records || uncertain || locked" @click="confirm = 'reserve'">同步写入人工预填占位</button>
        </template>
      </section>
    </div>
    <p v-else class="empty-state">从开票参考勾选品目，可跨页、跨筛选添加。</p>
    <h3>待开批次记录</h3>
    <p v-if="readError" class="banner banner--error">{{ readError }}</p>
    <button :disabled="locked" @click="getBatches">刷新批次</button>
    <p v-if="records && !records.batches.length" class="muted">暂无记录</p>
    <article v-for="b in records?.batches" :key="b.package_hash" class="cost-batch">
      <b>{{ b.pricing_date }} · {{ b.serials.join("、") }} · {{ statuses[b.status] }}</b>
      <p v-for="(line,key) in b.items" :key="key">{{ label(key) }} · {{ line.buyers.join("、") }} · 已核销 {{ line.reconciled_quantity ?? "待核对" }} · 待核销 {{ line.pending_quantity ?? "待核对" }} · 已撤销 {{ line.cancelled_quantity ?? "—" }}</p>
      <button v-if="['pending','partial'].includes(b.status)" :disabled="locked || uncertain" @click="confirm = b">撤销占位</button>
    </article>
  </WsModal>
  <WsModal v-if="open && transfer && result && !ledger.remote" wide title="从待开票清单创建草稿"
    :subtitle="company.name+' · '+transfer.serial" @close="transfer=undefined">
    <DraftDesk :id="company.id" :transfer="{...stockVersion(ledger), company_id:company.id, invoice:transfer,
      categories:Object.fromEntries(lines.map(l=>[l.row.key,l.official_short_cat]))}" @costs="transfer=undefined; emit('refresh')" />
  </WsModal>
  <WsModal v-if="open && confirm" :title="confirm === 'reserve' ? '确认同步预填' : '确认撤销占位'" :closable="!writing" @close="confirm = undefined">
    <p v-if="confirm === 'reserve'">将本批未核销增量写入 {{ company.name }} 的人工预填，已开实票不变。{{ safety }}</p>
    <p v-else>撤销 {{ confirm.serials.join("、") }} 的未核销量，保留实票与已核销部分。</p>
    <button class="primary" :disabled="writing" :aria-busy="writing" @click="write">{{ writing ? "保存中…" : confirm === "reserve" ? "确认占位" : "确认撤销" }}</button>
  </WsModal>
  <CostEdit v-if="open && archive" :ledger="ledger" :row="archive.row" :snapshot="snapshot"
    :change="{ mapping:{ tax_code:archive.tax_code, official_short_cat:archive.official_short_cat, tax_rate:archive.tax_rate } }"
    @close="archive = undefined" @refresh="archive = undefined; emit('refresh')" />
  <CostInvoicingModal v-if="open && legacy" :company="company" :pricing-date="ledger.pricing_date" :rows="lines.map(l => l.row)" :snapshot-items="snapshot?.items ?? []" @close="legacy = false" />
</template>
