<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import { request } from "../api/client";
import { errorText } from "../format";
import type { Command, Review } from "./VoucherReview.vue";
import WsModal from "./WsModal.vue";

interface Candidate {
  file: string; revision: string; modified: string; month: string; number: string; approval: string;
  flag: string; reason: string; correction: string; result: string; count: number;
  recent: Pick<Review["events"][number], "action" | "note" | "time">[];
  changes: Review["auto_changes"]; restriction: string;
}
interface Page { page: number; total: number; more: boolean; items: Candidate[]; warnings: string[]; source_error: string }
const props = defineProps<{
  endpoint: string; title: string; file: string; revision: string; month: string; number: string;
  approval: string; review: Review; saving: boolean; locked: boolean; error: string;
}>();
const emit = defineEmits<{ close: []; submit: [value: Command]; clear: [] }>();
const history = ref(false);
const page = ref<Page>();
const loading = ref(false);
const failure = ref("");
const selected = ref<Candidate>();
const confirming = ref(false);
const note = ref("");
let generation = 0;
function choose(item?: Candidate) {
  selected.value = item;
  confirming.value = false;
  note.value = "";
  emit("clear");
}
async function load(backups: boolean, index = 1) {
  if (props.saving) return;
  const mine = ++generation;
  history.value = backups;
  page.value = undefined;
  choose();
  failure.value = "";
  loading.value = true;
  const query = new URLSearchParams({month: props.month, number: props.number, revision: props.revision,
    history: String(backups), page: String(index)});
  try {
    const data = await request<Page>(props.endpoint + "/versions?" + query);
    // 切换来源后迟到的旧分页不能替换当前选中版本。
    if (mine === generation) page.value = data;
  } catch (cause) {
    if (mine === generation) failure.value = errorText(cause);
  } finally {
    if (mine === generation) loading.value = false;
  }
}
function submit() {
  const item = selected.value;
  if (!item || item.restriction || !confirming.value || !note.value.trim() || props.locked || props.saving) return;
  emit("submit", {action: "restore", note: note.value.trim(), version: {
    file: item.file, revision: item.revision, history: history.value, confirm: true,
  }});
}
onMounted(() => load(false));
onBeforeUnmount(() => { generation++; });
</script>

