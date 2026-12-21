<script setup lang="ts">
import { computed, onBeforeUnmount, provide, ref } from "vue";
import { today } from "../../api/costV2";
import { mappingText, states, type Stock } from "../../api/invoicingDrafts";
import type { InvoicingStorage } from "../../api/invoicingDrafts";
import { createDraft, draftKey } from "./useDraft";
import DraftProfile from "./DraftProfile.vue";
import DraftPlan from "./DraftPlan.vue";
import DraftProgress from "./DraftProgress.vue";

const props = defineProps<{id:string;transfer?:import("../../api/invoicingDrafts").CartTransfer}>();
defineEmits<{costs:[]}>();
let alive = true;
onBeforeUnmount(() => { alive = false; });
const saleQuery = ref("");
const date = ref(props.transfer?.pricing_date ?? today());
const stock = ref<Stock>();
const storage = ref<InvoicingStorage | null>(null);
const storageError = ref("");
const storageBlocked = computed(() => storage.value?.max_level === "blocked");
const storageText = computed(() => (storage.value?.files ?? [])
  .filter((item) => item.level !== "normal")
  .map((item) => `${item.label} ${Math.round(item.ratio * 100)}%（${Math.round(item.used_bytes / 1024)} / ${Math.round(item.limit_bytes / 1024)} KiB）`)
  .join("；"));
const nonArchivableHit = computed(() => (storage.value?.files ?? [])
  .some((item) => item.level !== "normal" && item.key !== "draft"));
async function readStorage() {
  if (!alive) return;
  try {
    const result = await api.storage();
    if (!alive) return;
    storage.value = result;
    storageError.value = "";
  } catch {
    if (!alive) return;
    storage.value = null;
    storageError.value = "状态文件容量暂不可读；不影响已读取的数据。";
  }
}
const controller = createDraft(props.id, () => readStorage());
provide(draftKey,controller);
const {state:s,api,run,start,acknowledge,list,loadProfile,reset,recover} = controller;
const visiblePlans = computed(()=>s.plans.filter(p=>!saleQuery.value.trim() ||
  [p.invoice_number,p.buyer_name,...(p.candidate_numbers ?? [])].some(v=>v?.includes(saleQuery.value.trim()))));
async function refresh() {
  saleQuery.value = "";
  reset();
  stock.value = undefined;
  await loadProfile();
  if (!alive) return;
  await list();
  if (!alive) return;
  await readStorage();
  if (!alive) return;
  await readStock();
}
async function readStock() {
  stock.value = undefined;
  if (!s.profile) await loadProfile();
  const data = await api.stock(date.value);
  if (data.company_id !== props.id || data.pricing_date !== date.value) throw Error("公司或日期不符，请重新读取");
  stock.value = data;
}
void run(()=>start(refresh));
</script>

