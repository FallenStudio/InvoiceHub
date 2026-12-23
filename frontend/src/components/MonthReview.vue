<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import type { Company, CompareRecord, CompareResult, LedgerPayload } from "../api/types";
import { ApiError, request } from "../api/client";
import { errorText } from "../format";
import { RELATIONS } from "../relations";
import { useWorkspaceStore } from "../stores/workspace";
import type { CompareFocus } from "../compareFocus";
import CompareSources from "./CompareSources.vue";
import CompareGallery from "./CompareGallery.vue";
import SourceCoverage from "./SourceCoverage.vue";
import { toast } from "../toast";
import SalePlanLookup from "./invoicing/SalePlanLookup.vue";
import PaymentAllocation from "./PaymentAllocation.vue";
import WsModal from "./WsModal.vue";
import MonthPicker from "./MonthPicker.vue";
import MonthClose from "./MonthClose.vue";

const props = defineProps<{company:Company; ledger:LedgerPayload; end:string; initialKind?:Kind; initialKeyword?:string}>();
const workspace = useWorkspaceStore();
const now = new Date();
const latest = [...(props.ledger.periods ?? []), ...(props.ledger.bank?.periods ?? [])]
  .map(p=>p.period).filter(m=>/^\d{4}-(0[1-9]|1[012])$/.test(m)).sort().at(-1);
const until = ref(props.end || latest || `${now.getFullYear()}-${String(now.getMonth()+1).padStart(2,"0")}`);
const months = computed(() => Array.from({length:6},(_,i) => {
  const date = new Date((until.value || latest || now.toISOString().slice(0,7))+"-01T00:00:00Z");
  date.setUTCMonth(date.getUTCMonth()-5+i);
  return date.toISOString().slice(0,7);
}));
const roles = { input:"cost_invoice_dir", output:"issued_invoice_dir", bank:"bank_flow_dir",
  receipt:"bank_flow_dir", deduction:"input_deduction_dir", payroll:"payroll_social_dir", expense:"expense_reimbursement_dir" };
