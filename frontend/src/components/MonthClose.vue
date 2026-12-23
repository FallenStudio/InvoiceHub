<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { request } from "../api/client";
import type { Company } from "../api/types";
import { errorText } from "../format";
import MonthPicker from "./MonthPicker.vue";
import WsModal from "./WsModal.vue";

const groups = {missing:"资料缺口", difference:"未决差异", correction:"待更正", review:"待处理"};
type Group = keyof typeof groups;
type Kind = "input" | "output" | "bank" | "receipt" | "deduction" | "payroll" | "expense";
interface Item {
  group:Group; related?:string; code:string; title:string; detail:string; kind:Kind | ""; keyword:string; number:string;
}
interface Report {
  company_id:string; month:string; draft:string; drafts:string[]; revision:string;
  counts:Record<Group,number>; voucher_count:number; closed_corrections:number; items:Item[];
}
interface Entry {
  month:string; number:string; source:string; approval:string;
  lines:{row:number; name:string; code:string; summary:string; debit:string|null; credit:string|null}[];
}
export interface CloseTarget { month:string; name:string; number:string; revision:string }
const props = defineProps<{company:Company; month:string; draft:string; editor?:boolean}>();
const emit = defineEmits<{close:[]; source:[kind:Kind,month:string,keyword:string]; voucher:[target:CloseTarget]}>();
const period = ref(props.month);
const file = ref(props.draft);
const report = ref<Report>();
const refresh = ref(0);
const error = ref("");
const group = ref<Group | "">("");
const query = ref("");
const page = ref(0);
const size = 20;
const preview = ref<{item:Item; voucher:Entry}>();
const loading = ref(false);
const busy = ref(false);
const endpoint = computed(()=>"/api/v1/companies/"+encodeURIComponent(props.company.id));
const filtered = computed(() => {
  const q = query.value.trim().toLowerCase();
  return (report.value?.items ?? []).filter(i => (!group.value || i.group===group.value)
    && (!q || [i.title,i.detail,i.number && "记-"+i.number].join(" ").toLowerCase().includes(q)));
});
const rows = computed(()=>filtered.value.slice(page.value*size,(page.value+1)*size));
watch([query,group],()=>{page.value=0;});
watch([page,query,group],()=>{preview.value=undefined;});
let signal:AbortSignal;
watch([endpoint,period,file,refresh],async ([base,month,draft],_,cleanup)=>{
  const controller = new AbortController();
  cleanup(()=>controller.abort());
  signal = controller.signal;
  report.value = preview.value = undefined;
  page.value = 0;
  error.value = group.value = query.value = "";
  loading.value = true;
  busy.value = false;
  try {
    const result = await request<Report>(base+"/month-review/closing?"+new URLSearchParams({month,draft}),
      {timeoutMs:120000,signal:controller.signal});
    if (controller.signal.aborted) return;
    if (result.company_id!==props.company.id || result.month!==month || (draft && result.draft!==draft))
      throw Error("核查结果与当前公司、月份或审核表不符，请重新核验。");
    report.value = result;
  } catch(e) {
    if (!controller.signal.aborted) error.value=errorText(e);
  } finally {
    if (!controller.signal.aborted) loading.value=false;
  }
},{immediate:true});

