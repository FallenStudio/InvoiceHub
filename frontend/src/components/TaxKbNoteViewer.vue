<script setup lang="ts">
import { computed, ref } from "vue";
import {
  AGENT_SOURCE_LABELS,
  AUTHORITY_LABELS,
  EFFECTIVE_LABELS,
  extractTaxKbError,
  regionLabel,
  type TaxKbNoteItem,
  useTaxKbStore,
} from "../stores/taxKb";
import { parseTaxKbMarkdown, sanitizeHttpsUrl } from "../taxKbMarkdown";
import { toast } from "../toast";
import TaxKbMarkdownView from "./TaxKbMarkdownView.vue";
import WsModal from "./WsModal.vue";

const props = withDefaults(
  defineProps<{
    note: TaxKbNoteItem | null;
    loading: boolean;
    error: string;
    noteCompanyId?: string | null;
    noteCompanyName?: string | null;
    readonlyReason?: string;
  }>(),
  { noteCompanyId: null, noteCompanyName: null, readonlyReason: "" },
);

const emit = defineEmits<{
  back: [];
  edit: [note: TaxKbNoteItem];
  openCompare: [docId: string, noteId: string];
  deleted: [];
  retry: [];
}>();

const store = useTaxKbStore();
const deleteModalOpen = ref(false);
const actionError = ref("");

const isCompanyScope = computed(() => Boolean(props.noteCompanyId));
const scopeLabel = computed(() => (isCompanyScope.value ? "本公司" : "全局"));
const writeDisabled = computed(() => store.noteSaving || Boolean(props.readonlyReason));
const blocks = computed(() => parseTaxKbMarkdown(props.note?.body_md ?? ""));

async function markReviewed(): Promise<void> {
  if (!props.note || writeDisabled.value) return;
  actionError.value = "";
  const nextStatus = props.note.review_status === "human_reviewed" ? "ai_draft" : "human_reviewed";
  try {
    await store.updateNote(
      props.note.note_id,
      {
        revision: props.note.revision,
        review_status: nextStatus,
      },
      props.noteCompanyId,
    );
    toast(nextStatus === "human_reviewed" ? "已标为人工复核" : "已切回 AI 草稿态");
  } catch (cause) {
    actionError.value = extractTaxKbError(cause).message;
  }
}

