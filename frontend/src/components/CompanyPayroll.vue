<script setup lang="ts">
import { companySourceKey } from "../stores/companies";
import { computed, reactive, ref, watch } from "vue";
import { ApiError, request } from "../api/client";
import type { Company } from "../api/types";
import { errorText, money } from "../format";
import CompanySalary from "./CompanySalary.vue";
import WsModal from "./WsModal.vue";

interface PayrollTemplatePreview {
  ok: boolean;
  company_id: string;
  relative_path: string;
  action: "create" | "exists";
  tax_file: boolean;
  tax_revision: string | null;
  salary_months: string[];
  social_months: string[];
  preview_hash: string;
}

// 工资社保 (WS-05 stage 3), laid out like the tax bureau's 社保费应缴明细. The backend parses the
// company's 工资社保 folder (Excel / text PDF; images are listed, not read) and computes every check;
// nothing is written until a month is confirmed into 申报数据.json, which the voucher draft accrues from.
interface Side { count: number | null; wage: string | null; base: string | null; rate: string | null; due: string | null }
interface Check { code: string; ok: boolean; message: string }
interface PayrollRow { insurance: string; total: string | null; unit: Side; personal: Side; checks: Check[] }
interface PayrollMonth { saved_only?: boolean; month: string; source: string; rows: PayrollRow[]; unit_total: string; personal_total: string; total: string; checks_ok: boolean }
interface PayrollPayload {
  folder: string; folder_present: boolean; tax_file: boolean; tax_revision: string | null; people_masked: boolean;
  files: { file: string; kind: string; status: string; message: string }[];
  months: PayrollMonth[];
  confirmed: Record<string, { 单位部分: string | null; 个人部分: string | null; 来源: string }>;
  people: { name: string; id_number: string; base: string | null; month: string | null }[];
}
type Field = "count" | "wage" | "base" | "rate" | "due";

const props = defineProps<{ company: Company; month?: string }>();
const FIELDS: { key: Field; label: string }[] = [
  { key: "count", label: "缴费人数" }, { key: "wage", label: "缴费工资" }, { key: "base", label: "缴费基数" },
  { key: "rate", label: "费率" }, { key: "due", label: "应缴费额（元）" },
];
const INSURANCES = ["城镇职工基本养老保险", "失业保险", "工伤保险", "职工基本医疗保险", "大额医疗费用补助"];
const base = computed(() => `/api/v1/companies/${encodeURIComponent(props.company.id)}/payroll`);
const payload = ref<PayrollPayload | null>(null);
const error = ref("");
const notice = ref("");
const loading = ref(false);
const saving = ref(false);
const reveal = ref(false);
const regenMonths = ref<string[]>([]);
// BK-02 independent payroll template preview & confirm state
const tplPreview = ref<PayrollTemplatePreview | null>(null);
const tplLoading = ref(false);
const tplConfirming = ref(false);
const tplError = ref("");
const isRemoteReadonly = computed(() =>
  Boolean(props.company.bound_source_roles?.includes("payroll_social_dir")
    || props.company.subdirs?.some((d) => d.key === "payroll_social_dir" && d.source_kind === "server_source")),
);

async function openTemplatePreview(): Promise<void> {
  if (tplLoading.value || isRemoteReadonly.value) return;
  tplLoading.value = true;
  tplError.value = "";
  try {
    tplPreview.value = await request<PayrollTemplatePreview>(
      `/api/v1/companies/${encodeURIComponent(props.company.id)}/payroll-template/preview`,
    );
  } catch (cause) {
    error.value = errorText(cause);
  } finally {
    tplLoading.value = false;
  }
}

