<script setup lang="ts">
import { ref, watch } from "vue";
import { request } from "../api/client";
import { errorText } from "../format";
import type { Review } from "./VoucherReview.vue";

interface Page { page: number; more: boolean; total: number; items: Review["events"] }
const props = defineProps<{ url: string; count: number; events?: Review["events"] }>();
const page = ref<Page>();
const target = ref(1);
const failure = ref("");
const loading = ref(false);
const container = ref<HTMLElement>();
function go(n: number) {
  container.value?.focus();
  target.value = n;
  retry.value++;
}
const retry = ref(0);
watch(() => [props.url, target.value, retry.value] as const, async ([url, n], _, cleanup) => {
  const controller = new AbortController();
  cleanup(() => controller.abort());
  page.value = undefined;
  failure.value = "";
  loading.value = false;
  if (!props.count) return;
  if (props.events?.length === props.count) {
    // 兼容旧服务返回的完整历史，避免向旧版本请求不存在的接口。
    const end = props.count - (n - 1) * 20;
    page.value = { page: n, total: props.count, more: end > 20,
      items: props.events.slice(Math.max(0, end - 20), end).reverse() };
    return;
  }
  loading.value = true;
  try {
    const result = await request<Page>(url + "&page=" + n, {signal: controller.signal});
    if (!controller.signal.aborted) page.value = result;
  } catch (cause) {
    if (!controller.signal.aborted) failure.value = errorText(cause);
  } finally {
    if (!controller.signal.aborted) loading.value = false;
  }
}, { immediate: true });
</script>

<template>
  <section ref="container" tabindex="-1" class="event-history" aria-label="复核记录">
    <p v-if="!count" class="muted">还没有在本页保存过修改。</p>
    <p v-else-if="loading" role="status">正在读取第 {{ target }} 页记录…</p>
    <p v-else-if="failure" role="alert" class="banner banner--error">
      {{ failure }} <button type="button" @click="go(target)">重试</button>
    </p>
    <template v-else-if="page">
      <div class="toolbar">
        <span class="muted">共 {{ page.total }} 条 · 第 {{ page.page }} 页 · 最新在前</span>
        <button v-if="page.page > 1" type="button" @click="go(page.page - 1)">较新记录</button>
        <button v-if="page.more" type="button" @click="go(page.page + 1)">更早记录</button>
      </div>
      <article v-for="(event, i) in page.items" :key="i">
        <header><strong>{{ event.action }}</strong><time :datetime="event.time">{{ event.time.slice(0,19).replace("T"," ") }}</time></header>
        <p v-if="event.note">{{ event.note }}</p>
        <div v-for="(d,j) in event.changes" :key="j" class="change">
          <span>{{ d.field }}</span><span>{{ d.before || "—" }}</span><span>→</span><b>{{ d.after || "—" }}</b>
        </div>
      </article>
    </template>
  </section>
</template>

<style scoped>
.event-history { overflow-wrap:anywhere; }
.event-history p { margin:6px 0; white-space:pre-wrap; }
.event-history header { display:flex; justify-content:space-between; flex-wrap:wrap; gap:6px; }
.event-history time, .change span:first-child { font-size:12px; color:var(--muted); }
.event-history article { padding:12px 0; border-top:1px solid var(--line); }
.change { display:grid; grid-template-columns:27% 1fr auto 1fr; gap:8px; margin-top:6px; font-variant-numeric:tabular-nums; }
</style>
