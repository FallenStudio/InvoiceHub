<script setup lang="ts">
import WsModal from "./WsModal.vue";
import { money } from "../format";

export interface Evidence {
  kind: string; number?: string; date: string; file?: string; page?: number; party?: string;
  project?: string; direction?: string; amount?: string; net?: string; tax?: string; note?: string;
  items?: { item: string; spec: string; qty: string | number | null; unit: string; net: string; tax: string }[];
}
export interface Trace {
  title: string; selected: string; basis: string; documents: Evidence[]; error: string; loading: boolean;
}
defineProps<{ trace: Trace; company: string }>();
defineEmits<{ close: [] }>();
</script>

<template>
  <WsModal :title="trace.title" :subtitle="company" @close="$emit('close')">
    <div class="trace">
      <strong v-if="trace.selected">{{ trace.selected }}</strong>
      <p v-if="trace.loading" role="status">正在核对当前资料…</p>
      <p v-else-if="trace.error" class="banner banner--error" role="alert">{{ trace.error }}</p>
      <template v-else>
        <p v-if="!trace.documents.length" class="muted">这份旧审核表没有可复核的来源记录。请重新生成草稿后查看。</p>
        <section v-for="(doc, index) in trace.documents" :key="index">
          <header><b>{{ doc.kind }} {{ doc.number }}</b><span>{{ doc.date }}</span></header>
          <p v-if="doc.file" class="muted">{{ doc.file }}<template v-if="doc.page"> · 第 {{ doc.page }} 页</template></p>
          <p v-if="doc.party || doc.project">{{ doc.party }} <span v-if="doc.project"> · {{ doc.project }}</span></p>
          <div v-if="doc.amount" class="figures">
            <span v-if="doc.net">除税金额 <b>{{ money(doc.net) }}</b></span>
            <span v-if="doc.tax">税额 <b>{{ money(doc.tax) }}</b></span>
            <span>{{ doc.net ? "价税合计" : doc.direction || "金额" }} <b>{{ money(doc.amount) }}</b></span>
          </div>
          <table v-if="doc.items?.length" class="grid">
            <thead><tr><th>项目 / 规格</th><th>数量</th><th class="num">除税金额</th><th class="num">税额</th></tr></thead>
            <tbody><tr v-for="(line, row) in doc.items" :key="row">
              <td>{{ line.item }} {{ line.spec }}</td><td>{{ line.qty ?? '—' }} {{ line.unit }}</td>
              <td class="num">{{ money(String(line.net)) }}</td><td class="num">{{ money(String(line.tax)) }}</td>
            </tr></tbody>
          </table>
          <p v-if="doc.note">{{ doc.note }}</p>
        </section>
        <details v-if="trace.basis"><summary>制单依据</summary><p>{{ trace.basis }}</p></details>
      </template>
    </div>
    <div class="toolbar"><button type="button" @click="$emit('close')">返回凭证</button></div>
  </WsModal>
</template>

<style scoped>
.trace { overflow-wrap: anywhere; font-variant-numeric: tabular-nums; }
.trace section, .trace details { margin-top: 14px; padding-top: 12px; border-top: 1px solid var(--line); }
.trace header, .figures { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px; }
.trace header span, .trace .figures span { color:var(--muted); font-size:13px; }
.trace p { margin:6px 0; }
.figures { padding:12px; margin-block:10px; border-radius:8px; background:var(--surface-2); }
.figures b { display:block; color:var(--text); font-size:15px; }
.trace table.grid { width:100%; min-width:0; table-layout:fixed; font-size:13px; }
.trace .grid :is(th,td) { padding:7px 3px; white-space:normal; overflow-wrap:anywhere; }
.trace th:first-child { width:32%; }
.trace th:nth-child(2) { width:17%; }
</style>