<template>
  <WsModal title="版本对照" :subtitle="title" :closable="!saving" wide @close="emit('close')">
    <section class="versions">
      <div class="toolbar">
        <button type="button" :aria-pressed="!history" :disabled="saving" @click="load(false)">其他草稿</button>
        <button type="button" :aria-pressed="history" :disabled="saving" @click="load(true)">历史备份</button>
        <button type="button" :disabled="saving || loading" @click="load(history)">重新核对</button>
      </div>
      <p>当前表　{{ file }} · {{ approval || "待审核" }}</p>
      <p v-if="review.flag || review.correction">{{ review.flag || "更正记录" }} · {{ review.reason }}</p>
      <p v-if="loading" role="status">正在查找同一笔业务…</p>
      <p v-if="failure" role="alert" class="banner banner--error">{{ failure }}</p>
      <template v-if="page">
        <p v-if="page.source_error" role="alert">{{ page.source_error }}</p>
        <p v-for="warning in page.warnings" :key="warning" role="alert">{{ warning }}</p>
        <div v-if="page.more || page.page > 1" class="toolbar">
          <button type="button" :disabled="saving || page.page === 1" @click="load(history, page.page-1)">上一页</button>
          共 {{ page.total }} 份文件 · 第 {{ page.page }} 页
          <button type="button" :disabled="saving || !page.more" @click="load(history, page.page+1)">下一页</button>
        </div>
        <p v-if="!page.items.length" class="muted">{{ page.total ? "本页没有可唯一匹配的记录。" : history ? "还没有备份。重新生成或恢复前会备份当前表。" : "没有其他草稿，可切换到历史备份。" }}</p>
        <div v-else class="comparison">
          <nav aria-label="选择对照版本">
            <button v-for="item in page.items" :key="item.file" type="button" :disabled="saving"
              :aria-pressed="selected === item" @click="choose(item)">
              <strong>{{ item.modified.replace("T"," ") }} · 记-{{ item.number }}</strong>
              <span>{{ item.file }}</span>
              <span>{{ item.flag || (item.correction ? "更正记录" : item.approval || "待审核") }} · {{ item.changes.length ? item.changes.length + " 处差异" : "分录一致" }}</span>
            </button>
          </nav>
          <div v-if="selected" class="details">
            <strong>{{ selected.month }} · 记-{{ selected.number }} · {{ selected.approval || "待审核" }}</strong>
            <p v-if="selected.reason">{{ selected.flag || "更正原因" }} · {{ selected.reason }}</p>
            <p v-if="selected.result">处理结果 · {{ selected.result }}</p>
            <table v-if="selected.changes.length" class="grid" aria-label="版本差异">
              <thead><tr><th>变更项</th><th>所选版本</th><th>当前草稿</th></tr></thead>
              <tbody><tr v-for="d in selected.changes" :key="d.field"><td>{{ d.field }}</td><td>{{ d.before || "—" }}</td><td>{{ d.after || "—" }}</td></tr></tbody>
            </table>
            <details v-if="selected.count"><summary>复核记录 {{ selected.count }} 条 · 最近 {{ selected.recent.length }} 条</summary>
              <p v-for="(event,i) in selected.recent" :key="i">{{ event.time.slice(0,19).replace("T"," ") }}　{{ event.action }}　{{ event.note }}</p>
            </details>
            <p v-if="selected.restriction" role="status">仅供对照 · {{ selected.restriction }}</p>
            <button v-else-if="!confirming" type="button" :disabled="locked" @click="confirming=true">采用所选分录</button>
            <template v-else>
              <p>先备份当前审核表，再替换本张的日期和分录。保留本张历史及问题，清空审核结论。其他凭证和所选文件不变。</p>
              <label>恢复说明<textarea v-model="note" rows="2" maxlength="500" :disabled="saving" aria-label="恢复说明" /></label>
              <div class="toolbar">
                <button type="button" :disabled="saving" @click="confirming=false">取消恢复</button>
                <button type="button" class="primary" :disabled="saving || locked || !note.trim()" @click="submit">确认恢复本张</button>
              </div>
            </template>
          </div>
          <p v-else class="muted">请选择一份文件，查看分录和复核记录。</p>
        </div>
      </template>
      <p v-if="error" role="alert" class="banner banner--error">{{ error }}</p>
      <div class="toolbar end"><button type="button" :disabled="saving" @click="emit('close')">返回凭证</button></div>
    </section>
  </WsModal>
</template>

<style scoped>
.versions { font-size:14px; overflow-wrap:anywhere; }
.versions p, details { margin:10px 0; }
.comparison { display:grid; grid-template-columns:minmax(260px,34%) minmax(0,1fr); gap:20px; border-top:1px solid var(--line); padding-top:12px; }
nav { display:grid; gap:8px; align-content:start; min-width:0; max-height:42vh; overflow:auto; }
.versions nav button { display:grid; gap:5px; text-align:left; justify-content:stretch; white-space:normal; overflow-wrap:anywhere; height:auto; padding:10px; min-width:0; font-size:13px; }
.versions button[aria-pressed=true] { border-color:var(--text); background:var(--surface-2); box-shadow:inset 3px 0 var(--text); }
.versions .grid { width:100%; table-layout:fixed; margin-top:10px; min-width:0; }
.versions .grid :is(td,th) { white-space:normal; overflow-wrap:anywhere; padding:8px 5px; }
.versions textarea { width:100%; box-sizing:border-box; background:var(--surface); color:var(--text); border:1px solid var(--line); border-radius:5px; padding:8px; margin:6px 0; }
.end { justify-content:flex-end; margin-top:16px; }
@media(max-width:760px) { .comparison { grid-template-columns:minmax(0,1fr); gap:12px; } nav { max-height:24vh; } }
</style>