function exportNoteMd(): void {
  if (!props.note) return;
  const content = props.note.raw_markdown || `${props.note.body_md || ""}\n`;
  const blob = new Blob([content], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `${props.note.note_id}.md`;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function confirmDelete(): Promise<void> {
  if (!props.note || writeDisabled.value) return;
  actionError.value = "";
  try {
    await store.deleteNote(props.note.note_id, props.noteCompanyId, props.note.revision);
    deleteModalOpen.value = false;
    toast(`已移除该${scopeLabel.value}解读笔记`);
    emit("deleted");
  } catch (cause) {
    actionError.value = extractTaxKbError(cause).message;
  }
}
</script>

<template>
  <section class="tax-kb-reader" :aria-label="`${scopeLabel}解读笔记阅读器`">
    <div class="tax-kb-reader__bar">
      <div class="tax-kb-reader__bar-left">
        <button type="button" class="ghost" @click="emit('back')">← 返回笔记列表</button>
      </div>
      <div v-if="note" class="tax-kb-reader__bar-actions">
        <button
          type="button"
          class="ghost"
          :disabled="writeDisabled"
          @click="markReviewed"
        >{{ note.review_status === "human_reviewed" ? "改回 AI 草稿" : "标为已人工复核" }}</button>
        <button type="button" class="ghost" :disabled="writeDisabled" @click="emit('edit', note)">编辑笔记</button>
        <button type="button" class="ghost" @click="exportNoteMd">导出 .md</button>
        <button
          type="button"
          class="ghost danger"
          :disabled="writeDisabled"
          @click="deleteModalOpen = true"
        >删除笔记…</button>
      </div>
    </div>

    <div v-if="loading" class="tax-kb-reader__state" aria-busy="true">
      <p class="muted">正在读取{{ scopeLabel }}解读笔记并核对引用法规新鲜度…</p>
    </div>

    <div v-else-if="error" class="tax-kb-reader__state">
      <p class="banner banner--error" role="alert">{{ error }}</p>
      <div class="actions">
        <button type="button" @click="emit('retry')">重试</button>
        <button type="button" class="ghost" @click="emit('back')">返回列表</button>
      </div>
    </div>

    <template v-else-if="note">
      <p v-if="actionError" class="banner banner--error" role="alert">{{ actionError }}</p>

      <div v-if="note.stale_refs.length" class="tax-kb-alert" role="alert">
        <strong>所引政策需要重新核对</strong>
        <ul>
          <li v-for="ref in note.stale_refs" :key="ref.doc_id">
            <span class="tag pill-danger">{{ ref.current_effective_status === null ? "暂时无法核对" : "引用已变化" }}</span>
            <span>{{ ref.title }}</span>
            <span v-if="ref.doc_no" class="muted">（{{ ref.doc_no }}）</span>
            <span class="muted">— {{ ref.reasons.join("；") }}</span>
            <button
              type="button"
              class="link"
              @click="emit('openCompare', ref.doc_id, note.note_id)"
            >对照原文核验</button>
          </li>
        </ul>
      </div>

      <div class="tax-kb-split">
        <article class="tax-kb-original" :aria-label="`${scopeLabel}解读笔记正文`">
          <header class="tax-kb-doc-head">
            <div class="tax-kb-doc-head__badges">
              <span class="tag" :class="note.review_status === 'human_reviewed' ? 'pill-ok' : 'pill-warn'">
                {{ scopeLabel }}笔记 · {{ note.review_status === "human_reviewed" ? "已人工复核" : "AI 解读草稿" }}
              </span>
              <span class="tag">{{ AGENT_SOURCE_LABELS[note.agent_source] ?? note.agent_source }}</span>
              <span class="tag">{{ regionLabel(note.region_code) }}</span>
              <span v-for="tag in note.tax_tags" :key="tag" class="tag">{{ tag }}</span>
            </div>
            <h1>{{ note.title }}</h1>
            <p class="muted tax-kb-doc-meta">
              <span>{{ note.review_label }}</span>
              <span> · 更新于 {{ note.updated_at }}</span>
              <span> · r{{ note.revision }}</span>
            </p>
          </header>

          <TaxKbMarkdownView :blocks="blocks" :interactive-clauses="false" />
        </article>

        <aside class="tax-kb-insight" aria-label="关联政策原文列表">
          <div class="tax-kb-isolation-header">
            <strong>关联官方政策原文（{{ note.related_docs.length }}）</strong>
            <p class="muted">点击任一已关联政策，可直接进入「左栏官方原文 + 右栏本篇解读笔记」同屏对照阅读。</p>
          </div>

          <div v-if="!note.related_docs.length" class="tax-kb-card">
            <p class="muted">本笔记暂未绑定具体法规 doc_id，可通过「编辑笔记」补充关联文号。</p>
          </div>

          <ul v-else class="tax-kb-rel-list">
            <li v-for="ref in note.related_docs" :key="ref.doc_id" class="tax-kb-card">
              <div class="tax-kb-doc-card__tags">
                <span v-if="ref.authority_level" class="tag" :class="ref.authority_level === 'A_STATUTE' ? 'pill-ok' : ''">
                  {{ AUTHORITY_LABELS[ref.authority_level] ?? ref.authority_level }}
                </span>
                <span v-if="ref.current_effective_status" class="tag">
                  {{ EFFECTIVE_LABELS[ref.current_effective_status] ?? ref.current_effective_status }}
                </span>
                <span class="tag">{{ ref.cached ? "本机已缓存" : "尚未缓存" }}</span>
              </div>
              <strong>{{ ref.current_title || ref.title || ref.doc_no || ref.doc_id }}</strong>
              <span v-if="ref.doc_no" class="muted">{{ ref.doc_no }}</span>
              <div class="actions">
                <button
                  type="button"
                  class="primary"
                  @click="emit('openCompare', ref.doc_id, note.note_id)"
                >对照阅读原文 + 本篇笔记</button>
                <a v-if="sanitizeHttpsUrl(ref.official_url)" class="tax-cal-card__ext"
                  :href="sanitizeHttpsUrl(ref.official_url)" target="_blank" rel="noopener noreferrer">查看官网 ↗</a>
              </div>
            </li>
          </ul>

          <p class="tax-kb-compliance-footer">
            合规声明：{{ scopeLabel }}解读笔记仅作辅助梳理参考，永不作为自动算税规则；具体口径以税务机关官方原文及主管税务机关意见为准。
          </p>
        </aside>
      </div>
    </template>

    <WsModal
      :open="deleteModalOpen"
      :title="`删除${scopeLabel}解读笔记`"
      :subtitle="isCompanyScope
        ? '删除操作仅将该公司资料夹内的笔记文件移入系统回收站（回收站不可用时拒绝永久删除），不会删除已缓存的官方政策原文。'
        : '删除操作仅移除该笔记文件（优先移入系统回收站/废纸篓），不会删除已缓存的官方政策原文。'"
      :closable="!store.noteSaving"
      @close="deleteModalOpen = false"
    >
      <div class="actions">
        <button
          type="button"
          class="danger-fill"
          :disabled="store.noteSaving"
          :aria-busy="store.noteSaving"
          @click="confirmDelete"
        >{{ store.noteSaving ? "删除中…" : "确认删除" }}</button>
        <button type="button" class="ghost" :disabled="store.noteSaving" @click="deleteModalOpen = false">取消</button>
      </div>
    </WsModal>
  </section>
</template>
