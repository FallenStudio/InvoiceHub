<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { ApiError, request } from "../api/client";
import { copyTextToClipboard } from "../settingsHelpers";
import { toast } from "../toast";
import { errorText } from "../format";
import { companySourceKey } from "../stores/companies";
import type { Company } from "../api/types";
import WsModal from "./WsModal.vue";
const props = withDefaults(defineProps<{ company: Company; dirKey?: string }>(), { dirKey: "bank_flow_dir" });
interface Layout { layout_hash: string }
interface Baseline {
  verified: boolean; missing: string[]; start: string | null; end: string | null; count: number;
  opening: string; closing: string; inflow: string; outflow: string
}
interface Recognition { baseline?: Baseline; kind: string; rows: number | null; chain_ok: boolean | null; breaks: { row: string | number | null; message: string }[]; footer: { ok: boolean | null; message: string }; message: string }
interface BankFile { file_ref: string; name: string; recognition?: Recognition }
interface Index { revision: number; files: BankFile[]; layouts: Record<string, Layout>; recognition_complete?: boolean }
interface Direction { reverse: boolean; sign: number }
interface Preview { kind?: string; baseline?: Baseline; row_count?: number; agent_target?: string;
  dictionary?: Record<string, number>; account_fixed?: string; sample_rows?: { row: number; page?: number; values: string[] }[]; columns: string[]; guessed_mapping: Record<string, number>; fields: string[]; layout_hash: string; revision: number; profile_applied: boolean; save_blockers?: string[]; balance_chain: { ok: boolean; direction?: Direction | null; breaks: { row: number | null; message: string }[] } }
const index = ref<Index | null>(null), preview = ref<Preview | null>(null);
const selected = ref<{ file_ref: string; name: string } | null>(null);
const mapping = ref<Record<string, number>>({});
const account = ref("");
const recognitionLabel: Record<string, string> = { builtin: "内置版式", confirmed: "已确认版式", unrecognized: "未识别", receipt: "电子回单", unavailable: "待核对" };
const busy = ref(false), dirty = ref(false), unknown = ref(false), error = ref(""), notice = ref("");
const names: Record<string, string> = { date: "日期", balance: "余额", inflow: "收入", outflow: "支出", amount: "单金额", direction: "借贷标志", counterparty: "对方户名", account: "本方账号", details: "摘要", flow_no: "流水号",
  own: "本方账号（表外）", period: "账期", start: "起始日期", end: "截止日期", opening: "期初余额", closing: "期末余额",
  total_in: "收入合计", total_out: "支出合计", count: "交易笔数", currency: "币种", payer: "付款人户名",
  payee: "收款人户名", payer_account: "付款人账号", payee_account: "收款人账号", receipt_no: "回单编号" };
