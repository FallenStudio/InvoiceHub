<script setup lang="ts">
import { ref, watch } from "vue";
import { drafts, states, type Detail, type Summary } from "../../api/invoicingDrafts";
import { errorText } from "../../format";
import WsModal from "../WsModal.vue";
import PlanTable from "./PlanTable.vue";

const props = defineProps<{ companyId:string; number:string }>();
defineEmits<{ close:[] }>();
const plans = ref<Summary[]>([]);
const detail = ref<Detail>();
const ticket = ref<Awaited<ReturnType<ReturnType<typeof drafts>["candidates"]>>["items"][number]>();
const loading = ref(false), error = ref(""), warning = ref("");
let generation = 0;

async function load(hash?:string) {
  const mine = ++generation;
  const {companyId,number} = props;
  const api = drafts(companyId);
  detail.value = ticket.value = undefined;
  error.value = warning.value = "";
  loading.value = true;
  try {
    // Include archived receipts and keep same-day candidates visibly separate from exact ticket numbers.
    const all = await api.list("", true);
    if (mine !== generation) return;
    plans.value = all.filter(p=>p.invoice_number === number || p.candidate_numbers?.includes(number));
    if (all.some(p=>p.candidate_numbers === null)) warning.value = "销项汇总待更新，当前只能核对计划中已登记的票号。";
    const target = hash ?? (plans.value.length === 1 ? plans.value[0]?.plan_hash : "");
    if (!target) return;
    if (!plans.value.some(p=>p.plan_hash === target)) throw Error("计划关联已变化，请重新查询。");
    const plan = await api.read(target);
    if (mine !== generation) return;
    detail.value = plan;
    const result = await api.candidates(target);
    if (mine !== generation) return;
    if (result.company_id !== companyId || result.plan_hash !== target) throw Error("公司或计划已变化，请重新查询。");
    ticket.value = result.items.find(t=>t.number === number);
    if (!ticket.value) warning.value = "当前汇总中未能复核这张实票，请核对来源。";
  } catch (cause) {
    if (mine === generation) error.value = errorText(cause);
  } finally {
    if (mine === generation) loading.value = false;
  }
}
watch(()=>[props.companyId,props.number],()=>{ plans.value=[]; void load(); },{immediate:true});
</script>
<template>
  <WsModal title="历史开票计划" :subtitle="'销项票号 '+number" wide @close="$emit('close')">
    <section class="draft-desk" :aria-busy="loading">
      <p class="muted">只读核对。候选按同日同购方查找，税号与编码请核对原件。</p>
      <p v-if="loading" role="status">正在核对计划…</p>
      <p v-if="error" role="alert">{{ error }} <button :disabled="loading" @click="load()">重新查询</button></p>
      <p v-if="warning" class="overview-notice overview-notice--warn">{{ warning }}</p>
      <p v-if="!loading && !error && !plans.length">未找到对应的本地计划。</p>
      <div v-for="p in plans" :key="p.plan_hash" class="draft-actions">
        <button :disabled="loading" :aria-pressed="detail?.plan_hash===p.plan_hash" @click="load(p.plan_hash)">
          {{ p.invoice_number===number ? '票号一致' : '候选计划' }} · {{ p.plan_hash.slice(0,12) }}
        </button>
        <span>{{ p.pricing_date }} · {{ p.buyer_name }} · {{ p.totals.total_with_tax }} 元 · {{ states[p.status] }}</span>
      </div>
      <template v-if="detail">
        <PlanTable :plan="detail.plan" />
        <small class="draft-id">计划 {{ detail.plan_hash }}</small>
        <p>{{ detail.receipt ? '已有成本回执，请勿重复预留。' : '未见成本回执，请另核开具与核销状态。' }}</p>
      </template>
      <template v-if="ticket">
        <h3>实票 · {{ ticket.date }} · {{ ticket.buyer }}</h3>
        <strong :class="{blocked:ticket.differences.length}">{{ ticket.differences.length ? '差异待核对 · '+ticket.differences.join('、') : '可比字段相符' }}</strong>
        <div v-for="(line,i) in ticket.lines" :key="i">
          {{ i+1 }} · {{ line.内部项目名称 }} {{ line.规格型号 }} · {{ line.数量 }} {{ line.单位 }} · 除税 {{ line['金额(除税)'] }} · 税额 {{ line.税金 }}
        </div>
      </template>
    </section>
  </WsModal>
</template>