async function confirmTemplateInit(): Promise<void> {
  if (!tplPreview.value || tplConfirming.value) return;
  tplConfirming.value = true;
  tplError.value = "";
  try {
    const res = await request<{ ok: boolean; created: boolean; tax_revision: string | null }>(
      `/api/v1/companies/${encodeURIComponent(props.company.id)}/payroll-template/initialize`,
      { method: "POST", body: { preview_hash: tplPreview.value.preview_hash, confirm: true } },
    );
    tplPreview.value = null;
    notice.value = res.created
      ? "已独立初始化 申报数据.json（未生成凭证草稿）。现在可直接确认工资与社保。"
      : "申报数据.json 已存在，已保留原文件内容。";
    await load();
  } catch (cause) {
    if (cause instanceof ApiError && cause.code === "PAYROLL_TEMPLATE_STALE") {
      tplError.value = "目录或文件状态已变化，请关闭后重新预览。";
    } else {
      tplError.value = errorText(cause);
    }
  } finally {
    tplConfirming.value = false;
  }
}

function noteAffectedMonths(months: string[]): void {
  const merged = new Set([...regenMonths.value, ...months.filter(Boolean)]);
  regenMonths.value = [...merged].sort();
}

function openVoucherDrafts(): void {
  window.dispatchEvent(new CustomEvent("workspace:navigate", { detail: { path: "/bookkeeping" } }));
}
// Hand entry for a month without a readable file, in the same layout.
const manual = ref<{ month: string; rows: { insurance: string; unit: Record<Field, string>; personal: Record<Field, string> }[] } | null>(null);

const blank = (): Record<Field, string> => ({ count: "", wage: "", base: "", rate: "", due: "" });
const cell = (value: string | number | null) => (value === null || value === "" ? "--" : typeof value === "number" ? String(value) : value);
const amount = (value: string | null) => (value === null ? "--" : money(value));

let loadGeneration = 0;
async function load(): Promise<void> {
  const mine = ++loadGeneration;
  loading.value = true;
  error.value = "";
  try {
    const next = await request<PayrollPayload>(`${base.value}${reveal.value ? "?reveal=true" : ""}`, { timeoutMs: 60_000 });
    if (mine !== loadGeneration) return;
    payload.value = next;
  } catch (cause) {
    if (mine === loadGeneration) error.value = errorText(cause);
  } finally {
    if (mine === loadGeneration) loading.value = false;
  }
}

async function save(months: Record<string, unknown>, done: string): Promise<void> {
  if (!payload.value) return;
  saving.value = true;
  error.value = "";
  notice.value = "";
  try {
    await request(base.value, { method: "PUT", body: { revision: payload.value.tax_revision, months } });
    notice.value = done;
    manual.value = null;
    await load();
  } catch (cause) {
    if (cause instanceof ApiError && cause.code === "PAYROLL_CONFLICT") {
      await load();
      error.value = "申报数据.json 已在别处修改，已刷新，请重新确认。";
    } else {
      error.value = errorText(cause);
    }
  } finally {
    saving.value = false;
  }
}

function confirmationStatus(month: string) {
  const row = payload.value?.months.find(item => item.month === month);
  const saved = payload.value?.confirmed[month];
  if (!row || !saved) return "仅汇总 · 暂无险种明细";
  if (!row.checks_ok || Number(row.unit_total) !== Number(saved.单位部分) ||
      Number(row.personal_total) !== Number(saved.个人部分) || row.source !== saved.来源)
    return "来源或金额待复核，保留原确认值";
  return row.saved_only ? "历史明细 · 未找到当期原件" : "明细金额相符";
}
function confirmMonth(item: PayrollMonth): Promise<void> {
  return save({ [item.month]: { rows: item.rows, source: item.source } },
    `已确认 ${item.month} 社保：单位 ${money(item.unit_total)}、个人 ${money(item.personal_total)}，写入 申报数据.json；重新生成草稿后计提。`)
    .then(() => { if (!error.value) noteAffectedMonths([item.month]); });
}

function removeMonth(month: string): Promise<void> {
  return save({ [month]: null }, `已取消 ${month} 的社保确认；重新生成草稿后不再计提。`)
    .then(() => { if (!error.value) noteAffectedMonths([month]); });
}