const metaFields = new Set(["own", "period", "start", "end", "opening", "closing", "total_in", "total_out", "count", "currency"]);
const receipt = computed(() => preview.value?.kind === "receipt");
const baseline = computed(() => dirty.value ? null : preview.value?.baseline);
const metadata = computed(() => (preview.value?.columns ?? []).flatMap((c, i) => c.startsWith("表外·") ? [i] : []));
const columns = computed(() => (preview.value?.columns ?? []).slice(0, metadata.value[0]));
const agentMapping = ref<Record<string, number>>({});
async function copyParameters() {
  try { await copyTextToClipboard(agentPrompt.value); toast("试算参数已复制"); }
  catch { toast("无法复制试算参数，请检查剪贴板权限"); }
}
const agentPrompt = computed(() => JSON.stringify({ target_id: preview.value?.agent_target, company_id: props.company.id, file_ref: selected.value?.file_ref }));
let generation = 0;
const base = () => `/api/v1/companies/${encodeURIComponent(props.company.id)}/bank-layouts`;
defineExpose({ refreshFiles() {
  if (!selected.value && !unknown.value) void load();
} });
async function load(): Promise<void> {
  error.value = "";
  const mine = ++generation;
  busy.value = true;
  try {
    const query = props.dirKey && props.dirKey !== "bank_flow_dir" ? `?files=1&dir_key=${encodeURIComponent(props.dirKey)}` : "?files=1";
    const value = await request<Index>(`${base()}${query}`);
    if (mine === generation) index.value = value;
  } catch (cause) { if (mine === generation) error.value = errorText(cause); }
  finally { if (mine === generation) busy.value = false; }
}
async function inspect(file: { file_ref: string; name: string }, changed = false, agent = false): Promise<void> {
  const mine = ++generation;
  if (!changed && !agent) { preview.value = null; agentMapping.value = {}; dirty.value = false; }
  selected.value = file; busy.value = true; error.value = "";
  try {
    const value = await request<Preview>(`${base()}/preview`, { method: "POST", body: { file_ref: file.file_ref, ...(agent ? { use_agent: true } : changed ? { mapping: mapping.value, account_fixed: account.value } : {}) } });
    if (mine !== generation) return;
    if (agent) agentMapping.value = Object.fromEntries(Object.entries(value.guessed_mapping)
      .filter(([field, i]) => value.dictionary?.[field] !== i));
    preview.value = value; mapping.value = { ...value.guessed_mapping }; account.value = value.account_fixed ?? ""; dirty.value = false;
  } catch (cause) { if (mine === generation) error.value = errorText(cause); }
  finally { if (mine === generation) busy.value = false; }
}
// Labels only explain where a column guess came from; the balance chain from the
// server stays the sole authority for direction (prototype: 借贷方向不靠词典).
const fieldOf = (index: number): string => Object.keys(mapping.value).find(key => mapping.value[key] === index) ?? "";
function chipOf(index: number): ["ok" | "warn", string] {
  const field = fieldOf(index);
  if (!field) return ["warn", "未使用"];
  if (agentMapping.value[field] === index) return ["ok", "Agent 建议"];
  if (preview.value?.profile_applied && preview.value.guessed_mapping[field] === index) return ["ok", "已确认版式"];
  if ((preview.value?.dictionary ?? preview.value?.guessed_mapping)?.[field] !== index) return ["ok", "手动指定"];
  return ["ok", "自动匹配"];
}
const directionText = (direction?: Direction | null): string => !direction ? "方向唯一" :
  `${direction.reverse ? "倒序排列" : "顺序排列"}，${direction.sign === 1 ? "收支方向与所选列一致" : "收支方向与所选列相反"}`;
const savable = computed(() => !!preview.value && !busy.value && !unknown.value && !dirty.value &&
  preview.value.balance_chain.ok && !preview.value.save_blockers?.length);
