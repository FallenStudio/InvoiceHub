<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import { request } from "../api/client";
import { errorText } from "../format";
import { formatBytes } from "../settingsHelpers";
import WsModal from "./WsModal.vue";

type Kind = "metadata" | "workbooks";
interface Summary { count: number; bytes: number }
interface Inventory {
  kind: Kind; page: number; pages: number; structure_issues: number; more: boolean;
  partial: boolean; warnings: string[]; active: boolean;
  metadata: Summary; workbooks: Summary;
  items: { workbook: string; modified: string; bytes: number; active: boolean; problem: string }[];
}
const props = defineProps<{ endpoint: string; title: string; files: {name: string}[] }>();
const emit = defineEmits<{ close: []; history: [name: string] }>();
const view = ref<Inventory>();
const jump = ref(1);
const loading = ref(false);
const failure = ref("");
const size = (n: number) => n ? formatBytes(n) : "0 B";
const kinds = { metadata: "配套文件", workbooks: "审核表" };
let disposed = false;
onBeforeUnmount(() => { disposed = true; });

function period(name: string) {
  if (!name) return "期间待核实";
  const [,from,to] = name.replace(".xlsx", "").split("_");
  return from === to ? from : from + " 至 " + to;
}

async function load(kind: Kind = "metadata", page = 1) {
  if (loading.value) return;
  loading.value = true;
  failure.value = "";
  try {
    const result = await request<Inventory>(props.endpoint + "?kind=" + kind + "&page=" + page, {timeoutMs: 60000});
    if (!disposed) {
      view.value = result;
      jump.value = result.page;
    }
  } catch (cause) {
    view.value = undefined;
    failure.value = errorText(cause);
  } finally {
    loading.value = false;
  }
}
onMounted(() => load());
</script>

<template>
  <WsModal title="备份空间与历史" :subtitle="title" @close="emit('close')">
    <div class="archive" :aria-busy="loading">
      <div class="archive-head">
        <div v-if="view">{{ view.partial ? '已统计' : '备份合计' }} <strong>{{ size(view.metadata.bytes + view.workbooks.bytes) }}</strong></div>
        <span v-else>只读核查</span>
        <button type="button" :disabled="loading" @click="load(view?.kind)">重新统计</button>
      </div>
      <p v-if="loading" role="status">正在核查本公司备份…</p>
      <p v-if="failure" class="banner banner--error" role="alert">{{ failure }}</p>
      <template v-if="view">
        <div class="categories">
          <button v-for="(label,kind) in kinds" :key="kind" type="button" :aria-pressed="view.kind === kind"
            :disabled="loading" @click="load(kind)">
            <b>{{ label }} · {{ view[kind].count }} {{ kind === 'metadata' ? '批' : '份' }}</b>
            <span>{{ size(view[kind].bytes) }}</span>
          </button>
        </div>
        <p v-for="warning in view.warnings" :key="warning" class="banner banner--note">{{ warning }}</p>
        <p v-if="view.structure_issues" class="banner banner--note">{{ kinds[view.kind] }}有 {{ view.structure_issues }} 项文件或清单异常，请先核对并保留原件。</p>
        <p v-if="view.active" class="banner banner--note">请保留与当前核对记录关联的备份，先在凭证页核对配套文件。</p>
        <p class="muted">{{ view.kind === 'metadata' ? '当前关联和清单异常优先显示。按页核验内容，时间为最后修改时间。' : '优先列出异常项。审核表仅统计大小，不核验内容。' }}</p>
        <p v-if="!view.items.length">{{ view.partial ? '当前没有可列出的记录。' : '暂无' + kinds[view.kind] + '备份。' }}</p>
        <ul v-else>
          <li v-for="(item,i) in view.items" :key="i">
            <div>
              <strong>{{ period(item.workbook) }}</strong>
              <span v-if="item.active" class="active-record">当前关联</span>
              <small>{{ item.modified || '修改时间未知' }}</small>
            </div>
            <strong v-if="item.problem" class="check--failed">{{ item.problem }}</strong>
            <span v-else-if="view.kind === 'metadata'">内容与清单一致</span>
            <button v-else-if="files.some(f => f.name === item.workbook)" type="button" class="source-link"
              :disabled="loading" @click="emit('history', item.workbook)">核查同名备份</button>
            <span v-else>未列出当前表</span>
            <span class="bytes">{{ item.problem && !item.bytes ? '—' : size(item.bytes) }}</span>
          </li>
        </ul>
        <div v-if="view.page > 1 || view.more" class="pages">
          <button type="button" :disabled="loading || view.page <= 1" @click="load(view.kind,view.page-1)">上一页</button>
          <form @submit.prevent="load(view.kind, jump)">
            <input v-model.number="jump" type="number" required min="1" :max="view.pages" aria-label="备份页码" :disabled="loading">
            / {{ view.pages }} 页
            <button type="submit" :disabled="loading || jump === view.page">跳转</button>
          </form>
          <button type="button" :disabled="loading || !view.more" @click="load(view.kind,view.page+1)">下一页</button>
        </div>
        <p class="muted">建议保留各期最近的完整备份、待核对资料和已导出凭证的依据。这里只统计文件大小，不会删除或恢复文件。</p>
      </template>
    </div>
  </WsModal>
</template>

<style scoped>
.archive { display:grid; gap:14px; overflow-wrap:anywhere; font-variant-numeric:tabular-nums; }
.archive p, ul { margin:0; }
ul { padding:0; }
.archive .banner { padding:10px 12px; line-height:1.5; }
.archive-head, .pages { display:flex; gap:10px; align-items:center; justify-content:space-between; }
.archive-head strong { font-size:1.3em; margin-left:6px; }
.categories { display:grid; gap:8px; grid-template-columns:repeat(2,minmax(0,1fr)); }
.categories button { display:grid; gap:4px; text-align:left; background:var(--surface); padding:12px; white-space:normal; height:auto; }
.categories button[aria-pressed=true] { border-color:var(--primary); background:var(--surface-2); box-shadow:inset 0 -3px var(--primary); }
.categories span, small { display:block; color:var(--muted); }
li { display:grid; align-items:center; grid-template-columns:1.3fr 1fr auto; border-top:1px solid var(--line); gap:8px; padding:10px 0; }
.active-record { margin-left:6px; color:var(--amber); }
.bytes { text-align:right; min-width:68px; }
.pages { flex-wrap:wrap; }
.pages input { width:5em; }
@media(max-width:540px) {
  .pages form { order:1; width:100%; text-align:center; }
  li { grid-template-columns:minmax(0,1fr) auto; gap:4px; }
  .bytes { grid-column:2; grid-row:1; }
  li button { justify-self:start; }
}
</style>
