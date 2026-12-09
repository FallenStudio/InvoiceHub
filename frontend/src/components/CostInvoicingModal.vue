<script setup lang="ts">
import { computed, ref } from "vue";
import { request } from "../api/client";
import {
  costBase,
  exportInvoicingTemplatePost,
  type CostItem,
  type InvoicingFinding,
  type InvoicingTaskPackage,
  type StockInvoicingRow,
} from "../api/costV2";
import type { Company } from "../api/types";
import { errorText } from "../format";
import { toast } from "../toast";
import WsModal from "./WsModal.vue";

interface EditableLine {
  key: string;
  item_name: string;
  spec: string;
  unit: string;
  remaining_quantity: string | null;
  tax_code: string;
  rate_kind: "taxable" | "exempt" | "non_taxable" | "zero_rate";
  quantity: string;
  unit_price: string;
  tax_rate: string;
  discount_amount: string;
  preferential_policy: string;
}

const props = defineProps<{
  company: Company;
  pricingDate: string;
  rows: StockInvoicingRow[];
  snapshotItems: CostItem[];
}>();
const emit = defineEmits<{ close: [] }>();

const itemByKey = computed(() => new Map(props.snapshotItems.map(item => [item.key, item])));

function defaultQty(row: StockInvoicingRow): string {
  if (row.remaining_quantity && !row.remaining_quantity.startsWith("-") && row.remaining_quantity !== "0") {
    return row.remaining_quantity;
  }
  return "1";
}

function defaultUnitPrice(row: StockInvoicingRow, mode: "tax_exclusive" | "tax_inclusive"): string {
  const snap = itemByKey.value.get(row.key);
  if (snap?.v1_reference) {
    const picked = mode === "tax_inclusive" ? snap.v1_reference.gross_unit_price : snap.v1_reference.net_unit_price;
    if (picked) return picked;
  }
  return row.closing_weighted_unit_cost ?? "";
}

const invoiceType = ref<"special" | "ordinary">("special");
const priceMode = ref<"tax_exclusive" | "tax_inclusive">("tax_exclusive");
const serial = ref(`INV${props.pricingDate.replace(/-/g, "")}001`);
const buyerName = ref("");
const buyerTaxId = ref("");
const buyerIsNaturalPerson = ref(false);
const availableCredit = ref("");
const creditBasis = ref<"total_with_tax" | "amount_without_tax">("total_with_tax");
const taxpayerStatus = ref<"general" | "small_scale" | "transfer_registered">(
  props.company.current_taxpayer_type === "small_scale" ? "small_scale" : "general",
);
const remark = ref("");
const specificBusiness = ref("");
const templateMode = ref<"auto" | "batch_issue" | "blue_detail">("auto");

const lines = ref<EditableLine[]>(props.rows.map(row => ({
  key: row.key,
  item_name: row.name,
  spec: row.spec,
  unit: row.unit,
  remaining_quantity: row.remaining_quantity,
  tax_code: "",
  rate_kind: "taxable",
  quantity: defaultQty(row),
  unit_price: defaultUnitPrice(row, "tax_exclusive"),
  tax_rate: row.output_tax_rate_percent || "13",
  discount_amount: "",
  preferential_policy: "",
})));

const checking = ref(false);
const exporting = ref(false);
const error = ref("");
const pkg = ref<InvoicingTaskPackage | null>(null);
const fileInput = ref<HTMLInputElement | null>(null);

const base = computed(() => `${costBase(props.company.id)}/invoicing-package`);

const allFindings = computed<InvoicingFinding[]>(() => {
  if (!pkg.value) return [];
  return [...pkg.value.gate.findings, ...pkg.value.batch_findings];
});

function buildRequestBody(): Record<string, unknown> {
  return {
    pricing_date: props.pricingDate,
    invoice_type: invoiceType.value,
    price_mode: priceMode.value,
    serial: serial.value.trim(),
    buyer_name: buyerName.value.trim(),
    buyer_tax_id: buyerTaxId.value.trim(),
    buyer_is_natural_person: invoiceType.value === "ordinary" ? buyerIsNaturalPerson.value : false,
    available_credit: availableCredit.value.trim() || null,
    credit_basis: creditBasis.value,
    taxpayer_status: taxpayerStatus.value,
    remark: remark.value.trim(),
    specific_business: specificBusiness.value.trim(),
    lines: lines.value.map(line => ({
      key: line.key,
      item_name: line.item_name.trim(),
      spec: line.spec.trim(),
      unit: line.unit.trim(),
      tax_code: line.tax_code.trim(),
      rate_kind: line.rate_kind,
      quantity: line.quantity.trim(),
      unit_price: line.unit_price.trim(),
      tax_rate: line.rate_kind === "taxable" ? line.tax_rate.trim() : "",
      discount_amount: line.discount_amount.trim(),
      preferential_policy: line.preferential_policy.trim(),
    })),
  };
}

