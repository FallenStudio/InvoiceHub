<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { request } from "../api/client";
import { errorText } from "../format";
import { TEMPORARY_API, type TemporarySettings } from "../temporary";
import { toast } from "../toast";

const props = defineProps<{
  settings: TemporarySettings | null;
  error?: string;
}>();
const emit = defineEmits<{ updated: [settings: TemporarySettings] }>();

const savedLimit = computed(() => props.settings?.batch_limit ?? 20);
const savedAutoOpen = computed(() => props.settings?.auto_open ?? true);

const batchLimit = ref(savedLimit.value);
const autoOpen = ref(savedAutoOpen.value);
const dirty = computed(() => Number(batchLimit.value) !== savedLimit.value || autoOpen.value !== savedAutoOpen.value);
const busy = ref(false);
const actionError = ref("");
const actionNotice = ref("");

watch(
  () => [savedLimit.value, savedAutoOpen.value] as const,
  ([nextLimit, nextAuto], prev) => {
    const prevLimit = prev?.[0] ?? 20;
    const prevAuto = prev?.[1] ?? true;
    const wasDirty = Number(batchLimit.value) !== prevLimit || autoOpen.value !== prevAuto;
    if (!wasDirty) {
      batchLimit.value = nextLimit;
      autoOpen.value = nextAuto;
    }
  },
  { immediate: true },
);

async function save(): Promise<void> {
  if (busy.value || !dirty.value) return;
  const limit = Number(batchLimit.value);
  if (!Number.isInteger(limit) || limit < 1 || limit > 50) {
    actionError.value = "每批文件上限须为 1 到 50 之间的整数。";
    return;
  }
  busy.value = true;
  actionError.value = "";
  actionNotice.value = "";
  try {
    const response = await request<{ settings: TemporarySettings }>(`${TEMPORARY_API}/settings`, {
      method: "PUT",
      body: { batch_limit: limit, auto_open: autoOpen.value },
    });
    batchLimit.value = response.settings.batch_limit;
    autoOpen.value = response.settings.auto_open;
    emit("updated", response.settings);
    actionNotice.value = "临时识别设置已保存。";
    toast("临时识别设置已保存");
  } catch (cause) {
    actionError.value = errorText(cause) || "保存临时识别设置失败";
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <section class="settings-panel" aria-label="临时识别设置">
    <div class="settings-panel__head">
      <h3>临时识别</h3>
      <p>识别少量文件，保持当前发票档案不变。</p>
    </div>

    <p v-if="error" class="banner banner--error" role="alert">读取临时识别设置失败：{{ error }}</p>
    <p v-if="actionError" class="banner banner--error" role="alert">{{ actionError }}</p>
    <p v-else-if="actionNotice" class="banner banner--ok" role="status">{{ actionNotice }}</p>

    <form class="settings-card settings-temp-form" @submit.prevent="save">
      <label class="field settings-temp-form__limit">
        <span>每批文件上限</span>
        <input v-model.number="batchLimit" type="number" min="1" max="50" required :disabled="busy">
        <small class="muted">可设置 1–50 个，每个文件不超过 32 MB。</small>
      </label>
      <label class="settings-checkbox">
        <input v-model="autoOpen" type="checkbox" :disabled="busy">
        <span>
          识别完成后自动打开结果
          <small class="muted settings-checkbox__hint">关闭后仍会保留记录，可从临时识别“查看历史”打开。</small>
        </span>
      </label>
      <p class="overview-notice">
        <span>最多保留 200 条历史，可逐条重命名或删除。删除记录不影响原文件；原文件移动、删除或发生变化后，历史结果不可查看。</span>
      </p>
      <div class="actions">
        <button type="submit" class="primary" :disabled="busy || !dirty" :aria-busy="busy">
          {{ busy ? "保存中…" : "保存设置" }}
        </button>
      </div>
    </form>
  </section>
</template>
