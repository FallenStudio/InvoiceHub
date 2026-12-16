<script setup lang="ts">
import { computed, reactive, ref } from "vue";
import {
  ETAX_PREFILING_FIELD_LABELS,
  ETAX_PREFILING_FIELD_ORDER,
  ETAX_SNAPSHOT_KINDS,
  ETAX_SNAPSHOT_LABELS,
  ETAX_TAX_LABELS,
  ETAX_TAX_TYPES,
  isSha256Hex,
  isValidMoneyDecimal,
  isValidMonth,
  isValidSignedDecimal,
  parseOfflineSnapshotsJson,
  shortHash,
  type EtaxPostfilingReceipts,
  type EtaxPrefilingForm,
  type EtaxSnapshotKind,
  type EtaxSnapshots,
  type EtaxTaxReceipt,
  type EtaxTaxType,
} from "../../api/etaxReadonly";
import WsModal from "../WsModal.vue";
import { useEtax } from "./useEtax";

const props = defineProps<{ companyName: string }>();
const { state, bindSubject, stageSnapshots, clearDerivedResults } = useEtax();

const bindInput = ref("");
const bindModalOpen = ref(false);
const rebindConfirmed = ref(false);
const localError = ref("");

const importMode = ref<"json" | "prefiling" | "postfiling">("json");
const rawJson = ref("");
const jsonPreviewKinds = ref<EtaxSnapshotKind[]>([]);
const jsonParseError = ref("");

const currentMonth = new Date().toISOString().slice(0, 7);

const prefilingDraft = reactive<Record<string, string>>({
  period: currentMonth,
  tax_type: "vat",
  output_sales: "",
  output_tax: "",
  input_amount: "",
  input_tax: "",
  deductible_tax: "",
  transfer_out: "",
  opening_credit: "",
  closing_credit: "",
  payable: "",
});

interface TaxReceiptRowDraft {
  id: number;
  tax_type: EtaxTaxType;
  declared: string;
  paid: string;
  refunded: string;
  receipt_id: string;
}

interface SocialRowDraft {
  id: number;
  insurance: string;
  unitDue: string;
  personalDue: string;
  total: string;
}

let rowSeed = 1;
const postPeriod = ref(currentMonth);
const taxRows = ref<TaxReceiptRowDraft[]>([
  { id: rowSeed++, tax_type: "vat", declared: "", paid: "", refunded: "", receipt_id: "" },
]);
const socialRows = ref<SocialRowDraft[]>([]);
const financialReceiptsText = ref("");
const incomeCertificatesText = ref("");

const boundFp = computed(() => state.data?.subject_fingerprint ?? null);
const normalizedBindFp = computed(() => bindInput.value.trim());
const bindFpValid = computed(() => isSha256Hex(normalizedBindFp.value));
const isRebinding = computed(() => !!boundFp.value && boundFp.value !== normalizedBindFp.value);
const controlsDisabled = computed(() => state.busy || !!state.locked || state.recoveryRequired);

const abnormalList = computed(() => state.data?.snapshots.abnormal_invoices ?? []);
const unresolvedCount = computed(() => abnormalList.value.filter((item) => !item.resolved).length);

function openBindModal() {
  localError.value = "";
  if (!bindFpValid.value) {
    localError.value = "主体指纹须为 64 位小写十六进制哈希（SHA-256），严禁填写税号、密码或 Cookie 明文。";
    return;
  }
  rebindConfirmed.value = !isRebinding.value;
  bindModalOpen.value = true;
}

async function confirmBind() {
  if (!bindFpValid.value) return;
  if (isRebinding.value && !rebindConfirmed.value) return;
  bindModalOpen.value = false;
  await bindSubject(normalizedBindFp.value);
  if (!state.error) {
    bindInput.value = "";
  }
}

function onActiveFingerprintChange() {
  clearDerivedResults();
}

function onIdentitySwitchChange() {
  if (state.identitySwitched) clearDerivedResults();
}

function syncActiveFingerprint() {
  if (boundFp.value) {
    state.activeFingerprint = boundFp.value;
    state.identitySwitched = false;
    clearDerivedResults();
  }
}