function removeLine(idx: number): void {
  if (lines.value.length <= 1) return;
  lines.value.splice(idx, 1);
  pkg.value = null;
}

function onPriceModeChange(): void {
  pkg.value = null;
}

async function runPreview(): Promise<void> {
  if (checking.value) return;
  checking.value = true;
  error.value = "";
  try {
    const result = await request<InvoicingTaskPackage>(`${base.value}/preview`, {
      method: "POST",
      body: buildRequestBody(),
      timeoutMs: 60_000,
    });
    pkg.value = result;
  } catch (cause) {
    pkg.value = null;
    error.value = errorText(cause);
  } finally {
    checking.value = false;
  }
}

async function copyPackageJson(): Promise<void> {
  if (!pkg.value) return;
  const text = JSON.stringify(pkg.value, null, 2);
  try {
    await navigator.clipboard.writeText(text);
    toast("已复制待开票任务包 JSON（含 Skill 指引与合规校验指纹），可直接交付 Agent。");
  } catch {
    error.value = "剪贴板写入受限，请手动复制下方校验结果或使用官方模板导出。";
  }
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

function triggerTemplateUpload(): void {
  fileInput.value?.click();
}

async function onTemplateFileSelected(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (!file || exporting.value) return;
  if (!file.name.toLowerCase().endsWith(".xlsx")) {
    error.value = "请选择从电子税务局下载的 .xlsx 空白官方模板。";
    return;
  }
  exporting.value = true;
  error.value = "";
  try {
    const template_base64 = await readFileAsBase64(file);
    const meta = await exportInvoicingTemplatePost(
      `${base.value}/export-template`,
      { ...buildRequestBody(), template_mode: templateMode.value, template_base64 },
      `etax-invoicing-${props.pricingDate}.xlsx`,
    );
    const verText = meta.version ? `（${meta.version}）` : "";
    toast(`已填充并通过读回校验${verText}，请上传至电子税务局人工核对后开具。`);
  } catch (cause) {
    error.value = errorText(cause);
  } finally {
    exporting.value = false;
  }
}

function severityLabel(sev: InvoicingFinding["severity"]): string {
  if (sev === "block") return "阻断";
  if (sev === "warn") return "预警";
  return "提示";
}

function severityClass(sev: InvoicingFinding["severity"]): string {
  if (sev === "block") return "tag tag--danger";
  if (sev === "warn") return "tag pill-warn";
  return "tag";
}
</script>

<template>
  <WsModal title="开票合规预检、任务包与官方模板填充" :wide="true" @close="!checking && !exporting && emit('close')">
    <div class="inv-modal">
      <p class="banner banner--note" role="status">
        本工具仅执行确定性 <strong>INV-B01–B10</strong> 合规预检、生成交付 Agent 的结构化任务包，或就地填充您从电税下载的空白官方模板（支持 pt:20260401 四表批量开票与 mx;20250501 项目明细导入）；<strong>绝不自动点击「发票开具」或「批量开具」</strong>。
      </p>

      <p v-if="error" class="banner banner--error" role="alert">{{ error }}</p>

      <div class="inv-modal__grid">
        <label class="field">
          发票类型
          <select v-model="invoiceType" aria-label="待开发票类型" @change="pkg = null">
            <option value="special">增值税专用发票</option>
            <option value="ordinary">普通发票</option>
          </select>
        </label>
        <label class="field">
          单价/金额含税口径
          <select v-model="priceMode" aria-label="待开含税口径" @change="onPriceModeChange">
            <option value="tax_exclusive">不含税</option>
            <option value="tax_inclusive">含税</option>
          </select>
        </label>
        <label class="field">
          发票流水号（限 20 字符）
          <input v-model="serial" aria-label="发票流水号" maxlength="20" @input="pkg = null">
        </label>
        <label class="field">
          购买方名称
          <input v-model="buyerName" aria-label="购买方名称" placeholder="填写对方全称" @input="pkg = null">
        </label>
        <label class="field">
          购买方纳税人识别号
          <input v-model="buyerTaxId" aria-label="购买方纳税人识别号" placeholder="专票与企业普票必填" @input="pkg = null">
        </label>
        <label class="field">
          当月可用发票额度（元）
          <input v-model="availableCredit" aria-label="当月可用发票额度" inputmode="decimal" placeholder="例如 50000.00" @input="pkg = null">
        </label>
        <label class="field">
          额度计算口径
          <select v-model="creditBasis" aria-label="额度计算口径" @change="pkg = null">
            <option value="total_with_tax">按价税合计</option>
            <option value="amount_without_tax">按不含税金额</option>
          </select>
        </label>
        <label class="field">
          纳税人身份
          <select v-model="taxpayerStatus" aria-label="纳税人身份" @change="pkg = null">
            <option value="general">增值税一般纳税人</option>
            <option value="small_scale">小规模纳税人</option>
            <option value="transfer_registered">转登记纳税人</option>
          </select>
        </label>
      </div>

      <details class="inv-modal__advanced">
        <summary>可选票头项（备注 / 自然人标识 / 模板模式）</summary>
        <div class="inv-modal__grid">
          <label class="field">
            备注（限 230 字符）
            <input v-model="remark" aria-label="发票备注" maxlength="230" @input="pkg = null">
          </label>
          <label class="field">
            模板路由模式
            <select v-model="templateMode" aria-label="模板路由模式">
              <option value="auto">自动识别官方版本（推荐）</option>
              <option value="batch_issue">批量开票模板（pt:20260401）</option>
              <option value="blue_detail">项目明细导入（mx;20250501）</option>
            </select>
          </label>
          <label v-if="invoiceType === 'ordinary'" class="inv-modal__check">
            <input v-model="buyerIsNaturalPerson" type="checkbox" @change="pkg = null">
            <span>受票方为自然人（非个体工商户）</span>
          </label>
        </div>
      </details>

      <div class="overview-table-wrap inv-modal__table-wrap">
        <table class="grid" aria-label="待开票品目明细">
          <thead>
            <tr>
              <th>品名 · 规格</th>
              <th>19 位税收分类编码</th>
              <th class="num">剩余库存</th>
              <th class="num">拟开数量</th>
              <th class="num">单价</th>
              <th class="num">税率(%)</th>
              <th class="num">折扣(正数)</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(line, idx) in lines" :key="`${line.key}-${idx}`">
              <td>
                <strong>{{ line.item_name }}</strong>
                <br>
                <small class="muted">{{ line.spec || "无规格" }} · {{ line.unit }}</small>
              </td>
              <td>
                <input
                  v-model="line.tax_code"
                  class="inv-modal__code"
                  :aria-label="`税收分类编码 ${idx + 1}`"
                  placeholder="19 位数字编码"
                  maxlength="19"
                  @input="pkg = null"
                >
              </td>
              <td class="num">{{ line.remaining_quantity ?? "待核对" }}</td>
              <td class="num">
                <input
                  v-model="line.quantity"
                  class="num inv-modal__num"
                  :aria-label="`拟开数量 ${idx + 1}`"
                  inputmode="decimal"
                  @input="pkg = null"
                >
              </td>
              <td class="num">
                <input
                  v-model="line.unit_price"
                  class="num inv-modal__num"
                  :aria-label="`拟开单价 ${idx + 1}`"
                  inputmode="decimal"
                  @input="pkg = null"
                >
              </td>
              <td class="num">
                <input
                  v-model="line.tax_rate"
                  class="num inv-modal__rate"
                  :aria-label="`税率 ${idx + 1}`"
                  inputmode="decimal"
                  :disabled="line.rate_kind !== 'taxable'"
                  @input="pkg = null"
                >
              </td>
              <td class="num">
                <input
                  v-model="line.discount_amount"
                  class="num inv-modal__num"
                  :aria-label="`折扣金额 ${idx + 1}`"
                  inputmode="decimal"
                  placeholder="0"
                  @input="pkg = null"
                >
              </td>
              <td>
                <button
                  type="button"
                  class="ghost"
                  :disabled="lines.length <= 1"
                  @click="removeLine(idx)"
                >
                  移除
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div class="actions inv-modal__actions">
        <button type="button" class="primary" :disabled="checking || exporting" :aria-busy="checking" @click="runPreview">
          {{ checking ? "预检中…" : "运行合规预检 & 生成任务包" }}
        </button>
        <button
          v-if="pkg && !pkg.blocked"
          type="button"
          :disabled="exporting"
          @click="copyPackageJson"
        >
          复制 Agent 任务包 JSON
        </button>
        <button
          v-if="pkg && !pkg.blocked"
          type="button"
          class="primary"
          :disabled="exporting"
          :aria-busy="exporting"
          @click="triggerTemplateUpload"
        >
          {{ exporting ? "正在填充校验…" : "选择空白官方模板并填充下载（.xlsx）" }}
        </button>
        <input
          ref="fileInput"
          type="file"
          accept=".xlsx"
          class="sr-only"
          aria-label="选择空白官方开票模板"
          @change="onTemplateFileSelected"
        >
        <button type="button" :disabled="checking || exporting" @click="emit('close')">关闭</button>
      </div>

      <section v-if="pkg" class="inv-modal__result" aria-label="开票合规预检结果">
        <div class="overview-kpis">
          <div class="overview-kpi">
            <span class="overview-kpi__label">预检结论</span>
            <strong class="overview-kpi__value" :class="{ 'inv-modal__danger': pkg.blocked }">
              {{ pkg.blocked ? "已阻断（请修正）" : "通过（可导出/交付）" }}
            </strong>
            <span class="overview-kpi__note">{{ pkg.recommended_channel_reason }}</span>
          </div>
          <div class="overview-kpi">
            <span class="overview-kpi__label">不含税金额</span>
            <strong class="overview-kpi__value">{{ pkg.totals.amount_without_tax }}</strong>
            <span class="overview-kpi__note">税额 {{ pkg.totals.tax }}</span>
          </div>
          <div class="overview-kpi overview-kpi--key">
            <span class="overview-kpi__label">价税合计</span>
            <strong class="overview-kpi__value">{{ pkg.totals.total_with_tax }}</strong>
            <span class="overview-kpi__note">Skill：etax-batch-invoice-template</span>
          </div>
        </div>

        <ul v-if="pkg.stock_warnings.length" class="warnings">
          <li v-for="w in pkg.stock_warnings" :key="w.key">{{ w.message }}</li>
        </ul>

        <div v-if="allFindings.length" class="inv-modal__findings">
          <article v-for="(item, idx) in allFindings" :key="`${item.code}-${idx}`" class="inv-modal__finding">
            <div class="inv-modal__finding-head">
              <span :class="severityClass(item.severity)">{{ severityLabel(item.severity) }}</span>
              <strong>{{ item.code }}</strong>
              <span>{{ item.message }}</span>
              <small v-if="item.line_no" class="muted">（第 {{ item.line_no }} 行）</small>
            </div>
            <details class="inv-modal__explain">
              <summary>查看规则依据（入门 / 实务 / 溯源）</summary>
              <p><strong>入门：</strong>{{ item.explanation.beginner }}</p>
              <p><strong>实务：</strong>{{ item.explanation.intermediate }}</p>
              <p class="muted"><strong>溯源：</strong>{{ item.explanation.reference }}</p>
            </details>
          </article>
        </div>
      </section>
    </div>
  </WsModal>
</template>

<style scoped>
.inv-modal { display: flex; flex-direction: column; gap: 12px; }
.inv-modal__grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 10px; }
.inv-modal__advanced { border: 1px solid var(--line); border-radius: 6px; padding: 8px 12px; }
.inv-modal__advanced summary { cursor: pointer; font-weight: 600; font-size: 13px; }
.inv-modal__advanced .inv-modal__grid { margin-top: 10px; }
.inv-modal__check { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; align-self: end; padding-bottom: 6px; }
.inv-modal__code { width: 168px; font-variant-numeric: tabular-nums; }
.inv-modal__num { width: 84px; }
.inv-modal__rate { width: 62px; }
.inv-modal__actions { flex-wrap: wrap; gap: 8px; }
.inv-modal__result { display: flex; flex-direction: column; gap: 10px; border-top: 1px solid var(--line); padding-top: 12px; }
.inv-modal__danger { color: var(--red); }
.inv-modal__findings { display: flex; flex-direction: column; gap: 8px; }
.inv-modal__finding { border: 1px solid var(--line); border-radius: 6px; padding: 8px 10px; background: var(--surface); }
.inv-modal__finding-head { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; font-size: 13px; }
.inv-modal__explain { margin-top: 6px; font-size: 12px; }
.inv-modal__explain summary { cursor: pointer; color: var(--muted); }
.inv-modal__explain p { margin: 4px 0 0; }
.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0, 0, 0, 0); border: 0; }
</style>