function assign(index: number, value: string): void {
  const next = { ...mapping.value };
  for (const key in next) if (next[key] === index) delete next[key];
  if (value) next[value] = index;
  if (value === "own") account.value = "";
  mapping.value = next; dirty.value = true;
}
async function save(): Promise<void> {
  if (!savable.value || !preview.value) return;
  const mine = ++generation;
  busy.value = true; error.value = "";
  try {
    await request(base(), { method: "POST", body: { mapping: mapping.value, account_fixed: account.value, layout_hash: preview.value.layout_hash, revision: preview.value.revision } });
    if (mine !== generation) return;
    selected.value = null; notice.value = "版式已保存，后续同版式文件会自动校验并套用。";
    await load();
  } catch (cause) {
    if (mine === generation) { error.value = errorText(cause); unknown.value = !(cause instanceof ApiError && cause.status >= 400 && cause.status < 500); }
  } finally { if (mine === generation) busy.value = false; }
}
async function query(): Promise<void> {
  const mine = ++generation;
  try {
    const value = await request<Index>(base());
    if (mine !== generation) return;
    if (Object.values(value.layouts).some(layout => layout.layout_hash === preview.value?.layout_hash)) {
      unknown.value = false; selected.value = null; notice.value = "已查询确认版式保存成功。"; await load();
    } else error.value = "尚未查询到该次保存结果，请继续核对；不会重复提交。";
  } catch (cause) { if (mine === generation) error.value = errorText(cause); }
}
watch(() => companySourceKey(props.company, [props.dirKey]), () => { index.value = null; notice.value = ""; selected.value = null; preview.value = null; unknown.value = false; busy.value = false; void load(); }, { immediate: true });
onBeforeUnmount(() => { ++generation; });
</script>
<template>
  <section class="overview-section" aria-label="银行版式">
    <header class="overview-section__head"><div><h3>银行版式</h3><p>请提供整月网银原始 PDF，也支持 CSV 和单表 XLSX。确认一次后按版式复用，每份文件重新核对。</p></div><button type="button" :disabled="busy || unknown" @click="load">重新列出文件</button></header>
    <button v-if="unknown && !selected" type="button" @click="query">查询保存结果</button>
    <p v-if="error && !selected" class="banner banner--error" role="alert">{{ error }}</p><p v-if="notice" class="banner banner--ok" role="status">{{ notice }}</p>
    <p v-if="busy && !selected" role="status">正在识别文件…</p>
    <p v-if="index?.recognition_complete === false" class="overview-notice">部分文件达到本次数量或时间上限，刷新可继续识别；待核对不表示空文件。</p>
    <div class="overview-table-wrap"><table class="grid"><thead><tr><th>银行流水文件</th><th>版式识别</th><th class="num">行数</th><th>余额链 / 整月核对</th><th>页脚合计</th><th>操作</th></tr></thead><tbody>
      <tr v-for="file in index?.files ?? []" :key="file.file_ref"><td>{{ file.name }}<details v-if="file.recognition?.message || file.recognition?.baseline || file.recognition?.breaks.length"><summary>核对说明</summary>
          <template v-if="file.recognition.baseline">
            <p v-if="file.recognition.baseline.start">{{ file.recognition.baseline.start }} 至 {{ file.recognition.baseline.end }}</p>
            <p>期初 {{ file.recognition.baseline.opening }} ＋ 收入 {{ file.recognition.baseline.inflow }} − 支出 {{ file.recognition.baseline.outflow }} ＝ 期末 {{ file.recognition.baseline.closing }}</p>
            <p v-if="file.recognition.baseline.missing.length">缺少{{ file.recognition.baseline.missing.join('、') }}</p>
          </template>
          <p>{{ file.recognition.message }}</p><p v-for="(point, i) in file.recognition.breaks" :key="i">{{ point.row ? `第 ${point.row} 行：` : '' }}{{ point.message }}</p></details></td>
        <td><span class="tag" :class="file.recognition?.kind === 'unrecognized' ? 'pill-warn' : ''">{{ recognitionLabel[file.recognition?.kind ?? 'unrecognized'] }}</span></td><td class="num">{{ file.recognition?.rows ?? '—' }}</td>
        <td :class="{ 'check--failed': file.recognition?.chain_ok === false }">{{ file.recognition?.chain_ok === true ? '成立' : file.recognition?.chain_ok === false ? '不成立' : '未核对' }}<div v-if="file.recognition?.baseline" class="muted">{{ file.recognition.baseline.verified ? '整月金额与笔数相符' : '整月证据不全' }}</div></td><td :class="{ 'check--failed': file.recognition?.footer.ok === false }">{{ file.recognition?.footer.message ?? '未核对' }}</td>
        <td><button v-if="!file.recognition || file.recognition.kind === 'unrecognized'" type="button" :disabled="busy || unknown" @click="inspect(file)">确认列映射</button><span v-else class="muted">—</span></td></tr>
      <tr v-if="index && !index.files.length"><td colspan="6">没有可读取的银行文件。</td></tr></tbody></table></div>
    <WsModal :open="!!selected" :title="`确认列映射 · ${selected?.name ?? ''}`" wide @close="selected = null">
      <p v-if="receipt" class="overview-notice">共 {{ preview?.row_count }} 张电子回单。核对双方账号、日期和金额后保存。回单只作凭据，收支以流水为准。</p>
      <template v-else-if="baseline">
        <div class="month-head"><strong>{{ baseline.start ? baseline.start + ' 至 ' + baseline.end : '原件未列明账期' }}</strong>
          <span class="chip" :class="baseline.verified ? 'chip--ok' : 'chip--warn'">{{ baseline.verified ? '整月金额与笔数相符' : '整月证据不全' }} · {{ baseline.count }} 笔</span></div>
        <dl class="month-values"><div v-for="(title, key) in {opening:'期初', inflow:'收入', outflow:'支出', closing:'期末'}" :key="key">
          <dt>{{ title }}</dt><dd>{{ baseline[key] }}</dd></div></dl>
        <p v-if="!baseline.verified" class="overview-notice">缺少{{ baseline.missing.join('、') }}。{{ baseline.missing.includes('期初余额') ? '期初由首笔倒推。' : '' }}仅核对已提取的流水。</p>
      </template>
      <p v-if="!receipt" class="overview-notice">请选择原件中每一列对应的字段。收支方向由连续余额校验，回单金额不重复计入。</p>
      <p v-if="error" class="banner banner--error" role="alert">{{ error }}</p>
      <p v-if="busy" role="status">读取中…</p>
      <details v-if="preview?.agent_target && selected" class="agent-help">
        <summary>让已配对的 Agent 协助匹配</summary>
        <p>复制试算参数，交给本机 Agent 调用 invoicehub.bank_layout_preview。引用自列出文件起 10 分钟内有效。脱敏模式仅返回列特征，完整模式可读表头。试算通过后，5 分钟内带入建议并复核。</p>
        <button type="button" @click="copyParameters">复制试算参数</button>
        <button type="button" :disabled="busy || dirty || unknown" @click="inspect(selected, false, true)">带入 Agent 建议</button>
      </details>
      <details v-if="metadata.length && preview" class="meta-map" :open="!preview.baseline?.verified">
        <summary>账期与合计字段（{{ metadata.length }} 项）</summary>
        <div class="meta-grid"><label v-for="i in metadata" :key="i">
          <span>{{ preview.columns[i]?.slice(3) }} · {{ preview.sample_rows?.[0]?.values[i] || '—' }} <small>{{ chipOf(i)[1] }}</small></span>
          <select :aria-label="preview.columns[i] + ' 映射'" :disabled="busy || unknown" :value="fieldOf(i)" @change="assign(i, ($event.target as HTMLSelectElement).value)">
            <option value="">不使用</option><option v-for="f in preview.fields.filter(f => metaFields.has(f))" :key="f" :value="f">{{ names[f] }}</option>
          </select>
        </label></div>
      </details>
      <!-- Prototype openMapping: one select per column above the original header, then sample rows. -->
      <div v-if="preview" class="overview-table-wrap"><table class="grid map-table"><thead>
        <tr><th>原始行</th><th v-for="(column, i) in columns" :key="i"><select :aria-label="`${column} 映射`" :disabled="busy || unknown" :value="fieldOf(i)" @change="assign(i, ($event.target as HTMLSelectElement).value)"><option value="">不使用</option><option v-for="field in preview.fields.filter(f => receipt || !metaFields.has(f))" :key="field" :value="field">{{ names[field] ?? field }}</option></select><small><span class="chip" :class="`chip--${chipOf(i)[0]}`">{{ chipOf(i)[1] }}</span></small></th></tr>
        <tr><th class="muted">#</th><th v-for="(column, i) in columns" :key="i" class="muted">{{ column }}</th></tr>
      </thead><tbody><tr v-for="row in preview.sample_rows ?? []" :key="row.row"><td class="muted">{{ row.page ? '第' + row.page + '页 · ' : '' }}{{ row.row }}</td><td v-for="(value, i) in row.values.slice(0, columns.length)"  :key="i">{{ value }}</td></tr><tr v-if="!preview.sample_rows?.length"><td :colspan="preview.columns.length + 1" class="muted">没有可展示的样例行。</td></tr></tbody></table></div>
      <template v-if="preview">
        <div v-if="receipt" class="checkline" :class="{ bad: dirty || !preview.balance_chain.ok }">{{ dirty ? '映射已改变，请重新校验。' : preview.balance_chain.ok ? '回单字段校验通过，保存后与流水逐笔匹配。' : '回单字段不完整或有冲突。' }}</div>
        <template v-else>
        <label v-if="mapping.own === undefined || account" class="field">手填本方账号（没有账号列时填写）<input v-model="account" aria-label="手填本方账号" maxlength="64" :disabled="busy || unknown" @input="dirty = true"></label>
        <p v-if="mapping.own === undefined" class="overview-notice">账号只存本公司版式档案，保留前导零；档案含业务资料，不可分享。文件若有账号列，必须与手填账号一致。</p>
        <h4 class="map-heading">方向判定（余额链）</h4>
        <div class="checkline" :class="{ bad: dirty || !preview.balance_chain.ok }">{{ dirty ? '! 映射已改变，请重新校验。' : preview.balance_chain.ok ? `✓ ${directionText(preview.balance_chain.direction)}：余额链全部成立` : '✗ 余额链未通过或方向不唯一，禁止保存' }}</div>
        </template>
        <p v-for="(point, i) in dirty ? [] : preview.balance_chain.breaks" :key="`b${i}`" class="map-break">{{ point.row ? `第 ${point.row} 行：` : '' }}{{ point.message }}</p>
        <div v-for="(message, i) in dirty ? [] : preview.save_blockers ?? []" :key="`s${i}`" class="checkline bad">✗ {{ message }}</div>
      </template>
      <div class="actions"><button v-if="selected" type="button" :disabled="busy || unknown" @click="inspect(selected, true)">校验映射</button><button type="button" class="primary" :disabled="!savable" :aria-busy="busy" @click="save">确认并保存为版式档案</button><button v-if="unknown" type="button" @click="query">查询保存结果</button></div>
    </WsModal>
  </section>
