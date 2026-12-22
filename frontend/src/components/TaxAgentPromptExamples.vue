<script setup lang="ts">
import { nextTick, ref } from "vue";
import { copyTextToClipboard } from "../settingsHelpers";
import {
  getTaxAgentPromptText,
  TAX_AGENT_PROMPT_EXAMPLES,
  type TaxAgentPromptExample,
  type TaxPromptMode,
} from "../taxKbPrompts";
import { toast } from "../toast";

// Shared "试试这样用" prompt examples for Settings › Agent & MCP and Tax Knowledge Base (TAX-06).
// Deliberately accepts NO companyName / taxId / amount props so copied prompts remain 100% PII-free,
// and uses ZERO <code>, <pre>, or v-html to satisfy WORKSPACE_UI_STANDARD & Settings de-noising rules.
withDefaults(
  defineProps<{
    compact?: boolean;
  }>(),
  {
    compact: false,
  },
);

const mode = ref<TaxPromptMode>("guided");
const copiedId = ref("");
const statusNotice = ref("");
const fallbackTitle = ref("");
const fallbackText = ref("");
const fallbackArea = ref<HTMLTextAreaElement | null>(null);

function switchMode(next: TaxPromptMode): void {
  mode.value = next;
  copiedId.value = "";
  statusNotice.value = "";
  fallbackTitle.value = "";
  fallbackText.value = "";
}

async function copyExample(example: TaxAgentPromptExample): Promise<void> {
  const text = getTaxAgentPromptText(example, mode.value);
  fallbackTitle.value = "";
  fallbackText.value = "";
  try {
    await copyTextToClipboard(text);
    copiedId.value = example.id;
    statusNotice.value = `已复制「${example.title}」提问模板，请直接粘贴发送给已配对的 WorkBuddy、Codex 或 Claude Code。`;
    toast(`已复制「${example.title}」提问`);
  } catch {
    copiedId.value = "";
    fallbackTitle.value = example.title;
    fallbackText.value = text;
    statusNotice.value = "自动复制失败，请手动选中下方文本框中的提问内容后复制。";
    await nextTick();
    fallbackArea.value?.focus();
    fallbackArea.value?.select();
  }
}

function closeFallback(): void {
  fallbackTitle.value = "";
  fallbackText.value = "";
  statusNotice.value = "";
}
</script>

<template>
  <article
    class="tax-prompt-examples"
    :class="compact ? 'tax-prompt-examples--compact' : 'settings-card'"
    aria-label="试试这样用：财税固定提问示例"
  >
    <div class="settings-card__head settings-card__head--split">
      <div>
        <h4>试试这样用 · 财税固定提问示例</h4>
        <p>一键复制整句粘贴给 WorkBuddy、Codex 或 Claude Code。模板均为通用脱敏问法，绝不自动拼入公司名、税号或金额。</p>
      </div>
      <div class="period-segment" role="group" aria-label="提问词详细程度">
        <button
          type="button"
          :aria-pressed="mode === 'guided'"
          @click="switchMode('guided')"
        >附带双路核验指令</button>
        <button
          type="button"
          :aria-pressed="mode === 'concise'"
          @click="switchMode('concise')"
        >简洁问法</button>
      </div>
    </div>

    <p v-if="statusNotice" class="overview-notice" role="status">{{ statusNotice }}</p>

    <div v-if="fallbackText" class="tax-prompt-examples__fallback" role="region" aria-label="手动复制提问文本">
      <div class="tax-prompt-examples__fallback-head">
        <strong>手动复制：{{ fallbackTitle }}</strong>
        <button type="button" class="ghost" @click="closeFallback">收起</button>
      </div>
      <textarea
        ref="fallbackArea"
        readonly
        rows="4"
        aria-label="手动复制提问内容"
        :value="fallbackText"
      />
    </div>

    <div class="tax-prompt-examples__grid">
      <section
        v-for="example in TAX_AGENT_PROMPT_EXAMPLES"
        :key="example.id"
        class="tax-prompt-examples__item"
        :data-prompt-id="example.id"
      >
        <div class="tax-prompt-examples__item-head">
          <span class="tag">{{ example.tag }}</span>
          <strong>{{ example.title }}</strong>
        </div>
        <p class="muted tax-prompt-examples__summary">{{ example.summary }}</p>
        <p class="tax-prompt-examples__preview">{{ getTaxAgentPromptText(example, mode) }}</p>
        <div class="ws-row-actions">
          <button
            type="button"
            :class="copiedId === example.id ? 'primary' : 'ghost'"
            @click="copyExample(example)"
          >{{ copiedId === example.id ? "已复制提问" : "复制提问" }}</button>
        </div>
      </section>
    </div>
  </article>
</template>

<style scoped>
.tax-prompt-examples {
  min-width: 0;
}

.tax-prompt-examples--compact {
  display: grid;
  gap: 10px;
  padding: 12px 14px;
  border: 1px solid var(--line);
  border-radius: 4px;
  background: var(--surface);
}

.tax-prompt-examples__grid {
  display: grid;
  gap: 10px;
  grid-template-columns: repeat(auto-fit, minmax(min(260px, 100%), 1fr));
  min-width: 0;
}

.tax-prompt-examples__item {
  display: grid;
  gap: 8px;
  align-content: start;
  padding: 12px;
  border: 1px solid var(--line);
  border-radius: 4px;
  background: var(--surface-2);
  min-width: 0;
}

.tax-prompt-examples__item-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 8px;
  min-width: 0;
}

.tax-prompt-examples__item-head strong {
  font-size: 13.5px;
  line-height: 1.35;
  overflow-wrap: anywhere;
}

.tax-prompt-examples__summary {
  margin: 0;
  font-size: 12px;
  line-height: 1.45;
  overflow-wrap: anywhere;
}

.tax-prompt-examples__preview {
  margin: 0;
  padding: 8px 10px;
  border: 1px solid var(--line);
  border-radius: 4px;
  background: var(--surface);
  color: var(--ink);
  font-size: 12px;
  line-height: 1.5;
  overflow-wrap: anywhere;
}

.tax-prompt-examples__fallback {
  display: grid;
  gap: 8px;
  padding: 10px 12px;
  border: 1px solid var(--line);
  border-radius: 4px;
  background: var(--surface-2);
  min-width: 0;
}

.tax-prompt-examples__fallback-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.tax-prompt-examples__fallback textarea {
  width: 100%;
  box-sizing: border-box;
  resize: vertical;
  font: inherit;
  font-size: 12.5px;
  line-height: 1.5;
  overflow-wrap: anywhere;
}
</style>
