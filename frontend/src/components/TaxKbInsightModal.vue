<script setup lang="ts">
import { ref, watch } from "vue";
import { extractTaxKbError, type TaxKbInsight, useTaxKbStore } from "../stores/taxKb";
import { toast } from "../toast";
import WsModal from "./WsModal.vue";

const props = withDefaults(
  defineProps<{
    open: boolean;
    docId: string;
    docTitle: string;
    existingInsight?: TaxKbInsight | null;
  }>(),
  { existingInsight: null },
);

const emit = defineEmits<{
  close: [];
  saved: [];
}>();

const store = useTaxKbStore();

const jsonText = ref("");
const reviewStatus = ref<"ai_draft" | "human_reviewed">("ai_draft");
const pinDocument = ref(true);
const formError = ref("");
const formReasons = ref<string[]>([]);

function defaultPayloadJson(): string {
  const cur = props.existingInsight;
  const seed = cur
    ? {
        one_sentence: cur.one_sentence,
        applicability_checklist: cur.applicability_checklist,
        action_steps: cur.action_steps,
        pitfalls: cur.pitfalls,
        cpa_notes: cur.cpa_notes,
        model_version: cur.model_version,
        prompt_version: cur.prompt_version,
      }
    : {
        one_sentence: "请填写一句话政策核心要点（禁含公司名/税号）",
        applicability_checklist: ["核对纳税人资格条件"],
        action_steps: [
          {
            text: "按原文条款核对适用条件并留存备查资料",
            clause_ref: "第一条",
          },
        ],
        pitfalls: [],
        cpa_notes: [],
        model_version: "external-agent",
        prompt_version: "k1.5-v1",
      };
  return JSON.stringify(seed, null, 2);
}

watch(
  () => [props.open, props.docId],
  ([open]) => {
    if (!open) return;
    formError.value = "";
    formReasons.value = [];
    jsonText.value = defaultPayloadJson();
    reviewStatus.value = props.existingInsight?.review_status === "human_reviewed" ? "human_reviewed" : "ai_draft";
    pinDocument.value = true;
  },
  { immediate: true },
);

async function onSubmit(): Promise<void> {
  if (store.insightSaving) return;
  formError.value = "";
  formReasons.value = [];
  let parsed: Record<string, unknown>;
  try {
    const raw = JSON.parse(jsonText.value) as unknown;
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
      formError.value = "导读卡 JSON 必须是对象。";
      return;
    }
    parsed = raw as Record<string, unknown>;
  } catch {
    formError.value = "导读卡 JSON 解析失败，请检查括号与引号格式。";
    return;
  }
  try {
    await store.saveInsight(props.docId, {
      one_sentence: String(parsed.one_sentence ?? ""),
      applicability_checklist: Array.isArray(parsed.applicability_checklist)
        ? parsed.applicability_checklist.map((item) => String(item))
        : [],
      action_steps: Array.isArray(parsed.action_steps) ? parsed.action_steps : [],
      pitfalls: Array.isArray(parsed.pitfalls) ? parsed.pitfalls : [],
      cpa_notes: Array.isArray(parsed.cpa_notes) ? parsed.cpa_notes : [],
      review_status: reviewStatus.value,
      model_version: String(parsed.model_version ?? "external-agent"),
      prompt_version: String(parsed.prompt_version ?? "k1.5-v1"),
      pin_document: pinDocument.value,
    });
    toast("已保存结构化导读卡（条款引用机检通过）");
    emit("saved");
    emit("close");
  } catch (cause) {
    const err = extractTaxKbError(cause);
    formError.value = err.message;
    formReasons.value = err.reasons;
  }
}
</script>

<template>
  <WsModal
    :open="open"
    title="导入 / 更新结构化导读卡"
    :subtitle="`目标文档：${docTitle}（每条实操步骤的 clause_ref 将与缓存原文做逐字机检）`"
    :closable="!store.insightSaving"
    wide
    @close="emit('close')"
  >
    <div class="tax-kb-modal-form">
      <div v-if="formError" class="banner banner--error" role="alert">
        <strong>{{ formError }}</strong>
        <ul v-if="formReasons.length">
          <li v-for="(reason, idx) in formReasons" :key="idx">{{ reason }}</li>
        </ul>
      </div>

      <label class="field">
        <span>复核状态</span>
        <select v-model="reviewStatus">
          <option value="ai_draft">AI 预解读草稿（仅供参考）</option>
          <option value="human_reviewed">已人工复核（仍以原文为准）</option>
        </select>
      </label>

      <label class="field">
        <span>三层结构化导读 JSON（action_steps[].clause_ref 必须真实存在于原文）</span>
        <textarea v-model="jsonText" rows="14" class="tax-kb-textarea" />
      </label>

      <label class="tax-kb-checkbox">
        <input v-model="pinDocument" type="checkbox">
        <span>同时将该政策原文钉选为本机离线常驻</span>
      </label>

      <div class="actions">
        <button
          type="button"
          class="primary"
          :disabled="store.insightSaving"
          :aria-busy="store.insightSaving"
          @click="onSubmit"
        >{{ store.insightSaving ? "校验条款引用并保存…" : "机检并保存导读卡" }}</button>
        <button type="button" class="ghost" :disabled="store.insightSaving" @click="emit('close')">取消</button>
      </div>
    </div>
  </WsModal>
</template>