</template>

<style scoped>
/* Prototype .map-table / .chip / .checkline, rebuilt on shared tokens for dark skins. */
.overview-table-wrap .map-table { min-width: 0; }
.map-table th select { width: 100%; min-width: 104px; min-height: 30px; font-size: 13px; }
.map-table th small { display: block; margin-top: 3px; font-weight: 400; font-size: 11px; }
.chip { display: inline-block; padding: 0 6px; border-radius: 3px; font-size: 11px; font-weight: 600; }
.chip--ok { color: var(--green); background: var(--ws-success-bg); }
.chip--warn { color: var(--amber); background: color-mix(in srgb, var(--amber) 9%, var(--surface)); }
.map-heading { margin: 14px 0 4px; font-size: 14px; }
.checkline { display: flex; align-items: center; gap: 8px; padding: 8px 12px; margin-top: 10px; border: 1px solid color-mix(in srgb, var(--green) 25%, var(--surface)); border-radius: 4px; background: var(--ws-success-bg); color: var(--green); font-size: 13px; font-variant-numeric: tabular-nums; }
.checkline.bad { border-color: color-mix(in srgb, var(--red) 30%, var(--surface)); background: color-mix(in srgb, var(--red) 7%, var(--surface)); color: var(--red); }
.map-break { margin: 6px 0 0; font-size: 12.5px; color: var(--red); }
.month-head { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }
.month-values, .meta-grid { display: grid; gap: 10px; grid-template-columns: repeat(auto-fit,minmax(min(180px,100%),1fr)); margin: 10px 0; }
.month-values { grid-template-columns: repeat(auto-fit,minmax(min(124px,100%),1fr)); background: var(--surface); padding: 12px; border-radius: 6px; }
.month-values dt, .meta-grid span { font-size: 12px; overflow-wrap: anywhere; }
.month-values dd { margin: 4px 0 0; font-size: 17px; font-weight: 600; font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
.meta-grid label { display: grid; gap: 5px; align-content: space-between; }
.meta-grid select, .agent-help input { width: 100%; min-width: 0; }
.agent-help, .meta-map { margin: 12px 0; font-size: 13px; }
.agent-help input { margin: 6px 0; }
summary { cursor: pointer; }
</style>
