<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import { ApiError, request } from "../api/client";
import { errorText } from "../format";
import WsModal from "./WsModal.vue";

interface Difference {
  name: string; action: string; current: string; target: string;
}
interface Preview {
  status: "none" | "blocked" | "ready" | "consistent" | "restored";
  message: string; batch: string; name: string; absent: boolean; plan_hash: string; files: Difference[];
}
const props = defineProps<{ endpoint: string; title: string; pending: string; dirty: boolean }>();
const emit = defineEmits<{ close: []; pending: [batch: string]; refresh: [name: string, absent: boolean] }>();
const preview = ref<Preview>();
const checked = ref(false);
const busy = ref(false);
const saving = ref(false);
const failure = ref("");
let disposed = false;
onBeforeUnmount(() => { disposed = true; });

async function load() {
  if (busy.value || saving.value) return;
  busy.value = true;
  checked.value = false;
  preview.value = undefined;
  failure.value = "";
  const batch = props.pending;
  try {
    const result = await request<Preview>(props.endpoint + (batch ? "?batch=" + encodeURIComponent(batch) : ""));
    if (disposed) return;
    if (batch && result.batch !== batch) {
      if (result.status === "blocked") emit("pending", "");
      throw Error("无法确认原批次，请核查当前文件。");
    }
    preview.value = result;
    if (batch && result.status === "ready") {
      emit("pending", "");
      failure.value = "文件仍有差异，请重新核对剩余操作。";
    }
  } catch (cause) {
    failure.value = errorText(cause);
  } finally {
    busy.value = false;
  }
}

async function restore() {
  const plan = preview.value;
  if (props.pending || props.dirty || saving.value || !checked.value || plan?.status !== "ready" || !plan.plan_hash) return;
  saving.value = true;
  checked.value = false;
  failure.value = "";
  // 先把批次交给公司页。失联或切走后只查询该批次，不能沿用之前的确认。
  emit("pending", plan.batch);
  try {
    const result = await request<Preview>(props.endpoint, {
      method: "POST", body: { confirm: true, plan_hash: plan.plan_hash }, timeoutMs: 60000,
    });
    if (disposed) return;
    if (result.status !== "restored" || result.batch !== plan.batch || result.name !== plan.name || result.absent !== plan.absent)
      throw Error("恢复回执与预览不符");
    emit("refresh", result.name, result.absent);
  } catch (cause) {
    if (disposed) return;
    preview.value = undefined;
    if (cause instanceof ApiError && cause.status >= 400 && cause.status < 500) {
      emit("pending", "");
      failure.value = errorText(cause);
    } else failure.value = "恢复结果待核对，请查询本批次。系统不会重复提交。";
  } finally {
    saving.value = false;
  }
}
onMounted(load);
</script>

<template>
  <WsModal title="核对配套文件" :subtitle="title" :closable="!saving" @close="emit('close')">
    <div class="voucher-recovery">
      <p v-if="failure" class="banner banner--error" role="alert">{{ failure }}</p>
      <p v-if="busy" role="status">正在核对审核表与两份配套文件…</p>
      <template v-if="preview">
        <strong v-if="preview.name">{{ preview.name }}</strong>
        <p :class="{ 'banner banner--error': preview.status === 'blocked' }">{{ preview.message }}</p>
        <template v-if="preview.status === 'ready'">
          <p>以下文件由本公司各期草稿共用。仅处理标出的差异，审核表、审批和导出记录保持原样。</p>
          <section v-for="file in preview.files" :key="file.name" :class="{ changed: file.action !== '保留' }">
            <strong>{{ file.name.replace(/\.json$/, "") }}</strong> · {{ file.action }}
            <div class="recovery-values">
              <div><small>当前</small>{{ file.current }}</div>
              <div><small>恢复后</small>{{ file.target }}</div>
            </div>
            <small v-if="file.action === '替换' && file.current === file.target">摘要相同，但保存的内容有变化，请先核对原文件。</small>
          </section>
          <p v-if="preview.files.some(file => file.action === '撤下')">撤下后，草稿目录将不再有该文件。原内容仍保留在本批次的配套备份中。</p>
          <p v-if="dirty" class="banner banner--note">还有未保存的修改，请先留存并处理修改后再恢复。</p>
          <label v-else><input v-model="checked" type="checkbox" :disabled="saving"> 我已核对公司、审核表和上述变更</label>
        </template>
      </template>
      <div class="toolbar">
        <button type="button" :disabled="saving" @click="emit('close')">关闭</button>
        <button v-if="preview?.status === 'ready'" type="button" class="primary" :aria-busy="saving"
          :disabled="!checked || dirty || saving || !!pending" @click="restore">确认恢复配套文件</button>
        <button v-else-if="preview?.status === 'consistent' && !dirty" type="button" class="primary"
          @click="emit('refresh', preview.name, preview.absent)">重新读取草稿</button>
        <button v-else type="button" :disabled="busy" :aria-busy="busy" @click="load">{{ pending ? "查询恢复结果" : "重新核对" }}</button>
      </div>
    </div>
  </WsModal>
</template>

<style scoped>
.voucher-recovery { display:grid; gap:14px; overflow-wrap:anywhere; }
.voucher-recovery p { margin:0; }
.voucher-recovery section { border:1px solid var(--line); padding:12px; border-radius:10px; background:var(--surface-2); }
.voucher-recovery .changed { border-inline-start:3px solid var(--amber); }
.voucher-recovery small { display:block; color:var(--muted); font-variant-numeric:tabular-nums; }
.recovery-values { margin-top:8px; display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:12px; }
.voucher-recovery .toolbar { display:flex; justify-content:flex-end; gap:8px; flex-wrap:wrap; }
@media(max-width:540px) { .recovery-values { grid-template-columns:1fr; } }
</style>
