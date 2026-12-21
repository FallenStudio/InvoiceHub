<script setup lang="ts">
import { computed, ref, watch } from "vue";
import type { CompareRecord, CompareResult } from "../api/types";
import { money } from "../format";
import WsModal from "./WsModal.vue";

const props = defineProps<{ book:CompareResult; row:CompareRecord; fromInvoice:boolean; busy:boolean; error:string }>();
const emit = defineEmits<{close:[]; save:[body:Record<string,unknown>]}>();
const flowId = ref(props.fromInvoice ? "" : props.row.id);
const amounts = ref<Record<string,string>>({});
const verb = computed(()=>props.book.side==="payable" ? "付款" : "收款");
const payments = computed(()=>(props.book.records?.b ?? []).filter(r=>r.allocation &&
  (!props.fromInvoice || (r.allocation.party===props.row.allocation?.party && r.allocation.date>=props.row.allocation.date))));
const flow = computed(()=>payments.value.find(r=>r.id===flowId.value));
const saved = computed(()=>props.book.allocations?.filter(l=>l.flow===flow.value?.allocation?.key) ?? []);
const tickets = computed(()=>(props.book.records?.a ?? []).filter(r=>r.allocation && flow.value?.allocation &&
  r.allocation.party===flow.value.allocation.party && r.allocation.date<=flow.value.allocation.date &&
  (r.allocation.remaining!=="0.00" || saved.value.some(l=>l.invoice===r.allocation?.key))));
const original = computed(()=>Object.fromEntries(saved.value.map(l=>[l.invoice,l.amount])));
const lines = computed(()=>Object.fromEntries(Object.entries(amounts.value).filter(([,v])=>v.trim())));
const dirty = computed(()=>JSON.stringify(lines.value)!==JSON.stringify(original.value));
function cents(value:string) {
  if (!/^(?:0|[1-9]\d{0,15})(?:\.\d{1,2})?$/.test(value)) return null;
  const [whole,fraction=""] = value.split(".");
  return BigInt(whole!+fraction.padEnd(2,"0"));
}
const summary = computed(()=>{
  if (!flow.value) return {error:"",text:""};
  const max = cents(flow.value.amount);
  let total = 0n;
  for (const r of tickets.value) {
    const a = r.allocation!;
    const value = lines.value[a.key];
    if (!value) continue;
    const part = cents(value);
    if (!part) return {error:"金额须为正数，最多两位小数。",text:""};
    if (part > cents(a.remaining)! + cents(original.value[a.key] ?? "0")!)
      return {error:r.invoice_number+" 超过可分摊余额。",text:""};
    total += part;
  }
  if (max===null || total>max) return {error:"合计超过本笔"+verb.value+"金额。",text:""};
  const yuan = (n:bigint) => String(n/100n)+"."+String(n%100n).padStart(2,"0");
  return {error:"",text:"分摊合计 "+yuan(total)+" 元 · 本笔剩余 "+yuan(max-total)+" 元"};
});
watch(flow,()=>{ amounts.value={...original.value}; },{immediate:true});
function save() {
  if (!flow.value?.allocation || !dirty.value || summary.value.error || props.busy) return;
  emit("save",{action:"allocate",side:props.book.side,flow:flow.value.allocation.key,token:props.book.allocation_token,lines:lines.value});
}
</script>
<template>
  <WsModal :title="verb+'分摊'" :subtitle="row.counterpart" wide :closable="!busy" @close="emit('close')">
    <div class="allocation">
      <label v-if="fromInvoice">为 {{ row.invoice_number }} 选择流水
        <select v-model="flowId" :disabled="busy || dirty || !payments.length">
          <option value="">{{ payments.length ? '请选择一笔流水' : '未见同单位且不早于开票日的可分摊流水' }}</option>
          <option v-for="r in payments" :key="r.id" :value="r.id">{{ r.invoice_date }} · {{ r.details }} · {{ r.amount }} 元 · {{ r.id }}</option>
        </select>
      </label>
      <template v-if="flow">
        <strong>{{ flow.invoice_date }} · {{ flow.details }} · {{ verb }} {{ money(flow.amount) }} 元</strong>
        <p>本笔已分摊 {{ flow.allocation?.allocated }} 元，余 {{ flow.allocation?.remaining }} 元。下表按同一往来单位列出交易日及以前的发票。</p>
        <div v-if="tickets.length" class="overview-table-wrap">
          <table class="grid" aria-label="分摊至发票">
            <thead><tr><th>开票日</th><th>发票号码</th><th>项目</th><th class="num">价税合计</th><th class="num">未分摊</th><th class="num">本笔分摊（元）</th></tr></thead>
            <tbody><tr v-for="r in tickets" :key="r.id" :class="{selected:r.id===row.id}">
              <td>{{ r.invoice_date }}</td><td>{{ r.invoice_number }}</td><td>{{ r.project || '未归属' }}</td>
              <td class="num">{{ money(r.amount) }}</td><td class="num">{{ r.allocation?.remaining }}</td>
              <td class="num"><input v-if="r.allocation" v-model.trim="amounts[r.allocation.key]" inputmode="decimal" :disabled="busy"
                     :aria-label="'分摊金额 '+r.invoice_number" placeholder="留空不分摊"></td>
            </tr></tbody>
          </table>
        </div>
        <p v-else class="overview-notice">没有符合条件的未结发票。预付款不自动关联之后开具的发票。</p>
        <strong v-if="summary.error" class="check--failed" role="alert">{{ summary.error }}</strong>
        <strong v-else aria-live="polite">{{ summary.text }}</strong>
        <button v-if="dirty" :disabled="busy" @click="amounts={...original}">重置本笔修改</button>
        <p class="muted">每行填写本笔最终分摊额，最多两位小数。清空已填金额会解除该行关联。仅保存核对记录，不改原票、流水、凭证或往来余额。</p>
      </template>
      <p v-if="error" class="banner banner--error" role="alert">{{ error }}</p>
      <div class="actions">
        <button :disabled="busy" @click="emit('close')">取消</button>
        <button v-if="flow && tickets.length" class="primary" :disabled="busy || !dirty || !!summary.error" :aria-busy="busy" @click="save">
          {{ busy ? '保存中…' : Object.keys(lines).length ? '确认保存分摊' : '确认解除整笔分摊' }}
        </button>
      </div>
    </div>
  </WsModal>
</template>
<style scoped>
.allocation { display:grid; grid-template-columns:minmax(0,1fr); gap:12px; overflow-wrap:anywhere }
.allocation > * { min-width:0 }
.allocation select { display:block; max-width:100%; margin-top:6px }
.allocation input { width:130px; text-align:right }
.allocation .selected { background:var(--ws-selected) }
.allocation td { white-space:nowrap }
</style>