function inspectRawJson() {
  jsonParseError.value = "";
  jsonPreviewKinds.value = [];
  if (!rawJson.value.trim()) return;
  try {
    const parsed = parseOfflineSnapshotsJson(rawJson.value);
    jsonPreviewKinds.value = parsed.kinds;
  } catch (error) {
    jsonParseError.value = error instanceof Error ? error.message : "JSON 格式无效";
  }
}

async function onJsonFileChange(event: Event) {
  const input = event.target as HTMLInputElement | null;
  const file = input?.files?.[0];
  if (!file) return;
  try {
    rawJson.value = await file.text();
    inspectRawJson();
  } catch {
    jsonParseError.value = "无法读取所选本地 JSON 文件。";
  } finally {
    if (input) input.value = "";
  }
}

async function submitJsonSnapshots() {
  localError.value = "";
  jsonParseError.value = "";
  if (!isSha256Hex(state.activeFingerprint.trim())) {
    localError.value = "请先绑定有效的 64 位小写十六进制主体指纹，再暂存快照。";
    return;
  }
  try {
    const parsed = parseOfflineSnapshotsJson(rawJson.value);
    jsonPreviewKinds.value = parsed.kinds;
    await stageSnapshots(parsed.snapshots);
    if (!state.error) {
      rawJson.value = "";
      jsonPreviewKinds.value = [];
    }
  } catch (error) {
    jsonParseError.value = error instanceof Error ? error.message : "快照解析失败";
  }
}

function nullableDecimal(raw: string, allowNegative: boolean, label: string): string | null {
  const value = raw.trim();
  if (!value) return null;
  const ok = allowNegative ? isValidSignedDecimal(value) : isValidMoneyDecimal(value);
  if (!ok) throw new Error(`${label}须为合法十进制金额文本（最多两位小数${allowNegative ? "" : "，非负"}），未知请留空。`);
  return value;
}

async function submitPrefilingForm() {
  localError.value = "";
  if (!isSha256Hex(state.activeFingerprint.trim())) {
    localError.value = "请先绑定有效的 64 位小写十六进制主体指纹。";
    return;
  }
  const period = (prefilingDraft.period ?? "").trim();
  if (!isValidMonth(period)) {
    localError.value = "属期格式须为 YYYY-MM（例如 2026-06）。";
    return;
  }
  try {
    const form: EtaxPrefilingForm = {
      period,
      tax_type: prefilingDraft.tax_type as EtaxTaxType,
      output_sales: nullableDecimal(prefilingDraft.output_sales ?? "", true, "销项销售额"),
      output_tax: nullableDecimal(prefilingDraft.output_tax ?? "", true, "销项税额"),
      input_amount: nullableDecimal(prefilingDraft.input_amount ?? "", true, "进项金额"),
      input_tax: nullableDecimal(prefilingDraft.input_tax ?? "", true, "进项税额"),
      deductible_tax: nullableDecimal(prefilingDraft.deductible_tax ?? "", true, "有效抵扣税额"),
      transfer_out: nullableDecimal(prefilingDraft.transfer_out ?? "", true, "进项税额转出"),
      opening_credit: nullableDecimal(prefilingDraft.opening_credit ?? "", false, "期初留抵税额"),
      closing_credit: nullableDecimal(prefilingDraft.closing_credit ?? "", false, "期末留抵税额"),
      payable: nullableDecimal(prefilingDraft.payable ?? "", true, "应纳税额"),
    };
    const payload: EtaxSnapshots = { prefiling_form: form };
    await stageSnapshots(payload);
  } catch (error) {
    localError.value = error instanceof Error ? error.message : "预填表格式无效";
  }
}

function addTaxRow() {
  const used = new Set(taxRows.value.map((r) => r.tax_type));
  const nextType = ETAX_TAX_TYPES.find((t) => !used.has(t)) ?? "vat";
  taxRows.value.push({ id: rowSeed++, tax_type: nextType, declared: "", paid: "", refunded: "", receipt_id: "" });
}

function removeTaxRow(id: number) {
  taxRows.value = taxRows.value.filter((r) => r.id !== id);
}

function addSocialRow() {
  socialRows.value.push({ id: rowSeed++, insurance: "", unitDue: "", personalDue: "", total: "" });
}

function removeSocialRow(id: number) {
  socialRows.value = socialRows.value.filter((r) => r.id !== id);
}