<template>
  <section class="draft-desk" :aria-busy="s.busy">
    <p v-if="s.remote" class="overview-notice">服务器来源只读，请选择本地公司管理档案和单票草稿。</p>
    <template v-else>
      <div v-if="s.busy" role="status">处理中…</div>
      <div v-if="s.error" role="alert" class="overview-notice overview-notice--warn">{{ s.error }}</div>
      <div
        v-if="storage && storage.max_level !== 'normal'"
        class="overview-notice"
        :class="storageBlocked ? 'overview-notice--danger' : 'overview-notice--warn'"
        :role="storageBlocked ? 'alert' : 'status'"
        data-testid="invoicing-storage-notice"
      >
        <template v-if="storageBlocked">
          开票状态文件已达 2 MiB 上限，写入已被拒绝：{{ storageText }}。
        </template>
        <template v-else>
          开票状态文件容量预警：{{ storageText }}。达到 2 MiB 后将拒绝写入。
        </template>
        仅「开票草稿暂存」的已确认草稿可自动归档至历史分卷，未确认计划需先核对；{{ nonArchivableHit ? "「开票核准档案」与「成本开票预估」不支持自动分卷，请及时人工整理。" : "" }}
      </div>
      <p v-else-if="storageError" class="muted">{{ storageError }}</p>
      <div v-if="s.locked" class="overview-notice overview-notice--warn">
        写入冲突或结果未知，已锁定写入。只查询原记录，不自动重发。
        <p v-if="s.checked">{{ s.locked === "profile" ? "当前档案版本 "+s.profile?.revision :
          s.detail ? "当前状态 · "+states[s.detail.status] : "未查到原计划，请核对列表" }}</p>
        <template v-if="s.checked && s.patch && s.profile">
          <p v-for="(_,id) in s.patch.buyers" :key="id">读回购方 {{ id }} · {{ s.profile.buyers[id] || '未登记' }}</p>
          <p v-for="(_,key) in s.patch.items" :key="key">读回品目 {{ key }} · {{ mappingText(s.profile.items[key]) }}</p>
        </template>
        <button :disabled="s.busy" @click="run(recover)">重新查询结果</button>
        <button v-if="s.checked" :disabled="s.busy" @click="acknowledge(); stock=undefined; void readStorage()">已核对，返回工作台</button>
      </div>
      <fieldset :disabled="s.busy || !!s.locked">
        <div class="draft-actions">
          <label>计划状态
            <select v-model="s.filter" @change="saleQuery='';run(list)">
              <option value="">全部</option>
              <option v-for="(label,key) in states" :key="key" :value="key">{{ label }}</option>
            </select>
          </label>
          <input v-if="!s.filter && s.plans.length" v-model="saleQuery" placeholder="用销项票号或购方查计划" aria-label="销项票号或购方">
          <button @click="run(list)">刷新列表</button>
          <button @click="run(refresh)">新建单票 / 重读数据</button>
        </div>
        <p v-if="!s.filter && s.plans.some(p=>p.candidate_numbers===null)" class="muted">销项未能核对，仍可按计划记录查询。</p>
        <div v-if="visiblePlans.length" class="overview-table-wrap draft-list">
          <table class="grid" aria-label="单票计划列表">
            <thead><tr><th>日期</th><th>购方</th><th class="num">价税合计</th><th>状态</th><th>票号 / 计划标识</th><th>操作</th></tr></thead>
            <tbody><tr v-for="p in visiblePlans" :key="p.plan_hash">
              <td>{{ p.pricing_date }}</td><td>{{ p.buyer_name }}</td><td class="num">{{ p.totals.total_with_tax }}</td>
              <td>{{ states[p.status] }}</td><td>{{ p.invoice_number || p.plan_hash.slice(0,12) }}
                <div v-if="p.candidate_numbers?.length">销项候选 {{ p.candidate_numbers.length }} 张 · 请核对</div></td>
              <td><button @click="run(async()=>reset(await api.read(p.plan_hash)))">查看计划</button></td>
            </tr></tbody>
          </table>
        </div>
        <p v-else-if="!s.busy && !s.error" class="muted">当前筛选下暂无计划</p>
        <DraftProgress v-if="s.detail" :key="s.generation" :detail="s.detail" @costs="$emit('costs')" />
        <template v-else-if="!s.locked">
          <div class="draft-actions">
            <label>计划开票日<input v-model="date" type="date" @change="stock=undefined; date && run(readStock)" /></label>
            <button :disabled="!date" @click="run(readStock)">读取可开品目</button>
          </div>
          <template v-if="stock && stock.pricing_date===date && s.profile">
            <p v-if="!stock.complete" role="alert">成本来源尚未完整核验，请先核对来源。</p>
            <template v-else>
              <DraftProfile :key="'profile'+s.generation" :profile="s.profile" :stock="stock" />
              <DraftPlan :key="s.generation" :transfer="transfer" :profile="s.profile" :stock="stock" />
            </template>
          </template>
        </template>
      </fieldset>
    </template>
  </section>
</template>

<style>
.draft-desk, .draft-desk fieldset, .draft-block { display:grid; gap:14px; min-width:0; grid-template-columns:minmax(0,1fr); overflow-wrap:anywhere }
.draft-desk fieldset { border:0; padding:0; margin:0 }
.draft-desk summary { cursor:pointer; font-weight:600 }
.draft-block { border-top:1px solid var(--line); padding:16px 0 }
.draft-actions { display:flex; flex-wrap:wrap; gap:10px; align-items:end }
.draft-fields { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(175px,100%),1fr)); gap:10px; align-items:end }
.draft-fields label, .draft-actions label { display:grid; gap:4px; font-size:13px; color:var(--muted); min-width:0 }
.draft-desk :is(input:not([type=checkbox]),select,textarea) { width:100%; min-width:0; min-height:36px; padding:6px 8px; color:var(--text); background:var(--surface); border:1px solid var(--line-strong); border-radius:4px }
.draft-desk .num { text-align:right; font-variant-numeric:tabular-nums }
.draft-desk .overview-table-wrap { overflow:auto; position:relative }
.draft-desk .grid { white-space:nowrap; width:100% }
.draft-desk .grid input:not([type=checkbox]) { min-width:104px }
.draft-list { max-height:230px }
.draft-id { font:12.5px Consolas,"SFMono-Regular",monospace; overflow-wrap:anywhere }
.draft-desk .blocked { color:var(--red) }
.draft-desk .draft-row { background:var(--surface-2); padding:12px; border-radius:4px; display:grid; gap:10px; min-width:0 }
</style>