async function locate(item:Item) {
  const current = report.value;
  if (!current || busy.value) return;
  if (item.kind) return emit("source",item.kind,current.month,item.keyword);
  if (!item.number) return;
  const {month,draft:name,revision} = current;
  if (props.editor) return emit("voucher",{name,month,revision,number:item.number});
  if (preview.value?.item===item) { preview.value=undefined; return; }
  // 月度核对只查保存版本。改表后即使编号相同也不能展示另一张凭证。
  const active = signal;
  busy.value = true;
  preview.value = undefined;
  try {
    const result = await request<{name:string;revision:string;vouchers:Entry[]}>(
      endpoint.value+"/voucher-drafts/"+encodeURIComponent(name)+"?compact=true",{signal:active,timeoutMs:120000});
    if (active.aborted) return;
    const voucher = result.vouchers.find(v=>v.number===item.number && v.month===month);
    if (!voucher || result.name!==name || result.revision!==revision) throw Error("审核表已变化，请重新核验。");
    preview.value = {item,voucher};
  } catch(e) {
    if (!active.aborted) { error.value=errorText(e); report.value=undefined; }
  } finally {
    if (!active.aborted) busy.value=false;
  }
}
</script>
<template>
  <WsModal title="结账前核查" :subtitle="company.name" wide @close="emit('close')">
    <div class="close-check">
      <div class="controls">
        <MonthPicker v-model="period" label="核查月份" @update:model-value="file=''" />
        <select v-model="file" aria-label="核查审核表">
          <option value="">按月份匹配审核表</option>
          <option v-for="name in report?.drafts ?? (file ? [file] : [])" :key="name">{{ name }}</option>
        </select>
        <button class="primary" type="button" :disabled="loading" @click="refresh++">重新核验</button>
      </div>
      <small>只核对已保存的资料。处理后请重新核验，已导出仍需核实账套入账情况。</small>
      <p v-if="loading" role="status">正在核对当月资料、凭证和更正记录…</p>
      <p v-else-if="error" role="alert" class="banner banner--error">{{ error }}</p>
      <template v-else-if="report">
        <div class="scope" role="status">
          <strong>{{ report.month }} · {{ report.items.length }} 项待核查</strong>
          <span v-if="report.draft">{{ report.draft }} · 本月 {{ report.voucher_count }} 张凭证 · 已记录更正结果 {{ report.closed_corrections }} 张</span>
          <span v-else>本次未核对单张凭证</span>
        </div>
        <div class="categories" aria-label="按问题类别筛选">
          <button v-for="(label,key) in groups" :key="key" :aria-pressed="group===key" type="button"
            @click="group=group===key ? '' : key">{{ label }} <b>{{ report.counts[key] }}</b></button>
        </div>
        <div v-if="report.items.length" class="controls">
          <input v-model="query" type="search" aria-label="查找核查事项" placeholder="查凭证号、票号或问题">
          <button v-if="group || query" type="button" @click="query=group=''">全部事项</button>
          <small>共 {{ filtered.length }} 项，同张凭证可涉及多个问题</small>
        </div>
        <p v-else>本次检查范围内未发现待核查项。请另行确认资料完整性与实际结账情况。</p>
        <ol :start="page*size+1">
          <li v-for="(item,index) in rows" :key="index">
            <div class="item">
              <small>{{ groups[item.group] }}</small>
              <div><strong>{{ item.number ? '记-'+item.number+' · ' : '' }}{{ item.title }}</strong>
                <div>{{ item.detail }}</div></div>
              <button v-if="item.related" type="button" @click="file=item.related">切换审核表</button>
              <button v-else-if="item.kind || item.number" type="button" :disabled="busy" @click="locate(item)">
                {{ item.kind ? "查资料" : editor ? "定位凭证" : preview?.item===item ? "收起分录" : "查看分录" }}
              </button>
            </div>
            <div v-if="preview?.item===item" class="entries">
              <strong>{{ preview.voucher.source }} · {{ preview.voucher.approval || '未审核' }}</strong>
              <div v-for="line in preview.voucher.lines" :key="line.row">
                {{ line.debit ? '借 '+line.debit : '贷 '+line.credit }} · {{ line.code }} {{ line.name }} · {{ line.summary }}
              </div>
            </div>
          </li>
        </ol>
        <div v-if="filtered.length>size" class="controls">
          <button :disabled="!page" @click="page--">上一页</button>
          <span>{{ page+1 }} / {{ Math.ceil(filtered.length/size) }}</span>
          <button :disabled="(page+1)*size>=filtered.length" @click="page++">下一页</button>
        </div>
      </template>
    </div>
  </WsModal>
</template>
<style scoped>
.close-check {display:grid; grid-template-columns:minmax(0,1fr); gap:12px; overflow-wrap:anywhere}
.controls,.scope {display:flex; align-items:center; flex-wrap:wrap; gap:8px 14px}
.controls > * {max-width:100%; min-width:0}
.categories {display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:8px}
.categories button {display:flex; justify-content:space-between; align-items:center; min-height:46px; gap:6px}
.categories b {font-size:18px; font-variant-numeric:tabular-nums}
.categories [aria-pressed=true],.entries {background:var(--ws-selected); color:var(--text); border-color:var(--ws-active-line)}
small,.scope span {color:var(--muted)}
ol {list-style:none; padding:0; margin:0}
li {border-top:1px solid var(--line); padding:12px 0}
.item {display:grid; grid-template-columns:74px minmax(0,1fr) auto; gap:10px; align-items:center; line-height:1.55}
.entries {margin-top:8px; padding:10px; line-height:1.65}
@media(max-width:640px) {
  .categories {grid-template-columns:repeat(2,minmax(0,1fr))}
  .item {grid-template-columns:minmax(0,1fr) auto; gap:3px 8px}
  .item small {grid-column:1/-1}
  .controls select,.controls input {width:100%}
}
</style>