async function submitPostfilingForm() {
  localError.value = "";
  if (!isSha256Hex(state.activeFingerprint.trim())) {
    localError.value = "请先绑定有效的 64 位小写十六进制主体指纹。";
    return;
  }
  const period = postPeriod.value.trim();
  if (!isValidMonth(period)) {
    localError.value = "回执属期格式须为 YYYY-MM（例如 2026-06）。";
    return;
  }
  try {
    const taxes: Partial<Record<EtaxTaxType, EtaxTaxReceipt>> = {};
    for (const row of taxRows.value) {
      const receiptId = row.receipt_id.trim();
      const declared = nullableDecimal(row.declared, false, `${ETAX_TAX_LABELS[row.tax_type]}已申报税额`);
      const paid = nullableDecimal(row.paid, false, `${ETAX_TAX_LABELS[row.tax_type]}已缴税额`);
      const refunded = nullableDecimal(row.refunded, false, `${ETAX_TAX_LABELS[row.tax_type]}退款金额`);
      if (!receiptId && declared === null && paid === null && refunded === null) continue;
      if (!receiptId) throw new Error(`${ETAX_TAX_LABELS[row.tax_type]}必须填写回执编号。`);
      if (taxes[row.tax_type]) throw new Error(`税种「${ETAX_TAX_LABELS[row.tax_type]}」重复，每个税种仅允许录入一行。`);
      taxes[row.tax_type] = { declared, paid, refunded, receipt_id: receiptId };
    }

    const social = socialRows.value
      .filter((r) => r.insurance.trim() || r.unitDue.trim() || r.personalDue.trim() || r.total.trim())
      .map((r) => {
        const name = r.insurance.trim();
        if (!name) throw new Error("社保行必须填写险种名称。");
        return {
          insurance: name,
          unit: { due: nullableDecimal(r.unitDue, false, `${name}单位应缴`) },
          personal: { due: nullableDecimal(r.personalDue, false, `${name}个人应缴`) },
          total: nullableDecimal(r.total, false, `${name}合计`),
        };
      });

    const financial = financialReceiptsText.value.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
    const incomeCerts = incomeCertificatesText.value.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
    if (!Object.keys(taxes).length && !social.length && !financial.length && !incomeCerts.length) {
      throw new Error("请至少录入一项税种回执、社保明细或财报/企税备查回执。");
    }

    const postfiling: EtaxPostfilingReceipts = {
      period,
      taxes,
      ...(social.length ? { social } : {}),
      financial_receipts: financial,
      income_certificates: incomeCerts,
    };
    await stageSnapshots({ postfiling_receipts: postfiling });
  } catch (error) {
    localError.value = error instanceof Error ? error.message : "回执格式无效";
  }
}

function snapshotPeriod(kind: EtaxSnapshotKind): string {
  const snaps = state.data?.snapshots;
  if (!snaps) return "—";
  if (kind === "abnormal_invoices") {
    const list = snaps.abnormal_invoices;
    if (!list?.length) return "—";
    return [...new Set(list.map((r) => r.period))].join("、");
  }
  const entry = snaps[kind];
  return entry && "period" in entry ? entry.period : "—";
}