function startManual(): void {
  manual.value = { month: props.month ?? "", rows: INSURANCES.map((insurance) => ({ insurance, unit: blank(), personal: blank() })) };
}

function saveManual(): Promise<void> {
  const entry = manual.value!;
  const rows = entry.rows
    .filter((row) => row.unit.due || row.personal.due)
    .map((row) => ({ insurance: row.insurance, total: null, unit: { ...row.unit }, personal: { ...row.personal } }));
  return save({ [entry.month]: { rows, source: "手工录入" } }, `已录入并确认 ${entry.month} 社保，写入 申报数据.json。`)
    .then(() => { if (!error.value) noteAffectedMonths([entry.month]); });
}

watch(reveal, () => void load());
watch(() => companySourceKey(props.company, ["payroll_social_dir"]), (_value, previous) => {
  payload.value = null;
  tplPreview.value = null;
  tplError.value = "";
  if (previous === undefined || JSON.parse(previous)[0] !== props.company.id) {
    manual.value = null;
    regenMonths.value = [];
  }
  void load();
}, { immediate: true });
</script>

<template>
  <section aria-label="工资社保">
    <CompanySalary :company="company" :month="month" :tax-revision="payload?.tax_revision" @saved="load" @affected-month="noteAffectedMonths([$event])" @init-template="openTemplatePreview" />
    <div v-if="regenMonths.length" class="overview-notice overview-notice--warn" role="status">
      <span>工资或社保已更新（涉及所属期：<strong>{{ regenMonths.join("、") }}</strong>），请到「凭证草稿」重新生成或复核对应月份草稿使计提生效。</span>
      <button type="button" class="primary" @click="openVoucherDrafts">前往凭证草稿 →</button>
    </div>
    <div class="toolbar">
      <button type="button" :disabled="loading" :aria-busy="loading" @click="load">{{ loading ? "读取中…" : "重新读取" }}</button>
      <button type="button" :disabled="!payload?.tax_file || !!manual" @click="startManual">手工录入一个月…</button>
      <label v-if="payload?.people.length" class="nowrap"><input v-model="reveal" type="checkbox"> 显示完整姓名与证件号</label>
    </div>
    <p v-if="error" class="banner banner--error" role="alert">{{ error }}</p>
    <p v-if="notice" class="banner banner--ok" role="status">{{ notice }}</p>
    <template v-if="payload">
      <p class="banner banner--note">
        读取公司资料夹 {{ payload.folder || "工资社保" }}/ 里电子税务局导出的“社保费应缴明细”（Excel 或有文字层的 PDF）。确认后写入 申报数据.json，
        凭证草稿据此计提：借 管理费用（单位部分）、借 应付职工薪酬—工资（个人部分），贷 应付社会保险费。
      </p>
      <p v-if="!payload.folder_present" class="muted">没有找到工资社保子目录，可以手工录入。</p>
      <div v-if="!payload.tax_file" class="overview-notice overview-notice--warn" role="status">
        <span>尚未建立 申报数据.json 模板。{{ isRemoteReadonly ? "当前目录为只读服务器来源，不支持初始化。" : "可直接独立初始化空白模板，无需先生成凭证草稿。" }}</span>
        <button v-if="!isRemoteReadonly" type="button" class="primary" :disabled="tplLoading" :aria-busy="tplLoading" @click="openTemplatePreview">
          {{ tplLoading ? "预览中…" : "初始化申报数据模板…" }}
        </button>
      </div>
      <WsModal
        v-if="tplPreview"
        title="初始化工资社保模板（申报数据.json）"
        subtitle="仅在缺失时创建空白模板，绝不覆盖已有记录，也不会生成凭证草稿。"
        :closable="!tplConfirming"
        @close="tplPreview = null"
      >
        <p><strong>写入位置：</strong>{{ tplPreview.relative_path }}</p>
        <p><strong>操作：</strong>{{ tplPreview.action === "create" ? "新建缺失模板" : "文件已存在（保留原字节，不覆盖）" }}</p>
        <p class="muted">
          已有工资月份：{{ tplPreview.salary_months.length ? tplPreview.salary_months.join("、") : "暂无" }} ·
          已有社保月份：{{ tplPreview.social_months.length ? tplPreview.social_months.join("、") : "暂无" }}
        </p>
        <p v-if="tplError" class="banner banner--error" role="alert">{{ tplError }}</p>
        <div class="actions">
          <button type="button" :disabled="tplConfirming" @click="tplPreview = null">取消</button>
          <button type="button" class="primary" :disabled="tplConfirming" :aria-busy="tplConfirming" @click="confirmTemplateInit">
            {{ tplConfirming ? "初始化中…" : tplPreview.action === "create" ? "确认初始化模板" : "确认并同步状态" }}
          </button>
        </div>
      </WsModal>
      <ul v-if="payload.files.some((file) => file.status !== 'parsed')" class="warnings warnings--compact">
        <li v-for="file in payload.files.filter((item) => item.status !== 'parsed')" :key="file.file">{{ file.file }}：{{ file.message || "不是社保明细文件，已跳过" }}</li>
      </ul>

      <div v-if="Object.keys(payload.confirmed).length" class="overview-table-wrap">
        <table class="grid" aria-label="社保已确认汇总">
          <thead><tr><th>所属期</th><th>单位部分</th><th>个人部分</th><th>确认来源</th><th>明细核对</th><th></th></tr></thead>
          <tbody><tr v-for="m in Object.keys(payload.confirmed).sort().reverse()" :key="m" :class="{ 'payroll-current': m === month }">
            <td>{{ m }} · 已确认</td><td>{{ amount(payload.confirmed[m]!.单位部分) }}</td>
            <td>{{ amount(payload.confirmed[m]!.个人部分) }}</td><td>{{ payload.confirmed[m]!.来源 || '未记录' }}</td>
            <td>{{ confirmationStatus(m) }}</td>
            <td><button v-if="!payload.months.some(item => item.month === m)" type="button" :disabled="saving" @click="removeMonth(m)">取消确认</button></td>
          </tr></tbody>
        </table>
        <small>确认金额用于计提，付款请另核银行流水。</small>
      </div>
      <article v-for="item in payload.months" :key="item.month" class="panel" :class="{ 'payroll-current': item.month === month }" :aria-current="item.month === month ? 'date' : undefined" :aria-label="`${item.month} 社保费应缴明细`">
        <header class="voucher__head">
          <strong>{{ item.month }} 社保费应缴明细</strong><span v-if="item.month === month" class="tag tag--accent">当前所属期</span>
          <span class="muted">来源：{{ item.source }}</span>
          <span :class="item.checks_ok ? 'muted' : 'check--failed'">单位 {{ money(item.unit_total) }} · 个人 {{ money(item.personal_total) }} · 合计 {{ money(item.total) }}</span>
          <span v-if="payload.confirmed[item.month]" class="tag tag--accent">{{ confirmationStatus(item.month) }}</span>
        </header>
        <div class="payroll__scroll">
          <table class="grid payroll">
            <thead>
              <tr>
                <th rowspan="2">费款所属期</th><th rowspan="2">险种</th><th rowspan="2" class="num">应缴费额合计</th>
                <th colspan="5" class="payroll__group">单位部分</th><th colspan="5" class="payroll__group">个人部分</th>
              </tr>
              <tr>
                <th v-for="field in FIELDS" :key="`u-${field.key}`" class="num">{{ field.label }}</th>
                <th v-for="field in FIELDS" :key="`p-${field.key}`" class="num">{{ field.label }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in item.rows" :key="row.insurance" :class="{ 'row--failed': row.checks.some((check) => !check.ok) }">
                <td>{{ item.month }}</td>
                <td>{{ row.insurance }}</td>
                <td class="num">{{ amount(row.total) }}</td>
                <td v-for="field in FIELDS" :key="`u-${field.key}`" class="num">{{ field.key === "due" || field.key === "wage" || field.key === "base" ? amount(row.unit[field.key] as string | null) : cell(row.unit[field.key]) }}</td>
                <td v-for="field in FIELDS" :key="`p-${field.key}`" class="num">{{ field.key === "due" || field.key === "wage" || field.key === "base" ? amount(row.personal[field.key] as string | null) : cell(row.personal[field.key]) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <details class="checks" :class="{ 'checks--failed': !item.checks_ok }" :open="!item.checks_ok">
          <summary>{{ item.checks_ok ? "核对全部成立" : "核对不成立" }}</summary>
          <ul><li v-for="check in item.rows.flatMap((row) => row.checks)" :key="check.message" :class="{ 'check--failed': !check.ok }">{{ check.ok ? "✓" : "✗" }} {{ check.message }}</li></ul>
        </details>
        <div class="toolbar">
          <button type="button" class="primary" :disabled="saving || !payload.tax_file" @click="confirmMonth(item)">
            {{ payload.confirmed[item.month] ? "重新确认" : "确认写入申报数据" }}
          </button>
          <button v-if="payload.confirmed[item.month]" type="button" :disabled="saving" @click="removeMonth(item.month)">取消确认</button>
          <span v-if="!item.checks_ok" class="check--failed">核对不成立时请先核对原表；确认后按表中应缴费额计提。</span>
        </div>
      </article>
      <p v-if="!payload.months.length && !Object.keys(payload.confirmed).length && !manual" class="muted">还没有可显示的社保明细。</p>

      <section v-if="payload.people.length" class="panel" aria-label="人员明细">
        <h3>人员明细 <span class="muted">{{ payload.people_masked ? "（已脱敏）" : "（完整信息，仅本机显示）" }}</span></h3>
        <table class="grid">
          <thead><tr><th>姓名</th><th>证件号码</th><th class="num">缴费基数</th><th>所属期</th></tr></thead>
          <tbody><tr v-for="(person, index) in payload.people" :key="index"><td>{{ person.name }}</td><td>{{ person.id_number }}</td><td class="num">{{ amount(person.base) }}</td><td>{{ person.month || "—" }}</td></tr></tbody>
        </table>
      </section>

      <section v-if="manual" class="panel" aria-label="手工录入社保">
        <div class="toolbar"><label class="nowrap">费款所属期 <input v-model="manual.month" type="month" aria-label="费款所属期"></label></div>
        <div class="payroll__scroll">
          <table class="grid payroll">
            <thead>
              <tr><th rowspan="2">险种</th><th colspan="5" class="payroll__group">单位部分</th><th colspan="5" class="payroll__group">个人部分</th></tr>
              <tr><th v-for="field in FIELDS" :key="`mu-${field.key}`">{{ field.label }}</th><th v-for="field in FIELDS" :key="`mp-${field.key}`">{{ field.label }}</th></tr>
            </thead>
            <tbody>
              <tr v-for="row in manual.rows" :key="row.insurance">
                <td>{{ row.insurance }}</td>
                <td v-for="field in FIELDS" :key="`mu-${field.key}`"><input v-model="row.unit[field.key]" class="payroll__input" :aria-label="`${row.insurance} 单位${field.label}`"></td>
                <td v-for="field in FIELDS" :key="`mp-${field.key}`"><input v-model="row.personal[field.key]" class="payroll__input" :aria-label="`${row.insurance} 个人${field.label}`"></td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="toolbar">
          <button type="button" class="primary" :disabled="saving || !manual.month || !manual.rows.some((row) => row.unit.due || row.personal.due)" @click="saveManual">保存并确认</button>
          <button type="button" :disabled="saving" @click="manual = null">取消</button>
          <span class="muted">费率可写 16% 或 0.16；没有的项留空。</span>
        </div>
      </section>
    </template>
  </section>
</template>

<style scoped>
.payroll-current { border-left: 2px solid var(--ws-lime-deep); padding-left: 12px; }
.payroll-current tbody tr:not(.row--failed) { background: var(--ws-selected); }
</style>
