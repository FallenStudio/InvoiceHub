<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { request } from "../api/client";
import { errorText, money } from "../format";
import VoucherHistory from "./VoucherHistory.vue";
import WsModal from "./WsModal.vue";

interface Backup { file: string; revision: string; modified: string }
interface Entry {
  month: string; number: string; date: string; source: string; approval: string;
  flag: string; correction: string; reason: string; result: string; event_count: number;
  lines: { summary: string; code: string; supplier: string; debit: string; credit: string; qty: string; unit: string }[];
}
interface Page<T> { items: T[]; page: number; total: number; more: boolean; warnings?: string[] }
const props = defineProps<{ endpoint: string; title: string }>();
const emit = defineEmits<{ close: [] }>();
const backups = ref<Page<Backup>>();
const selected = ref<Backup>();
const entries = ref<Page<Entry>>();
const current = computed(() => selected.value ? entries.value : backups.value);
const keyword = ref("");
const applied = ref("");
const opened = ref<Entry>();
const loading = ref(false);
const failure = ref("");
const toolbar = ref<HTMLElement>();
let pending: AbortController | undefined;
function back() {
  // 切换详情会移除刚点击的按钮。把焦点留在弹窗内，Esc 和键盘导航仍可用。
  toolbar.value?.focus();
  pending?.abort();
  loading.value = false;
  selected.value = entries.value = opened.value = undefined;
  keyword.value = applied.value = failure.value = "";
}
async function load(page = 1, item?: Backup, query = "") {
  back();
  selected.value = item;
  keyword.value = applied.value = query;
  if (!item) backups.value = undefined;
  loading.value = true;
  pending = new AbortController();
  const { signal } = pending;
  const params = new URLSearchParams({page: String(page)});
  if (item) {
    params.set("backup", item.file);
    params.set("revision", item.revision);
    params.set("keyword", query);
  }
  const url = props.endpoint + "/backups?" + params;
  try {
    if (item) {
      const data = await request<Page<Entry>>(url, {signal});
      if (!signal.aborted) entries.value = data;
    } else {
      const data = await request<Page<Backup>>(url, {signal});
      if (!signal.aborted) backups.value = data;
    }
  } catch (cause) {
    if (!signal.aborted) failure.value = errorText(cause);
  } finally {
    if (!signal.aborted) loading.value = false;
  }
}
function historyUrl(entry: Entry, item: Backup) {
  return props.endpoint + "/events?" + new URLSearchParams({backup: item.file,
    revision: item.revision, month: entry.month, number: entry.number});
}
onMounted(() => load());
onBeforeUnmount(() => pending?.abort());
</script>