const labels = { input:"进项发票", output:"销项发票", bank:"银行流水", receipt:"匹配回单", deduction:"抵扣清单", payroll:"社保确认", expense:"费用报销" };
type Kind = keyof typeof labels;
const kinds = Object.keys(labels) as Kind[];
const selected = ref<{kind:Kind;m:string}>();
const focus = ref<CompareFocus|null>(null);
const focusedSide = ref<CompareResult["side"]>();
function selectDetail(book:CompareResult, detail:CompareFocus) {
  focusedSide.value = book.side;
  focus.value = detail;
}
const keyword = ref("");
const books = ref<Partial<Record<Kind,CompareResult>>>({});
interface Payroll {confirmed:Record<string, {单位部分:string;个人部分:string;来源:string}>; months:{month:string}[]}
const payroll = ref<Payroll>();
const pending = ref(false), errors = ref<string[]>([]);
const expanded = ref(false);
const closing = ref(false);
const detailArea = ref<HTMLElement>();
function locateSource(kind:Kind,month:string,term:string) {
  closing.value = false;
  until.value = month;
  show(kind,month);
  keyword.value = term;
  refresh.value++;
  void nextTick(()=>detailArea.value?.focus());
}
interface Review {
  company_id:string; revision:number; scope:string; today:string; drafts:string[]; empty:Record<string,string>;
  sources: Record<Kind,{identity?:string; months?:string[]; reason:string; statistics?:{file:string;period:string|null}[]}>;
}
const review = ref<Review>();
const draft = ref(""), refresh = ref(0), saleNumber = ref("");
const saving = ref(false), saveError = ref(""), notice = ref("");
const confirmation = ref<{title:string; label:string; body:Record<string,unknown>}>();
const allocation = ref<{book:CompareResult; row:CompareRecord; fromInvoice:boolean}>();
const counts = ref<Record<string,number|null>>({});
const folder = (kind:Kind) => props.company.subdirs.find(d=>d.key===roles[kind] && !d.hidden);
const base = `/api/v1/companies/${encodeURIComponent(props.company.id)}`;
// Read all periods together so a payment after the invoice month still links to every matched invoice.
watch([expanded,draft,refresh], async ([open],_,cleanup) => {
  if (!open) return;
  const controller = new AbortController();
  cleanup(()=>controller.abort());
  const options = {signal:controller.signal,timeoutMs:120000};
  pending.value = true;
  counts.value = {};
  books.value = {};
  review.value = payroll.value = undefined;
  focus.value = null;
  errors.value = [];
  if (!props.company.bound_source_roles?.length && props.company.root_status==="present") {
    try {
      const result = await request<{subdirs:{key:string;relative_path:string;file_count:number|null}[]}>(
        "/api/v1/companies/detect",{...options,method:"POST",body:{root_dir:props.company.root_path}});
      if (controller.signal.aborted) return;
      // A guessed folder is never evidence about an explicitly mapped directory.
      for (const d of result.subdirs) if (props.company.subdirs.some(i=>i.key===d.key && i.relative_path===d.relative_path))
        counts.value[d.key]=d.file_count;
    } catch (e) { if (!controller.signal.aborted) errors.value.push(errorText(e)); }
  }
  if (!controller.signal.aborted && !props.company.bound_source_roles?.length && props.company.root_status==="present") {
    try {
      const current = await request<Review>(base+"/month-review",options);
      if (current.company_id!==props.company.id || !current.sources || !current.scope) throw Error("核对记录与公司不符");
      if (!controller.signal.aborted) review.value = current;
    } catch(e) { if (!controller.signal.aborted) errors.value.push(errorText(e)); }
  }
  for (const [kind,id] of [["input","payable"],["output","receivable"],["deduction","deduction"],["payroll","payroll"]] as const) {
    if (!folder(kind) || controller.signal.aborted) continue;
    try {
      if (kind === "payroll") {
        const result = await request<Payroll>(base+"/payroll?local_only=true",options);
        if (!controller.signal.aborted) payroll.value = result;
      } else {
        const r = RELATIONS.find(item=>item.id===id)!;
        const suffix = draft.value && kind!=="deduction" ? "&draft="+encodeURIComponent(draft.value) : "";
        const result = await request<CompareResult>(base+`/compare?a=${r.a}&b=${r.b}${suffix}`,options);
        if (!controller.signal.aborted) books.value[kind] = result;
      }
    } catch (e) { if (!controller.signal.aborted) errors.value.push(labels[kind]+" · "+errorText(e)); }
  }
  if (!controller.signal.aborted) pending.value = false;
});
const bankBooks = computed(()=>[books.value.input,books.value.output].filter((b):b is CompareResult=>!!b?.records));
const bank = computed(()=>bankBooks.value.find(b=>!b.warnings?.some(w=>w.code==="receipts_unavailable")));
// Each settlement direction exposes only its own matching flow IDs.
const matched = computed(()=>new Set(bankBooks.value.flatMap(b=>b.receipts?.flatMap(r=>r.detail?.record_ids.b ?? []) ?? [])));
// The same receipt can appear in both comparisons. Only known flow IDs may link it to an invoice.
const unpaired = computed(()=>{
  const rows = new Map<string,CompareRecord>();
  for (const b of bankBooks.value) for (const r of b.receipts ?? []) rows.set(r.id,r);
  const linked = new Set(bankBooks.value.flatMap(b=>b.receipts?.filter(r=>r.detail?.record_ids.b.length).map(r=>r.id) ?? []));
  return [...rows.values()].filter(r=>!linked.has(r.id));
});
const orphanReceipts = computed(()=>unpaired.value.filter(r=>!r.invoice_date || monthOf(r)===selected.value?.m));
const monthOf = (r:CompareRecord) => r.invoice_date.replace(/^(\d{4})[-/.年](\d{1,2}).*/,(_,y,m)=>y+"-"+m.padStart(2,"0"));
function markState(kind:Kind,m:string) {
  const data = review.value;
  const mark = data?.empty[kind+"/"+m];
  if (!mark || !data) return "";
  const source = data.sources[kind];
  return source?.identity===mark && !source.reason && !source.months?.includes(m) ? "已确认无发生" : "无发生待复核";
}
const markAction = computed(()=>{
  if (!selected.value || !review.value || pending.value) return "";
  const {kind,m} = selected.value;
  const source = review.value.sources[kind];
  if (markState(kind,m)) return "撤回无发生";
  return source && !source.reason && source.identity && m<=review.value.today && !source.months?.includes(m) ? "确认无发生" : "";
});
function markMonth() {
  if (!selected.value || !markAction.value || !review.value) return;
  const {kind,m} = selected.value;
  saveError.value = "";
  confirmation.value = {title:markAction.value,label:m+" · "+labels[kind],body:{
    action:"empty",kind,month:m,identity:review.value.sources[kind]?.identity,enabled:!markState(kind,m)
  }};
}
function revoke(side:CompareResult["side"],item:{key:string;date:string;amount:string},label:string) {
  saveError.value = "";
  confirmation.value = {title:"解除失效分摊",label:label+" · "+item.date+" · "+item.amount+" 元",
    body:{action:"allocate",side,flow:item.key,lines:{}}};
}
async function save(change:Record<string,unknown>) {
  const current = review.value;
  if (!current || saving.value || pending.value) return;
  saving.value = true;
  notice.value = saveError.value = "";
  try {
    const result = await request<{company_id:string;revision:number;ok:boolean}>(base+"/month-review",{
      method:"PUT",timeoutMs:120000,body:{...change,scope:current.scope,revision:current.revision,confirm:true}
    });
    if (!result?.ok || result.company_id!==current.company_id || result.revision!==current.revision+1) throw Error();
    toast("已保存核对记录");
  } catch (cause) {
    if (cause instanceof ApiError && cause.status===422) {
      saveError.value = errorText(cause);
      return;
    }
    notice.value = cause instanceof ApiError && cause.status===409 ? errorText(cause) :
      "保存结果未知，正在重新查询记录。请核对当前状态，不会自动重发。";
  } finally {
    saving.value = false;
  }
  // Lost responses go through the same read path. Do not re-enable a stale editor.
  allocation.value = confirmation.value = undefined;
  refresh.value++;
  window.dispatchEvent(new CustomEvent("workspace:review-updated",{detail:current.company_id}));
}
function describe(kind:Kind,m:string):string {
  const mark = markState(kind,m);
  if (mark==="已确认无发生") return mark;
  const raw = observed(kind,m);
  return mark ? raw+" · "+mark : raw;
}
function observed(kind:Kind,m:string):string {
  const dir = folder(kind);
  if (!dir) return "未启用";
  if (dir.status!=="present" && !props.company.bound_source_roles?.includes(roles[kind])) return "未连接";
  if (kind==="payroll" && payroll.value?.confirmed[m]) return "已确认";
  if (kind==="expense") {
    const source = review.value?.sources.expense;
    if (source?.months?.includes(m)) return "有报销发票";
    if (source) return source.reason || !source.identity ? "待核对" : source.months?.length ? "未见记录" : "空目录";
  }
  if (counts.value[dir.key]===0) return "空目录";
  if (kind==="input" || kind==="output") {
    const src = props.ledger.sources?.[kind];
    if (src?.freshness?.state==="stale") return "待更新";
    if (src?.freshness?.state==="unknown") return "待核对";
    if (src?.freshness?.state==="never_built") return "未读取";
    if (src?.freshness?.source_file_count===0) return "未发现原票";
    const n = props.ledger.periods?.find(p=>p.period===m)?.[kind].count;
    return n ? n+" 张" : "未见记录";
  }
  if (kind==="bank") {
    const b = props.ledger.bank;
    if (b?.state!=="ok") return b?.file_count===0 ? "未见对账单" : b?.state==="no_statements" ? "未识别" : "待核对";
    const row = b.periods?.find(p=>p.period===m);
    return row ? row.rows+" 笔"+(row.complete?"":" · 待核") : "未见记录";
  }
  if (kind==="receipt" && bank.value?.receipts && bank.value.state==="ok") {
    const rows = new Set(bankBooks.value.flatMap(b=>b.records!.b.filter(r=>monthOf(r)===m).map(r=>r.id)));
    if (!rows.size) return unpaired.value.some(r=>monthOf(r)===m) ? "回单待匹配" : "未见流水";
    if (bankBooks.value.some(b=>b.warnings?.some(w=>w.code==="receipts_unavailable"))) return "待核对";
    const total = props.ledger.bank?.periods?.find(p=>p.period===m)?.rows;
    if (total !== rows.size) return "覆盖待核";
    return [...rows].filter(id=>matched.value.has(id)).length+"/"+rows.size+" 笔";
  }
  if (kind==="deduction" && review.value?.sources.deduction?.statistics?.some(s=>s.period===m)
      && !books.value.deduction?.lists?.some(l=>l.period===m)) return "仅统计表";
  if (kind==="deduction" && books.value.deduction?.state==="no_lists") return "未识别清单";
  if (kind==="deduction" && books.value.deduction?.periods) {
    const row = books.value.deduction.periods.find(p=>p.period===m);
    return row ? row.list_rows+" 条"+(row.list_only?" · 缺 "+row.list_only:"") : "未见清单";
  }
  if (kind==="payroll" && payroll.value) return payroll.value.confirmed[m] ? "已确认" :
    payroll.value.months.some(row=>row.month===m) ? "待确认" : "未见明细";
  return pending.value ? "读取中" : expanded.value ? "待核对" : "点击核对";
}
function show(kind:Kind,m:string) {
  expanded.value = true;
  selected.value = {kind,m};
  focus.value = null;
  keyword.value = "";
}
if (props.initialKind) {
  show(props.initialKind, until.value);
  keyword.value = props.initialKeyword ?? "";
}
const todos = computed(()=>{
  if (!expanded.value) return [];
  const list:{kind:Kind;m:string;text:string}[]=[];
  for (const m of months.value) {
    for (const kind of kinds) if (markState(kind,m)==="无发生待复核") list.push({kind,m,text:labels[kind]+"无发生待复核"});
    const receipt = describe("receipt",m).match(/^(\d+)\/(\d+)/);
    if (receipt && receipt[1]!==receipt[2]) list.push({kind:"receipt",m,text:`${Number(receipt[2])-Number(receipt[1])} 笔流水待查回单`});
    const orphans = unpaired.value.filter(r=>monthOf(r)===m).length;
    if (orphans) list.push({kind:"receipt",m,text:orphans+" 份回单未匹配流水"});
    const missing = books.value.deduction?.periods?.find(p=>p.period===m)?.list_only;
    if (missing) list.push({kind:"deduction",m,text:missing+" 条清单待查原票"});
    if (describe("payroll",m)==="待确认") list.push({kind:"payroll",m,text:"社保待确认"});
  }
  return list;
});
const statistics = computed(()=>review.value?.sources.deduction?.statistics?.filter(s=>!s.period || s.period===selected.value?.m) ?? []);
const details = computed(()=>{
  if (!selected.value) return [];
  const {kind,m} = selected.value;
  const source = kind==="receipt" || kind==="bank" ? bankBooks.value : [books.value[kind]];
  const q = keyword.value.trim().toLowerCase();
  const matches = (r:CompareRecord) => [r.invoice_number,r.project,r.counterpart,r.details,r.source_file,r.voucher?.summary,r.voucher?.number].join(" ").toLowerCase().includes(q);
  return source.flatMap(book=>{
    if (!book?.records) return [];
    const {a,b}=book.records;
    const invoice = kind==="input" || kind==="output";
    // Search the opposite side through confirmed links, including earlier projects and later payments.
    const opposite = invoice ? "b" : "a";
    const hits = new Set(q ? book.records[opposite].filter(matches).map(r=>r.id) : []);
    const relevant = (r:CompareRecord) => !q || matches(r) || r.detail?.record_ids[opposite].some(id=>hits.has(id));
    const ids = invoice ? a.filter(r=>monthOf(r)===m && relevant(r)) :
      b.filter(r=>(kind==="deduction" ? r.details?.startsWith(m) : monthOf(r)===m) && relevant(r));
    const related = new Set(ids.flatMap(r=>r.detail?.record_ids[invoice?"b":"a"] ?? []));
    if (kind==="deduction") {
      const selectedIds = new Set(ids.map(r=>r.id));
      for (const link of book.matched ?? []) if (link.record_ids?.b.some(id=>selectedIds.has(id)))
        link.record_ids.a.forEach(id=>related.add(id));
    }
    const records = invoice ? {a:ids,b:b.filter(r=>related.has(r.id))} : {a:a.filter(r=>related.has(r.id)),b:ids};
    const flows = new Set(records.b.map(r=>r.id));
    const receipts = book.receipts?.filter(r=>r.detail?.record_ids.b.some(id=>flows.has(id)));
    return [{book,records,receipts,names:{a:book.side==="receivable"?"销项发票":"进项发票",b:kind==="deduction"?"抵扣清单":"银行流水"}}];
  });
});
</script>
<template>
  <section class="overview-section month-review" aria-label="月度资料核对">
    <header class="overview-section__head">
      <div><h3>月度资料核对</h3><p>按开票日、交易日或所属期查看。未见记录不代表无业务。</p></div>
      <div class="actions">
        <MonthPicker v-model="until" label="核对截至月份" @update:model-value="selected=undefined" />
        <button v-if="!company.bound_source_roles?.length" type="button" :disabled="pending || saving" @click="closing=true">结账前核查</button>
        <button v-if="!expanded" class="primary" @click="expanded=true">检查回单、抵扣与社保</button>
        <button v-else :disabled="pending || saving" :aria-busy="pending" @click="refresh++">{{ pending ? '核对中…' : '重新核对' }}</button>
      </div>
    </header>
    <MonthClose v-if="closing" :company="company" :month="until" :draft="draft"
      @close="closing=false" @source="locateSource"/>
    <div class="overview-table-wrap"><table class="grid">
      <thead><tr><th>资料</th><th v-for="m in months" :key="m">{{ m }}</th></tr></thead>
      <tbody><tr v-for="kind in kinds" :key="kind"><th>{{ labels[kind] }}</th>
        <td v-for="m in months" :key="m"><button class="link" :aria-pressed="selected?.m===m && selected.kind===kind"
          @click="show(kind,m)">{{ describe(kind,m) }}</button></td>
      </tr></tbody>
    </table></div>
    <p v-if="notice" class="overview-notice overview-notice--warn" role="alert">{{ notice }}</p>
    <div v-if="review?.drafts.length || draft" class="actions">
      <label>核对凭证草稿
        <select v-model="draft" :disabled="pending || saving">
          <option value="">不关联草稿</option>
          <option v-for="name in review?.drafts" :key="name">{{ name }}</option>
        </select>
      </label>
      <small v-if="draft">仅显示所选审核表的来源与审核标记。未关联不代表未入账。</small>
    </div>
    <div v-for="b in bankBooks" :key="b.side">
      <p v-for="(s,i) in b.stale_allocations" :key="s.key" class="overview-notice overview-notice--warn">
        {{ b.side_label }} · 第 {{ i+1 }} 笔 · {{ s.date }} · {{ s.amount }} 元分摊暂停，请核对来源。
        <button :disabled="!review || pending" @click="revoke(b.side,s,b.side_label+' · 第 '+(i+1)+' 笔')">解除失效分摊</button>
      </p>
    </div>
    <p v-for="e in errors" :key="e" role="alert">{{ e }}</p>
    <div v-if="pending" role="status">正在按公司资料核对…</div>
    <p v-if="expanded && Object.values(counts).includes(0)" class="muted">空目录仅说明未发现文件，请核对来源或打开目录补充资料。</p>
    <div v-if="todos.length" class="actions"><strong>待办</strong>
      <button v-for="t in todos" :key="t.kind+t.m+t.text" @click="show(t.kind,t.m)">{{ t.m }} · {{ t.text }}</button>
    </div>
    <p v-if="ledger.bank?.message">{{ ledger.bank.message }}</p>
    <SourceCoverage v-if="!company.bound_source_roles?.length" :root="company.root_path" :current="company.subdirs" />
    <div v-if="selected" ref="detailArea" tabindex="-1" class="review-detail">
      <div class="actions">
        <strong>{{ selected.m }} · {{ labels[selected.kind] }} · {{ describe(selected.kind,selected.m) }}</strong>
        <button v-if="folder(selected.kind)?.status==='present'" @click="workspace.open({kind:'directory', companyId:company.id, dirKey:roles[selected.kind]})">打开资料目录</button>
        <button v-if="markAction" @click="markMonth">{{ markAction }}</button>
        <button @click="selected=undefined">收起明细</button>
      </div>
      <small v-if="review?.sources[selected.kind]?.reason" class="muted">{{ review.sources[selected.kind].reason }}</small>
      <template v-if="selected.kind==='deduction' && statistics.length">
        <strong>统计 PDF · 不计入逐票清单</strong>
        <span v-for="s in statistics" :key="s.file">{{ s.file }} · {{ s.period || '未识别单一属期' }}</span>
      </template>
      <p v-if="selected.kind==='expense'">请核对报销附件。空目录只表示未发现附件，需另行确认当月是否发生费用。</p>
      <template v-else-if="selected.kind==='payroll'">
        <p v-for="v in [payroll?.confirmed[selected.m]]" :key="selected.m">
          {{ v ? '单位 '+v.单位部分+' · 个人 '+v.个人部分+' · '+v.来源 : '请核对所属期和社保原件' }}。付款需另核流水。
        </p>
      </template>
      <template v-else>
        <p v-if="selected.kind==='bank' || selected.kind==='receipt'">
          <span v-for="a in ledger.bank?.accounts" :key="a.account_no">{{ a.account_name }} · {{ a.label }} · {{ a.first_month }} 至 {{ a.last_month }} · {{ a.totals.ok ? '余额校验通过' : '余额待核' }}　</span>
        </p>
        <input v-model="keyword" aria-label="查找业务" placeholder="查项目、往来单位、票号、摘要或凭证号" @input="focus=null">
        <p class="muted">保留跨月关联。未匹配不等于欠款。收款与付款分别核对，同一流水可能出现在两侧。</p>
        <div v-for="d in details" :key="d.names.a">
          <h4>{{ d.names.a }}与{{ d.names.b }}</h4>
          <p v-if="d.book.message">{{ d.book.message }}</p>
          <p v-for="w in d.book.warnings" :key="w.message">{{ w.message }}</p>
          <p v-for="l in d.book.lists?.filter(l=>!l.period)" :key="l.file">{{ l.file }} · 属期未知</p>
          <p v-for="r in d.book.unrecognized" :key="r.file">{{ r.file }} · {{ r.message }}</p>
          <p v-if="selected.kind==='receipt'">未关联回单的流水 {{ d.records.b.filter(r=>!matched.has(r.id)).length }} 笔，请核对交易日期和回单来源。</p>
          <p v-if="d.book.checks_ok===false" class="check--failed" role="alert">
            {{ d.book.checks?.filter(check=>!check.ok).map(check=>check.message).join(" · ") || '核对未通过' }}
          </p>
          <p v-if="d.book.side && !d.book.allocation_token && review" class="muted">分摊需本地发票汇总已更新且对账单校验通过。</p>
          <CompareSources :records="d.records" :labels="d.names" :focus="d.book.side===focusedSide ? focus : null" @detail="selectDetail(d.book,$event)" @clear="focus=null">
            <template #action="{row,side}">
              <button v-if="side==='a' && d.book.side==='receivable' && row.invoice_number && !company.bound_source_roles?.length"
                class="link" @click="saleNumber=row.invoice_number">查计划</button>
              <button v-if="row.allocation && review && d.book.allocation_token && !d.book.stale_allocations?.length"
                class="link" :disabled="pending" @click="saveError=''; allocation={book:d.book,row,fromInvoice:side==='a'}">分摊</button>
            </template>
          </CompareSources>
          <CompareGallery :records="d.records" :labels="d.names" :receipts="d.receipts" :focus="d.book.side===focusedSide ? focus : null" @detail="selectDetail(d.book,$event)"/>
        </div>
        <template v-if="selected.kind==='receipt' && orphanReceipts.length">
          <h4>未匹配流水的回单</h4>
          <p class="muted">仅列所选月份和未识别日期的回单。未识别日期的回单不计入当月覆盖。</p>
          <CompareGallery :records="{a:[],b:[]}" :receipts="orphanReceipts" :labels="{a:'',b:''}" :focus="null"
            @detail="focus=$event; focusedSide=undefined"/>
        </template>
        <div v-if="focus"><button @click="focus=null">清除筛选</button><strong>{{ focus.label }}</strong>
          <ol><li v-for="step in focus.steps" :key="step">{{ step }}</li></ol>
        </div>
      </template>
    </div>
    <WsModal v-if="confirmation" :title="confirmation.title" :subtitle="company.name" :closable="!saving" @close="confirmation=undefined">
      <strong>{{ confirmation.label }}</strong>
      <p>仅更新本公司的月度核对记录，不更改资料、凭证或申报数据。</p>
      <p v-if="saveError" role="alert">{{ saveError }}</p>
      <div class="actions">
        <button :disabled="saving" @click="confirmation=undefined">取消</button>
        <button class="primary" :disabled="saving" :aria-busy="saving" @click="save(confirmation.body)">{{ saving ? '保存中…' : '确认保存' }}</button>
      </div>
    </WsModal>
    <PaymentAllocation v-if="allocation" v-bind="allocation" :busy="saving" :error="saveError" @save="save" @close="allocation=undefined"/>
    <SalePlanLookup v-if="saleNumber" :company-id="company.id" :number="saleNumber" @close="saleNumber=''"/>
  </section>
</template>
<style scoped>
.month-review td, .month-review th { white-space:nowrap; text-align:left }
.month-review button[aria-pressed=true] { background:var(--ws-selected); color:var(--text); font-weight:700; border-color:var(--ws-active-line) }
.month-review label, .month-review select { max-width:100% }
.month-review :deep(.compare-sources__col) { min-width:0 }
.month-review :deep(.compare-sources__col .grid td:nth-child(3)) { min-width:100px }
.month-review :deep(.compare-sources__col .grid td:nth-child(5)) { white-space:nowrap }
.month-review :deep(.compare-sources__col .grid td:nth-child(2) button) { margin-inline-end:8px }
.month-review :deep(td small) { display:block; white-space:normal; overflow-wrap:anywhere }
.review-detail > * { min-width:0; overflow-wrap:anywhere }
.review-detail { border-top:1px solid var(--line); padding-block:12px; display:grid; gap:10px; grid-template-columns:minmax(0,1fr) }
.review-detail input { width:min(100%,340px) }
</style>