function snapshotSummary(kind: EtaxSnapshotKind): string {
  const snaps = state.data?.snapshots;
  if (!snaps || snaps[kind] === undefined) return "尚未暂存";
  switch (kind) {
    case "taxpayer_profile": {
      const p = snaps.taxpayer_profile!;
      const identity = p.taxpayer_type === "general" ? "一般纳税人" : p.taxpayer_type === "small_scale" ? "小规模纳税人" : "身份未提供";
      const parts = [identity];
      if (p.credit_grade) parts.push(`信用 ${p.credit_grade} 级`);
      if (p.filing_window) parts.push(p.filing_window);
      if (p.todos?.length) parts.push(`待办 ${p.todos.length} 项`);
      return parts.join(" · ");
    }
    case "issued_overview": {
      const i = snaps.issued_overview!;
      return `蓝字 ${i.blue.count ?? "未知"} 张（税额 ${i.blue.tax ?? "未知"}） / 红字 ${i.red.count ?? "未知"} 张 / 导出 ${i.exports.length} 份`;
    }
    case "abnormal_invoices": {
      const list = snaps.abnormal_invoices!;
      if (!list.length) return "当前 0 条异常记录";
      const unresolved = list.filter((x) => !x.resolved).length;
      return `共 ${list.length} 条，未解除红灯 ${unresolved} 条`;
    }
    case "deduction_overview": {
      const d = snaps.deduction_overview!;
      return `可勾选税额 ${d.selectable.tax ?? "未知"} / 已确认税额 ${d.confirmed.tax ?? "未知"} / 导出 ${d.exports.length} 份`;
    }
    case "prefiling_form": {
      const f = snaps.prefiling_form!;
      const taxName = ETAX_TAX_LABELS[f.tax_type] ?? f.tax_type;
      return `${taxName} · 销项税 ${f.output_tax ?? "未知"} · 进项税 ${f.input_tax ?? "未知"} · 有效抵扣 ${f.deductible_tax ?? "未知"}`;
    }
    case "postfiling_receipts": {
      const r = snaps.postfiling_receipts!;
      const taxCount = Object.keys(r.taxes ?? {}).length;
      const socialCount = r.social?.length ?? 0;
      return `税种回执 ${taxCount} 项 · 社保险种 ${socialCount} 行 · 财报/企税备查 ${(r.financial_receipts?.length ?? 0) + (r.income_certificates?.length ?? 0)} 项`;
    }
    case "credit_quota": {
      const q = snaps.credit_quota!;
      return `可用额度 ${q.available ?? "未知"} / 授信总额度 ${q.total ?? "未知"}`;
    }
  }
}
</script>