<template>
  <WsModal title="核查历史备份" :subtitle="title" wide @close="emit('close')">
    <section class="backups">
      <p class="banner banner--note">只读核查 · 仅列出同名审核表的备份。以下内容未与当期资料核对，不会覆盖原表或更改审批。</p>
      <div ref="toolbar" class="toolbar" tabindex="-1">
        <button v-if="selected" type="button" @click="back">返回备份列表</button>
        <button type="button" @click="load()">刷新备份列表</button>
        <span v-if="!selected && backups" class="muted">共 {{ backups.total }} 份 · 按修改时间倒序</span>
      </div>
      <p v-if="loading" role="status">正在读取{{ selected ? '凭证' : '备份列表' }}…</p>
      <p v-if="failure" class="banner banner--error" role="alert">{{ failure }}</p>
      <template v-if="!selected && backups">
        <p v-for="warning in backups.warnings" :key="warning" role="alert">{{ warning }}</p>
        <p v-if="!backups.total">做账草稿 / 历史 中未找到同名备份。请保留原表并检查其他归档。</p>
        <button v-for="item in backups.items" :key="item.file" class="backup-option" type="button" @click="load(1,item)">
          <strong>{{ item.modified.replace('T',' ') }}</strong>
          <span>{{ item.file }}</span><b class="source-link">查看凭证</b>
        </button>
      </template>
      <template v-if="selected">
        <p><strong>当前备份</strong>　{{ selected.file }}</p>
        <form class="toolbar" @submit.prevent="load(1, selected, keyword.trim())">
          <input v-model="keyword" type="search" aria-label="查找备份凭证" placeholder="月份、凭证号或来源">
          <button type="submit" :disabled="loading">查找</button>
          <span v-if="entries" class="muted">共 {{ entries.total }} 张</span>
        </form>
        <p v-if="entries && !entries.total">未找到凭证，请检查查找条件或选择其他备份。</p>
        <section v-for="entry in entries?.items" :key="entry.month + '#' + entry.number" class="backup-entry">
          <button type="button" :aria-expanded="opened === entry" @click="opened = opened === entry ? undefined : entry">
            <strong>{{ entry.month }} · 记-{{ entry.number }}</strong>
            <span>{{ entry.source || "来源未记录" }}</span>
            <span>{{ entry.approval || "待审核" }} · {{ entry.event_count }} 条记录 {{ opened === entry ? "−" : "＋" }}</span>
          </button>
          <template v-if="opened === entry">
            <p>记账日期　{{ entry.date }}　<strong>{{ entry.flag }}
              {{ entry.correction === 'open' ? '更正中' : entry.correction === 'closed' ? '更正已办结' : '' }}</strong></p>
            <p v-if="entry.reason">说明　{{ entry.reason }}</p>
            <p v-if="entry.result">结果　{{ entry.result }}</p>
            <div class="overview-table-wrap">
              <table class="grid" aria-label="备份分录">
                <thead><tr><th>科目编码 / 摘要</th><th class="num">借方</th><th class="num">贷方</th></tr></thead>
                <tbody><tr v-for="(line,i) in entry.lines" :key="i">
                  <td><strong>{{ line.code || "—" }}</strong> {{ line.summary }}
                    <span v-if="line.supplier || line.qty" class="muted">{{ line.supplier }} {{ line.qty }} {{ line.unit }}</span>
                  </td>
                  <td class="num">{{ line.debit ? money(line.debit) : '—' }}</td>
                  <td class="num">{{ line.credit ? money(line.credit) : '—' }}</td>
                </tr></tbody>
              </table>
            </div>
            <VoucherHistory :url="historyUrl(entry,selected)" :count="entry.event_count" />
          </template>
        </section>
      </template>
      <div v-if="current" class="toolbar pages">
        <button type="button" :disabled="current.page === 1" @click="load(current.page - 1,selected,applied)">上一页</button>
        <span>第 {{ current.page }} 页</span>
        <button type="button" :disabled="!current.more" @click="load(current.page + 1,selected,applied)">下一页</button>
      </div>
    </section>
  </WsModal>
</template>

<style scoped>
.backups { color:var(--text); font-size:14px; overflow-wrap:anywhere; }
.backups p { margin:8px 0; }
.backups .toolbar { margin:12px 0; flex-wrap:wrap; }
.backups input { max-width:100%; }
.backups .pages { justify-content:center; }
.backups .backup-option, .backup-entry > button {
  display:grid; grid-template-columns:auto 1fr auto; align-items:center; text-align:left;
  width:100%; gap:14px; padding:12px; white-space:normal; height:auto; margin:6px 0;
}
.backups button span { min-width:0; overflow-wrap:anywhere; }
.backup-entry > button[aria-expanded=true] { background:var(--surface-2); }
.backups .overview-table-wrap { max-width:100%; overflow:auto; }
.backups .grid { width:100%; table-layout:fixed; min-width:0; }
.backups .grid :is(td,th) { white-space:normal; overflow-wrap:anywhere; }
.backups .grid td span { display:block; font-size:12px; }
.backups .grid th:first-child { width:48%; }
@media (max-width:680px) {
  .backups .grid :is(td,th) { padding:7px 4px; font-size:12px; }
  .backups .grid th:first-child { width:43%; }
  .backups .backup-option, .backup-entry > button { grid-template-columns:minmax(0,1fr); gap:5px; }
}
</style>