<template>
  <div class="etax-section">
    <p v-if="localError" role="alert" class="overview-notice overview-notice--warn">{{ localError }}</p>

    <article class="settings-card">
      <div class="settings-card__head settings-card__head--split">
        <div>
          <h4>主体指纹绑定与身份切换熔断</h4>
          <p>仅绑定 64 位非明文主体指纹（SHA-256），绝不传输或保存账号、密码、Cookie、验证码或税号明文。</p>
        </div>
        <span class="tag" :class="boundFp ? 'pill-ok' : 'pill-warn'">
          {{ boundFp ? `已绑定 · 版本 ${state.data?.revision ?? 0}` : "未绑定主体" }}
        </span>
      </div>

      <div class="etax-bind-summary">
        <div>
          <span class="muted">当前公司已绑定指纹</span>
          <div class="etax-mono">{{ boundFp ?? "尚未绑定（首次绑定将创建公司级电税暂存文件）" }}</div>
        </div>
      </div>

      <div class="etax-fields">
        <label>
          新主体指纹（64 位小写十六进制）
          <input
            v-model="bindInput"
            type="text"
            maxlength="64"
            autocomplete="off"
            spellcheck="false"
            placeholder="例如 64 位小写 hex（a-f / 0-9）"
            :disabled="controlsDisabled"
          />
          <small v-if="normalizedBindFp && !bindFpValid" class="blocked">
            须为 64 位小写十六进制哈希（当前 {{ normalizedBindFp.length }} 位），严禁填写税号或明文。
          </small>
        </label>
        <div class="etax-actions">
          <button
            type="button"
            class="primary"
            :disabled="controlsDisabled || !bindFpValid"
            @click="openBindModal"
          >
            {{ boundFp ? "更换绑定主体…" : "绑定主体指纹…" }}
          </button>
        </div>
      </div>

      <div class="etax-divider" />

      <div class="etax-fields">
        <label>
          本次核对提交的主体指纹
          <input
            v-model="state.activeFingerprint"
            type="text"
            maxlength="64"
            autocomplete="off"
            spellcheck="false"
            placeholder="与已绑定指纹一致；不一致将被后端 409 熔断"
            :disabled="controlsDisabled"
            @input="onActiveFingerprintChange"
          />
        </label>
        <div class="etax-actions">
          <button
            type="button"
            class="ghost"
            :disabled="controlsDisabled || !boundFp || state.activeFingerprint === boundFp"
            @click="syncActiveFingerprint"
          >
            恢复为已绑定指纹
          </button>
        </div>
      </div>

      <label class="etax-inline-check">
        <input
          v-model="state.identitySwitched"
          type="checkbox"
          :disabled="controlsDisabled"
          @change="onIdentitySwitchChange"
        />
        <span>浏览器已弹出“您的身份已切换”提示（开启后将向后端提交身份切换标志，立即触发 409 熔断保护）</span>
      </label>
    </article>

    <article class="settings-card">
      <div class="settings-card__head settings-card__head--split">
        <div>
          <h4>已暂存七类只读快照（本公司隔离）</h4>
          <p>按种类增量暂存；更换主体指纹会自动清空旧快照，避免跨公司混数。</p>
        </div>
        <span class="tag">{{ Object.keys(state.data?.snapshots ?? {}).length }} / 7 类已暂存</span>
      </div>

      <div class="overview-table-wrap">
        <table class="grid" aria-label="七类电税只读快照状态">
          <thead>
            <tr>
              <th>快照类别</th>
              <th>状态</th>
              <th>属期</th>
              <th>最新暂存摘要（后端原值）</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="kind in ETAX_SNAPSHOT_KINDS" :key="kind">
              <td><strong>{{ ETAX_SNAPSHOT_LABELS[kind] }}</strong></td>
              <td>
                <span class="tag" :class="state.data?.snapshots[kind] !== undefined ? 'pill-ok' : ''">
                  {{ state.data?.snapshots[kind] !== undefined ? "已暂存" : "未暂存" }}
                </span>
              </td>
              <td>{{ snapshotPeriod(kind) }}</td>
              <td class="etax-wrap-cell">{{ snapshotSummary(kind) }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-if="abnormalList.length" class="etax-subsection">
        <div class="settings-card__head settings-card__head--split">
          <h5>异常凭证红灯清单</h5>
          <span class="tag" :class="unresolvedCount ? 'tag--danger' : 'pill-ok'">
            {{ unresolvedCount ? `未解除红灯 ${unresolvedCount} 条 · 阻断抵扣` : "全部已显式解除" }}
          </span>
        </div>
        <p class="overview-notice overview-notice--warn">
          省略异常凭证或仅上传空清单不会解除红灯；仅当电子税务局正式核实解除后，通过新快照对该发票显式传入已解除标记（resolved 为 true）才可解除。
        </p>
        <div class="overview-table-wrap">
          <table class="grid" aria-label="暂存异常凭证清单">
            <thead>
              <tr>
                <th>发票号码</th>
                <th>属期</th>
                <th>开票日期</th>
                <th class="num">金额</th>
                <th class="num">税额</th>
                <th>风险原因</th>
                <th>状态</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="flag in abnormalList" :key="flag.invoice_number">
                <td class="etax-mono">{{ flag.invoice_number }}</td>
                <td>{{ flag.period }}</td>
                <td>{{ flag.invoice_date }}</td>
                <td class="num">{{ flag.amount ?? "未知" }}</td>
                <td class="num">{{ flag.tax ?? "未知" }}</td>
                <td class="etax-wrap-cell">{{ flag.reason }}</td>
                <td>
                  <span class="tag" :class="flag.resolved ? 'pill-ok' : 'tag--danger'">
                    {{ flag.resolved ? "已显式解除" : "未解除 · 阻断抵扣" }}
                  </span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </article>

    <article class="settings-card">
      <div class="settings-card__head settings-card__head--split">
        <div>
          <h4>导入或录入离线只读快照</h4>
          <p>纯本地提交至本公司暂存文件，不访问外部网络；所有金额、税额与数量均保持十进制文本字符串，未知填 null 或留空。</p>
        </div>
        <div class="period-segment" role="group" aria-label="快照录入方式">
          <button type="button" :aria-pressed="importMode === 'json'" @click="importMode = 'json'">离线 JSON 导入</button>
          <button type="button" :aria-pressed="importMode === 'prefiling'" @click="importMode = 'prefiling'">预填表录入</button>
          <button type="button" :aria-pressed="importMode === 'postfiling'" @click="importMode = 'postfiling'">回执与社保录入</button>
        </div>
      </div>

      <div v-if="importMode === 'json'" class="etax-form-stack">
        <div class="etax-actions">
          <label class="etax-file-btn">
            <span>从本地选择离线快照 JSON 文件</span>
            <input type="file" accept=".json,application/json" :disabled="controlsDisabled" @change="onJsonFileChange" />
          </label>
          <span class="muted">支持直接传七类快照对象或含 snapshots 键的包装对象；上限 2 MiB，拒绝重复键与非字符串数值。</span>
        </div>

        <label class="etax-field-block">
          <span>离线只读快照 JSON</span>
          <textarea
            v-model="rawJson"
            aria-label="离线只读快照 JSON"
            rows="6"
            spellcheck="false"
            placeholder="粘贴离线只读快照 JSON，例如含 prefiling_form / abnormal_invoices / postfiling_receipts 等字段"
            :disabled="controlsDisabled"
            @input="inspectRawJson"
          />
        </label>

        <p v-if="jsonParseError" role="alert" class="overview-notice overview-notice--warn">{{ jsonParseError }}</p>
        <p v-else-if="jsonPreviewKinds.length" class="overview-notice">
          本地结构预检通过，待暂存类别（{{ jsonPreviewKinds.length }} 类）：
          {{ jsonPreviewKinds.map((k) => ETAX_SNAPSHOT_LABELS[k]).join("、") }}
        </p>

        <div class="etax-actions">
          <button
            type="button"
            class="primary"
            :disabled="controlsDisabled || !rawJson.trim() || !!jsonParseError"
            @click="submitJsonSnapshots"
          >
            暂存离线快照
          </button>
          <button
            type="button"
            class="ghost"
            :disabled="controlsDisabled || !rawJson"
            @click="rawJson = ''; jsonPreviewKinds = []; jsonParseError = ''"
          >
            清空输入
          </button>
        </div>
      </div>

      <div v-else-if="importMode === 'prefiling'" class="etax-form-stack">
        <p class="muted">录入从电子税务局预填草稿页抄录的只读栏次；任何未显示的栏次请保持留空（后端记为空值），严禁填 0 冒充未知。</p>
        <div class="etax-fields">
          <label>
            属期（YYYY-MM）
            <input v-model="prefilingDraft.period" type="month" :disabled="controlsDisabled" />
          </label>
          <label>
            税种
            <select v-model="prefilingDraft.tax_type" :disabled="controlsDisabled">
              <option v-for="t in ETAX_TAX_TYPES" :key="t" :value="t">{{ ETAX_TAX_LABELS[t] }}</option>
            </select>
          </label>
          <label v-for="field in ETAX_PREFILING_FIELD_ORDER" :key="field">
            {{ ETAX_PREFILING_FIELD_LABELS[field] }}
            <input
              v-model="prefilingDraft[field]"
              type="text"
              inputmode="decimal"
              placeholder="留空表示未知"
              :disabled="controlsDisabled"
            />
          </label>
        </div>
        <div class="etax-actions">
          <button type="button" class="primary" :disabled="controlsDisabled" @click="submitPrefilingForm">
            暂存申报表预填快照
          </button>
        </div>
      </div>

      <div v-else class="etax-form-stack">
        <p class="muted">录入申报完成后的税种回执与社保应缴明细；退款仅暂存备查，不自动冲减已缴税额。</p>
        <div class="etax-fields">
          <label>
            回执属期（YYYY-MM）
            <input v-model="postPeriod" type="month" :disabled="controlsDisabled" />
          </label>
        </div>

        <div class="etax-subsection">
          <div class="settings-card__head settings-card__head--split">
            <h5>税种申报与缴退回执</h5>
            <button type="button" class="ghost" :disabled="controlsDisabled || taxRows.length >= ETAX_TAX_TYPES.length" @click="addTaxRow">
              + 新增税种行
            </button>
          </div>
          <div v-for="row in taxRows" :key="row.id" class="etax-row-card">
            <div class="etax-fields">
              <label>
                税种
                <select v-model="row.tax_type" :disabled="controlsDisabled">
                  <option v-for="t in ETAX_TAX_TYPES" :key="t" :value="t">{{ ETAX_TAX_LABELS[t] }}</option>
                </select>
              </label>
              <label>
                已申报税额
                <input v-model="row.declared" type="text" inputmode="decimal" placeholder="留空表示未知" :disabled="controlsDisabled" />
              </label>
              <label>
                已缴税额
                <input v-model="row.paid" type="text" inputmode="decimal" placeholder="留空表示未知" :disabled="controlsDisabled" />
              </label>
              <label>
                退款金额（仅备查）
                <input v-model="row.refunded" type="text" inputmode="decimal" placeholder="留空表示无" :disabled="controlsDisabled" />
              </label>
              <label>
                回执编号
                <input v-model="row.receipt_id" type="text" placeholder="例如 R202606001" :disabled="controlsDisabled" />
              </label>
              <div class="etax-actions">
                <button type="button" class="ghost" :disabled="controlsDisabled" @click="removeTaxRow(row.id)">移除</button>
              </div>
            </div>
          </div>
        </div>

        <div class="etax-subsection">
          <div class="settings-card__head settings-card__head--split">
            <h5>社保应缴明细（可选）</h5>
            <button type="button" class="ghost" :disabled="controlsDisabled" @click="addSocialRow">+ 新增险种行</button>
          </div>
          <p v-if="!socialRows.length" class="muted">未添加社保行时，回写仅处理税种回执；若添加社保行，单位与个人应缴费额须均填写完整。</p>
          <div v-for="row in socialRows" :key="row.id" class="etax-row-card">
            <div class="etax-fields">
              <label>
                险种名称
                <input v-model="row.insurance" type="text" placeholder="例如 养老保险" :disabled="controlsDisabled" />
              </label>
              <label>
                单位应缴
                <input v-model="row.unitDue" type="text" inputmode="decimal" placeholder="必填非负金额" :disabled="controlsDisabled" />
              </label>
              <label>
                个人应缴
                <input v-model="row.personalDue" type="text" inputmode="decimal" placeholder="必填非负金额" :disabled="controlsDisabled" />
              </label>
              <label>
                合计（可选校验）
                <input v-model="row.total" type="text" inputmode="decimal" placeholder="留空或等于单位+个人" :disabled="controlsDisabled" />
              </label>
              <div class="etax-actions">
                <button type="button" class="ghost" :disabled="controlsDisabled" @click="removeSocialRow(row.id)">移除</button>
              </div>
            </div>
          </div>
        </div>

        <div class="etax-fields">
          <label>
            财务报表申报回执（每行一项，仅备查）
            <textarea v-model="financialReceiptsText" rows="2" placeholder="可选，每行一条回执说明" :disabled="controlsDisabled" />
          </label>
          <label>
            企税计税凭证编号（每行一项，仅备查）
            <textarea v-model="incomeCertificatesText" rows="2" placeholder="可选，每行一条凭证编号" :disabled="controlsDisabled" />
          </label>
        </div>

        <div class="etax-actions">
          <button type="button" class="primary" :disabled="controlsDisabled" @click="submitPostfilingForm">
            暂存申报后回执快照
          </button>
        </div>
      </div>
    </article>

    <WsModal
      v-if="bindModalOpen"
      :title="isRebinding ? '确认更换本公司电税主体指纹' : '确认绑定本公司电税主体指纹'"
      @close="bindModalOpen = false"
    >
      <div class="etax-modal-body">
        <p>目标公司：<strong>{{ props.companyName }}</strong>（当前暂存版本 {{ state.data?.revision ?? 0 }}）</p>
        <div v-if="boundFp" class="etax-kv-pair">
          <span class="muted">原绑定指纹</span>
          <span class="etax-mono">{{ shortHash(boundFp, 16, 12) }}</span>
        </div>
        <div class="etax-kv-pair">
          <span class="muted">拟绑定指纹</span>
          <span class="etax-mono">{{ normalizedBindFp }}</span>
        </div>
        <p v-if="isRebinding" class="overview-notice overview-notice--warn">
          更换主体指纹后，后端将立即清空本公司现有的全部 7 类电税暂存快照（不会删除源发票、税费记录或已回写的申报数据），以防止跨主体混数。
        </p>
        <label v-if="isRebinding" class="etax-inline-check">
          <input v-model="rebindConfirmed" type="checkbox" />
          <span>我已确认新指纹归属本公司，并同意清空旧主体暂存快照</span>
        </label>
        <div class="etax-actions">
          <button type="button" class="ghost" @click="bindModalOpen = false">取消</button>
          <button
            type="button"
            class="primary"
            :disabled="controlsDisabled || (isRebinding && !rebindConfirmed)"
            @click="confirmBind"
          >
            确认绑定主体
          </button>
        </div>
      </div>
    </WsModal>
  </div>
</template>
