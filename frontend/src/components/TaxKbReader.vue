<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { copyTextToClipboard } from "../settingsHelpers";
import {
  AGENT_SOURCE_LABELS,
  AUTHORITY_LABELS,
  EFFECTIVE_LABELS,
  RELATION_LABELS,
  REVIEW_STATUS_LABELS,
  extractTaxKbError,
  regionLabel,
  type TaxKbDocumentDetailPayload,
  type TaxKbInsightStep,
  type TaxKbNoteItem,
  useTaxKbStore,
} from "../stores/taxKb";
import {
  buildTaxKbAgentPrompt,
  findClauseBlockIndex,
  parseTaxKbMarkdown,
  sanitizeHttpsUrl,
} from "../taxKbMarkdown";
import { toast } from "../toast";
import TaxKbInsightModal from "./TaxKbInsightModal.vue";
import TaxKbMarkdownView from "./TaxKbMarkdownView.vue";
import TaxKbNoteEditorModal from "./TaxKbNoteEditorModal.vue";
import WorkspaceIcon from "./WorkspaceIcon.vue";

const props = withDefaults(
  defineProps<{
    detail: TaxKbDocumentDetailPayload | null;
    loading: boolean;
    error: string;
    errorCode: string;
    pinBusy?: boolean;
    companyName?: string | null;
    companyTaxpayerLabel?: string | null;
    noteCompanyId?: string | null;
    noteCompanyName?: string | null;
    notesReadonlyReason?: string;
    initialRightTab?: "insight" | "notes";
    initialNoteId?: string;
  }>(),
  {
    pinBusy: false,
    companyName: null,
    companyTaxpayerLabel: null,
    noteCompanyId: null,
    noteCompanyName: null,
    notesReadonlyReason: "",
    initialRightTab: "insight",
    initialNoteId: "",
  },
);

const emit = defineEmits<{
  back: [];
  openDoc: [docId: string];
  togglePin: [docId: string, pinned: boolean];
  retry: [];
}>();

const store = useTaxKbStore();

const rightCollapsed = ref(false);
const mobilePane = ref<"original" | "insight">("original");
const rightTab = ref<"insight" | "notes">(props.initialRightTab);
const selectedDocNoteId = ref(props.initialNoteId);
const highlightedBlockId = ref("");
const clauseMissNote = ref("");
const selectedExcerpt = ref("");
// Default ON so ordinary users with zero MCP setup can copy once and paste straight into any AI chat;
// paired MCP users still receive doc_id + tool hints and may uncheck for a shorter prompt.
const includeFullContext = ref(true);
const insightModalOpen = ref(false);
const noteModalOpen = ref(false);
const editingNote = ref<TaxKbNoteItem | null>(null);
const rightActionError = ref("");
const rightNoteDetail = ref<TaxKbNoteItem | null>(null);
const bodyContainer = ref<HTMLElement | null>(null);
let highlightTimer: ReturnType<typeof setTimeout> | undefined;
let rightNoteTurn = 0;

const doc = computed(() => props.detail?.document ?? null);
const safeRawUrl = computed(() => sanitizeHttpsUrl(doc.value?.raw_url));
const blocks = computed(() => parseTaxKbMarkdown(doc.value?.content_md ?? ""));
const insight = computed(() => props.detail?.insight ?? null);
const relatedQa = computed(() => props.detail?.related_qa ?? []);
const revisionAlerts = computed(() => props.detail?.revision_alerts ?? []);
const relatedOutgoing = computed(() => props.detail?.relations.outgoing ?? []);
const linkedRules = computed(() => props.detail?.linked_rules ?? []);

const isCompanyNoteScope = computed(() => Boolean(props.noteCompanyId));
const noteScopeLabel = computed(() => (isCompanyNoteScope.value ? "本公司" : "全局"));
const noteWriteDisabled = computed(() => store.noteSaving || Boolean(props.notesReadonlyReason));
const docNotes = computed(() => store.docNotes);
const activeDocNoteSummary = computed(() => {
  if (!docNotes.value.length) return null;
  return docNotes.value.find((n) => n.note_id === selectedDocNoteId.value) ?? docNotes.value[0] ?? null;
});
const activeDocNoteDetail = computed(() => {
  const summary = activeDocNoteSummary.value;
  if (!summary) return null;
  if (rightNoteDetail.value && rightNoteDetail.value.note_id === summary.note_id) {
    return rightNoteDetail.value;
  }
  return summary;
});
const activeNoteBlocks = computed(() => parseTaxKbMarkdown(activeDocNoteDetail.value?.body_md ?? ""));

async function loadRightNote(noteId: string): Promise<void> {
  const turn = ++rightNoteTurn;
  const scope = props.noteCompanyId ?? null;
  if (!noteId) {
    rightNoteDetail.value = null;
    return;
  }
  const fetched = await store.fetchNote(noteId, scope);
  if (turn === rightNoteTurn && (props.noteCompanyId ?? null) === scope && fetched) {
    rightNoteDetail.value = fetched;
  }
}

const showRevisionBanner = computed(() => {
  if (!doc.value) return false;
  return revisionAlerts.value.length > 0 || doc.value.effective_status !== "VALID";
});

const reviewTone = computed(() => {
  const status = insight.value?.review_status;
  if (status === "human_reviewed") return "pill-ok";
  if (status === "stale") return "pill-danger";
  return "pill-warn";
});

watch(
  () => [doc.value?.doc_id, props.initialRightTab, props.initialNoteId, props.noteCompanyId ?? null] as const,
  async ([docId, tab, noteId, scope], prev) => {
    const prevDocId = prev?.[0];
    const prevScope = prev?.[3];
    if (docId !== prevDocId) {
      highlightedBlockId.value = "";
      clauseMissNote.value = "";
      selectedExcerpt.value = "";
      rightActionError.value = "";
      rightNoteDetail.value = null;
      mobilePane.value = "original";
      clearTimeout(highlightTimer);
    }
    if (scope !== prevScope) {
      rightNoteTurn += 1;
      rightNoteDetail.value = null;
      noteModalOpen.value = false;
      editingNote.value = null;
    }
    rightTab.value = tab || "insight";
    selectedDocNoteId.value = noteId || "";
    if (docId && (docId !== prevDocId || scope !== prevScope)) {
      if (props.notesReadonlyReason) {
        rightNoteDetail.value = null;
        return;
      }
      store.setNotesCompany(scope);
      const list = await store.loadDocNotes(docId, scope);
      if ((props.noteCompanyId ?? null) !== scope) return;
      const targetId = noteId || list[0]?.note_id || "";
      selectedDocNoteId.value = targetId;
      if (targetId) {
        void loadRightNote(targetId);
      }
    }
  },
  { immediate: true },
);

watch(
  () => selectedDocNoteId.value,
  (noteId) => {
    if (noteId && (!rightNoteDetail.value || rightNoteDetail.value.note_id !== noteId)) {
      void loadRightNote(noteId);
    }
  },
);

onBeforeUnmount(() => clearTimeout(highlightTimer));

function captureSelection(): void {
  const selection = window.getSelection?.();
  if (!selection || selection.isCollapsed) return;
  const container = bodyContainer.value;
  if (container && selection.anchorNode && !container.contains(selection.anchorNode)) return;
  const text = selection.toString().replace(/\s+/g, " ").trim();
  if (text.length >= 2) {
    selectedExcerpt.value = text.slice(0, 500);
  }
}

function clearSelectionExcerpt(): void {
  selectedExcerpt.value = "";
  window.getSelection?.()?.removeAllRanges();
}

async function copyAgentPrompt(options: {
  excerpt?: string;
  clauseRef?: string;
  question?: string;
}): Promise<void> {
  if (!doc.value) return;
  const prompt = buildTaxKbAgentPrompt({
    docId: doc.value.doc_id,
    title: doc.value.title,
    docNo: doc.value.doc_no,
    effectiveStatus: EFFECTIVE_LABELS[doc.value.effective_status] ?? doc.value.effective_status,
    authorityLevel: doc.value.authority_level,
    selectedExcerpt: options.excerpt,
    clauseRef: options.clauseRef,
    focusQuestion: options.question,
    companyName: props.companyName,
    companyTaxpayerLabel: props.companyTaxpayerLabel,
    includeFullText: includeFullContext.value,
    fullContentMd: doc.value.content_md,
    contentHash: doc.value.content_hash,
    taxTags: doc.value.tax_tags,
    includeReturnTemplate: includeFullContext.value,
  });
  try {
    await copyTextToClipboard(prompt);
    toast(
      includeFullContext.value
        ? "已复制问题与完整政策原文，可直接粘贴给任意 AI 或 Agent"
        : "已复制精简提问（含文档编号与 MCP 工具提示）",
    );
  } catch {
    toast("写入剪贴板失败，请手动复制", "error");
  }
}

async function jumpToClause(clauseRef: string): Promise<void> {
  const index = findClauseBlockIndex(blocks.value, clauseRef);
  if (index < 0) {
    clauseMissNote.value = `未在当前缓存正文中精确定位「${clauseRef}」，请对照完整原文核实。`;
    return;
  }
  const block = blocks.value[index];
  if (!block) return;
  clauseMissNote.value = "";
  mobilePane.value = "original";
  await nextTick();
  highlightedBlockId.value = block.id;
  clearTimeout(highlightTimer);
  highlightTimer = setTimeout(() => {
    highlightedBlockId.value = "";
  }, 5000);
  const el = bodyContainer.value?.querySelector<HTMLElement>(`[data-kb-block-id="${block.id}"]`);
  el?.scrollIntoView?.({ behavior: "smooth", block: "center" });
}

function safeHrefOf(raw?: string | null): string {
  return sanitizeHttpsUrl(raw);
}

function stepItemsWithLabels(steps: readonly TaxKbInsightStep[] | undefined): readonly TaxKbInsightStep[] {
  return steps ?? [];
}

async function markInsightReviewed(): Promise<void> {
  if (!doc.value || !insight.value || store.insightSaving) return;
  rightActionError.value = "";
  try {
    await store.saveInsight(doc.value.doc_id, {
      one_sentence: insight.value.one_sentence,
      applicability_checklist: insight.value.applicability_checklist,
      action_steps: insight.value.action_steps,
      pitfalls: insight.value.pitfalls,
      cpa_notes: insight.value.cpa_notes,
      review_status: "human_reviewed",
      model_version: insight.value.model_version,
      prompt_version: insight.value.prompt_version,
    });
    toast("已将导读卡标为人工复核");
  } catch (cause) {
    rightActionError.value = extractTaxKbError(cause).message;
  }
}

function openCreateNoteModal(): void {
  if (props.notesReadonlyReason) return;
  editingNote.value = null;
  noteModalOpen.value = true;
}

function openEditNoteModal(note: TaxKbNoteItem): void {
  if (props.notesReadonlyReason) return;
  editingNote.value = note;
  noteModalOpen.value = true;
}

async function toggleNoteReviewed(note: TaxKbNoteItem): Promise<void> {
  if (noteWriteDisabled.value) return;
  rightActionError.value = "";
  const scope = props.noteCompanyId ?? null;
  const nextStatus = note.review_status === "human_reviewed" ? "ai_draft" : "human_reviewed";
  try {
    const updated = await store.updateNote(
      note.note_id,
      {
        revision: note.revision,
        review_status: nextStatus,
      },
      scope,
    );
    if ((props.noteCompanyId ?? null) === scope) {
      rightNoteDetail.value = updated;
      selectedDocNoteId.value = updated.note_id;
    }
    toast(nextStatus === "human_reviewed" ? "笔记已标为人工复核" : "笔记已切回 AI 草稿");
  } catch (cause) {
    rightActionError.value = extractTaxKbError(cause).message;
  }
}

function exportActiveNote(note: TaxKbNoteItem): void {
  const content = note.raw_markdown || `${note.body_md || ""}\n`;
  const blob = new Blob([content], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `${note.note_id}.md`;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function onNoteSaved(saved: TaxKbNoteItem): Promise<void> {
  const scope = props.noteCompanyId ?? null;
  if (doc.value && !props.notesReadonlyReason) {
    await store.loadDocNotes(doc.value.doc_id, scope);
  }
  if ((props.noteCompanyId ?? null) === scope) {
    rightNoteDetail.value = saved;
    selectedDocNoteId.value = saved.note_id;
    rightTab.value = "notes";
  }
}
</script>

<template>
  <section class="tax-kb-reader" aria-label="税务政策双栏阅读器">
    <div class="tax-kb-reader__bar">
      <div class="tax-kb-reader__bar-left">
        <button type="button" class="ghost" @click="emit('back')">← 返回列表</button>
        <div v-if="doc" class="period-segment tax-kb-mobile-switch" role="group" aria-label="视图切换">
          <button
            type="button"
            :aria-pressed="mobilePane === 'original'"
            @click="mobilePane = 'original'"
          >A 级原文</button>
          <button
            type="button"
            :aria-pressed="mobilePane === 'insight'"
            @click="mobilePane = 'insight'"
          >解读与问答</button>
        </div>
      </div>

      <div v-if="doc" class="tax-kb-reader__bar-actions">
        <button
          type="button"
          class="ghost tax-kb-desktop-collapse"
          @click="rightCollapsed = !rightCollapsed"
        >{{ rightCollapsed ? "展开解读" : "收起解读" }}</button>
        <button
          type="button"
          :aria-pressed="doc.pinned"
          :disabled="pinBusy"
          :aria-busy="pinBusy"
          @click="emit('togglePin', doc.doc_id, !doc.pinned)"
        >{{ doc.pinned ? "已钉选常驻" : "钉选离线常驻" }}</button>
        <button
          type="button"
          class="primary"
          @click="copyAgentPrompt({})"
        ><WorkspaceIcon name="copy" />复制给 AI / Agent 解读</button>
        <a
          v-if="safeRawUrl"
          class="tax-kb-ext-link"
          :href="safeRawUrl"
          target="_blank"
          rel="noopener noreferrer"
        >官方原文 ↗</a>
      </div>
    </div>

    <div v-if="loading" class="tax-kb-reader__state" aria-busy="true">
      <p class="muted">正在读取税务政策原文与关联图谱…</p>
    </div>

    <div v-else-if="errorCode === 'TAX_KB_OFFLINE_UNCACHED'" class="empty-state tax-kb-reader__state" role="alert">
      <b>当前离线或官方站点不可达，且本机未缓存此原文</b>
      <p class="muted">{{ error || "当前文档仅在在线检索列表中出现，本机尚未缓存正文。请恢复网络连接或切换回在线模式后再阅读。" }}</p>
      <div class="actions">
        <button type="button" class="primary" @click="emit('retry')">重新尝试获取</button>
        <button type="button" class="ghost" @click="emit('back')">返回列表</button>
      </div>
    </div>

    <div v-else-if="error" class="tax-kb-reader__state">
      <p class="banner banner--error" role="alert">{{ error }}</p>
      <div class="actions">
        <button type="button" @click="emit('retry')">重试</button>
        <button type="button" class="ghost" @click="emit('back')">返回列表</button>
      </div>
    </div>

    <template v-else-if="detail && doc">
      <div v-if="showRevisionBanner" class="tax-kb-alert" role="alert">
        <strong>政策效力与修订置顶提醒</strong>
        <p v-if="doc.effective_status !== 'VALID'">
          当前文档效力状态：<strong>{{ EFFECTIVE_LABELS[doc.effective_status] ?? doc.effective_status }}</strong>，请务必对照现行有效文件执行。
        </p>
        <ul v-if="revisionAlerts.length">
          <li v-for="(alert, idx) in revisionAlerts" :key="`${alert.doc_id || 'rel'}-${idx}`">
            <span class="tag pill-danger">{{ RELATION_LABELS[alert.relation_type] ?? alert.relation_type }}</span>
            <span>{{ alert.title || alert.doc_no || "相关修订文件" }}</span>
            <span v-if="alert.affected_clauses" class="muted">（涉及：{{ alert.affected_clauses }}）</span>
            <span v-if="alert.note" class="muted">— {{ alert.note }}</span>
            <button
              v-if="alert.doc_id"
              type="button"
              class="link"
              @click="emit('openDoc', alert.doc_id)"
            >打开该文件</button>
          </li>
        </ul>
      </div>

      <p v-if="detail.stale || detail.mode === 'offline_cache'" class="overview-notice overview-notice--warn" role="status">
        当前显示本机已缓存原文（最近抓取：{{ doc.fetched_at }}；因离线模式或官方源暂不可达，正文可能已有更新，请在联网后核验）。
      </p>

      <div
        class="tax-kb-split"
        :class="{
          'tax-kb-split--collapsed': rightCollapsed,
          'is-mobile-original': mobilePane === 'original',
          'is-mobile-insight': mobilePane === 'insight',
        }"
      >
        <article
          ref="bodyContainer"
          class="tax-kb-original"
          aria-label="A 级政策原文区"
          @mouseup="captureSelection"
          @keyup="captureSelection"
        >
          <header class="tax-kb-doc-head">
            <div class="tax-kb-doc-head__badges">
              <span class="tag" :class="doc.authority_level === 'A_STATUTE' ? 'pill-ok' : ''">
                {{ AUTHORITY_LABELS[doc.authority_level] ?? doc.authority_level }}
              </span>
              <span
                class="tag"
                :class="doc.effective_status === 'VALID' ? 'pill-ok' : doc.effective_status === 'INVALID' ? 'pill-danger' : 'pill-warn'"
              >{{ EFFECTIVE_LABELS[doc.effective_status] ?? doc.effective_status }}</span>
              <span class="tag">{{ regionLabel(doc.region_code) }}</span>
              <span v-for="t in doc.tax_tags" :key="t" class="tag">{{ t }}</span>
            </div>
            <h1>{{ doc.title }}</h1>
            <p class="muted tax-kb-doc-meta">
              <span v-if="doc.doc_no">文号：{{ doc.doc_no }} · </span>
              <span>发文机关：{{ doc.issuer }}</span>
              <span v-if="doc.publish_date"> · 发文：{{ doc.publish_date }}</span>
              <span v-if="doc.effective_from"> · 生效：{{ doc.effective_from }}</span>
              <span v-if="doc.effective_to"> · 失效：{{ doc.effective_to }}</span>
            </p>
          </header>

          <div v-if="selectedExcerpt" class="tax-kb-selection-bar" role="status">
            <span>已划选原文（{{ selectedExcerpt.length }} 字）：「{{ selectedExcerpt.slice(0, 60) }}{{ selectedExcerpt.length > 60 ? "…" : "" }}」</span>
            <div class="actions">
              <button
                type="button"
                class="primary"
                @click="copyAgentPrompt({ excerpt: selectedExcerpt })"
              >复制给 Agent 结合本公司分析</button>
              <button type="button" class="ghost" @click="clearSelectionExcerpt">清除</button>
            </div>
          </div>

          <p v-if="clauseMissNote" class="overview-notice overview-notice--warn" role="status">{{ clauseMissNote }}</p>

          <TaxKbMarkdownView
            :blocks="blocks"
            :highlighted-block-id="highlightedBlockId"
            :interactive-clauses="false"
          />
        </article>

        <aside v-if="!rightCollapsed" class="tax-kb-insight" :aria-label="`B 级辅助解读与${noteScopeLabel}笔记区`">
          <div class="tax-kb-isolation-header">
            <strong>要点解读与笔记（仅供参考，执行以官方原文为准）</strong>
            <p class="muted">点击解读或笔记里的「依据」标签会自动高亮原文对应法条；辅助解读不会自动改变任何计税口径。</p>
            <div class="tabs tax-kb-right-tabs" role="tablist" aria-label="右侧解读页签">
              <button
                type="button"
                role="tab"
                :aria-selected="rightTab === 'insight'"
                @click="rightTab = 'insight'"
              >结构化导读与 12366</button>
              <button
                type="button"
                role="tab"
                :aria-selected="rightTab === 'notes'"
                @click="rightTab = 'notes'"
              >{{ noteScopeLabel }}解读笔记（{{ docNotes.length }}）</button>
            </div>
          </div>

          <p v-if="rightActionError" class="banner banner--error" role="alert">{{ rightActionError }}</p>

          <section class="tax-kb-card tax-kb-ai-card" aria-label="AI 与 Agent 辅助解读">
            <div class="tax-kb-ai-card__head">
              <strong>AI / Agent 辅助解读（免配置即用）</strong>
              <span class="tag pill-ok">免配置 · 支持 MCP</span>
            </div>
            <ol class="tax-kb-ai-steps">
              <li>点下方问题一键复制（默认已附政策全文）</li>
              <li>粘贴给常用 AI 或已配对本地 Agent</li>
              <li>把有用结论存为笔记，点依据自动定位原文</li>
            </ol>
            <div class="tax-kb-quick-asks">
              <button
                type="button"
                @click="copyAgentPrompt({ question: '请结合本公司纳税人身份与原文条款，逐条核对是否符合适用前提与限制条件。' })"
              >结合本公司核对适用前提</button>
              <button
                type="button"
                @click="copyAgentPrompt({ question: '请列出本政策对应的申报表栏次口径、留存备查资料与生效截止日期。' })"
              >拆解申报口径与备查清单</button>
              <button
                type="button"
                @click="copyAgentPrompt({ question: '请对照修订或废止关系，梳理新旧政策衔接边界与常见实务误区。' })"
              >对比新旧政策衔接边界</button>
            </div>
            <div class="actions">
              <button
                type="button"
                class="ghost"
                :disabled="Boolean(notesReadonlyReason)"
                @click="openCreateNoteModal"
              >+ 把 AI 回复存为{{ noteScopeLabel }}笔记</button>
            </div>
            <label class="tax-kb-checkbox tax-kb-ai-toggle">
              <input v-model="includeFullContext" type="checkbox">
              <span>附带政策全文与笔记格式（默认开启，免配置 MCP 即可直接提问；已配对本地 MCP 时可取消以精简字数）</span>
            </label>
          </section>

          <template v-if="rightTab === 'insight'">
            <div class="tax-kb-card tax-kb-insight-actions">
              <div class="tax-kb-doc-card__tags">
                <span v-if="insight" class="tag" :class="reviewTone">
                  {{ REVIEW_STATUS_LABELS[insight.review_status] ?? insight.review_status }}
                </span>
                <span v-else class="tag">暂无导读卡</span>
              </div>
              <p v-if="insight" class="muted">{{ insight.review_label }}</p>
              <div class="actions">
                <button type="button" class="ghost" @click="insightModalOpen = true">导入/更新 Agent 导读卡</button>
                <button
                  v-if="insight && insight.review_status === 'ai_draft'"
                  type="button"
                  class="ghost"
                  :disabled="store.insightSaving"
                  @click="markInsightReviewed"
                >标为已人工复核</button>
              </div>
            </div>

            <template v-if="insight">
              <details class="tax-kb-card" open>
                <summary>一句话结论</summary>
                <p>{{ insight.one_sentence }}</p>
              </details>

              <details v-if="insight.applicability_checklist.length" class="tax-kb-card" open>
                <summary>适用条件清单（{{ insight.applicability_checklist.length }}）</summary>
                <ul>
                  <li v-for="(item, idx) in insight.applicability_checklist" :key="idx">{{ item }}</li>
                </ul>
              </details>

              <details v-if="insight.action_steps.length" class="tax-kb-card" open>
                <summary>实操步骤与依据条款（{{ insight.action_steps.length }}）</summary>
                <ol>
                  <li v-for="(step, idx) in stepItemsWithLabels(insight.action_steps)" :key="idx">
                    <p>{{ step.text }}</p>
                    <button
                      v-if="step.clause_ref"
                      type="button"
                      class="tax-kb-clause-btn"
                      @click="jumpToClause(step.clause_ref)"
                    >依据：{{ step.clause_ref }}</button>
                  </li>
                </ol>
              </details>

              <details v-if="insight.pitfalls.length || insight.cpa_notes.length" class="tax-kb-card">
                <summary>常见踩坑与实务备注（{{ insight.pitfalls.length + insight.cpa_notes.length }}）</summary>
                <div v-if="insight.pitfalls.length" class="tax-kb-sublist">
                  <strong>常见踩坑</strong>
                  <ul>
                    <li v-for="(item, idx) in insight.pitfalls" :key="`pit-${idx}`">
                      <span>{{ item.text }}</span>
                      <button
                        v-if="item.clause_ref"
                        type="button"
                        class="tax-kb-clause-btn"
                        @click="jumpToClause(item.clause_ref)"
                      >依据：{{ item.clause_ref }}</button>
                    </li>
                  </ul>
                </div>
                <div v-if="insight.cpa_notes.length" class="tax-kb-sublist">
                  <strong>CPA / 实务备注</strong>
                  <ul>
                    <li v-for="(item, idx) in insight.cpa_notes" :key="`cpa-${idx}`">
                      <span>{{ item.text }}</span>
                      <button
                        v-if="item.clause_ref"
                        type="button"
                        class="tax-kb-clause-btn"
                        @click="jumpToClause(item.clause_ref)"
                      >依据：{{ item.clause_ref }}</button>
                    </li>
                  </ul>
                </div>
              </details>
            </template>
            <div v-else class="tax-kb-card">
              <p class="muted">当前文档暂无结构化预解读卡片，可点击上方按钮导入外部 Agent 导读或使用下方提问模板。</p>
            </div>

            <section v-if="relatedQa.length" class="tax-kb-card" aria-label="12366 实务问答">
              <strong>12366 官方实务问答（{{ relatedQa.length }}）</strong>
              <ul class="tax-kb-rel-list">
                <li v-for="(qa, idx) in relatedQa" :key="`${qa.doc_id || 'qa'}-${idx}`">
                  <span>{{ qa.title || qa.doc_no || "12366 问答" }}</span>
                  <small v-if="qa.note" class="muted">{{ qa.note }}</small>
                  <div class="actions">
                    <button
                      v-if="qa.doc_id"
                      type="button"
                      class="link"
                      @click="emit('openDoc', qa.doc_id)"
                    >打开问答原文</button>
                    <a
                      v-else-if="safeHrefOf(qa.raw_url)"
                      :href="safeHrefOf(qa.raw_url)"
                      target="_blank"
                      rel="noopener noreferrer"
                    >官方链接 ↗</a>
                  </div>
                </li>
              </ul>
            </section>

            <section v-if="relatedOutgoing.length" class="tax-kb-card" aria-label="关联文件与引文">
              <strong>关联引文与衍生文件（{{ relatedOutgoing.length }}）</strong>
              <ul class="tax-kb-rel-list">
                <li v-for="(rel, idx) in relatedOutgoing" :key="`${rel.doc_id || rel.doc_no || 'out'}-${idx}`">
                  <span class="tag">{{ RELATION_LABELS[rel.relation_type] ?? rel.relation_type }}</span>
                  <span>{{ rel.title || rel.doc_no || "关联文件" }}</span>
                  <span v-if="!rel.cached" class="tag">未缓存</span>
                  <div class="actions">
                    <button
                      v-if="rel.doc_id"
                      type="button"
                      class="link"
                      @click="emit('openDoc', rel.doc_id)"
                    >打开文件</button>
                    <a
                      v-else-if="safeHrefOf(rel.raw_url)"
                      :href="safeHrefOf(rel.raw_url)"
                      target="_blank"
                      rel="noopener noreferrer"
                    >官方链接 ↗</a>
                  </div>
                </li>
              </ul>
            </section>

            <section v-if="linkedRules.length" class="tax-kb-card" aria-label="本地确定性规则关联">
              <strong>本地确定性计税规则关联（{{ linkedRules.length }}）</strong>
              <ul class="tax-kb-rel-list">
                <li v-for="rule in linkedRules" :key="rule.rule_id">
                  <span>规则：{{ rule.rule_id }}</span>
                  <span v-if="rule.clause_ref" class="muted">（{{ rule.clause_ref }}）</span>
                  <span v-if="rule.stale" class="tag pill-warn">原文变化 · 规则待重核</span>
                </li>
              </ul>
            </section>
          </template>

          <template v-else>
            <div class="tax-kb-card">
              <p v-if="notesReadonlyReason" class="overview-notice overview-notice--warn" role="status">
                {{ notesReadonlyReason }}
              </p>
              <div class="actions">
                <button type="button" class="primary" :disabled="Boolean(notesReadonlyReason)" @click="openCreateNoteModal">
                  新建 / 粘贴本篇{{ noteScopeLabel }}笔记
                </button>
              </div>
              <p v-if="store.docNotesLoading" class="muted">正在加载关联{{ noteScopeLabel }}笔记…</p>
              <p v-else-if="store.docNotesError" class="banner banner--error" role="alert">{{ store.docNotesError }}</p>
              <p v-else-if="!notesReadonlyReason && !docNotes.length" class="muted">
                暂无关联到本政策的{{ noteScopeLabel }}解读笔记，点击上方按钮即可粘贴外部 Agent 回答并保留。
              </p>

              <template v-else>
                <label v-if="docNotes.length > 1" class="field">
                  <span>切换关联笔记（{{ docNotes.length }} 篇）</span>
                  <select v-model="selectedDocNoteId">
                    <option v-for="item in docNotes" :key="item.note_id" :value="item.note_id">
                      {{ item.title }}（{{ item.review_status === "human_reviewed" ? "已复核" : "AI草稿" }}）
                    </option>
                  </select>
                </label>

                <div v-if="activeDocNoteDetail" class="tax-kb-note-pane">
                  <div class="tax-kb-doc-card__tags">
                    <span class="tag" :class="activeDocNoteDetail.review_status === 'human_reviewed' ? 'pill-ok' : 'pill-warn'">
                      {{ activeDocNoteDetail.review_status === "human_reviewed" ? "已人工复核" : "AI 解读草稿" }}
                    </span>
                    <span class="tag">{{ AGENT_SOURCE_LABELS[activeDocNoteDetail.agent_source] ?? activeDocNoteDetail.agent_source }}</span>
                    <span v-if="activeDocNoteDetail.stale_refs.length" class="tag pill-danger">引用法规已变更</span>
                  </div>
                  <h4>{{ activeDocNoteDetail.title }}</h4>
                  <p class="muted tax-kb-doc-meta">
                    更新：{{ activeDocNoteDetail.updated_at }} · r{{ activeDocNoteDetail.revision }}
                  </p>
                  <div v-if="activeDocNoteDetail.stale_refs.length" class="tax-kb-alert" role="alert">
                    <strong>提示：本笔记所引政策已更新或存在修订关系，请复核后继续参照</strong>
                    <ul>
                      <li v-for="ref in activeDocNoteDetail.stale_refs" :key="ref.doc_id">
                        {{ ref.title }}：{{ ref.reasons.join("；") }}
                      </li>
                    </ul>
                  </div>
                  <div class="actions">
                    <button
                      type="button"
                      class="ghost"
                      :disabled="noteWriteDisabled"
                      @click="toggleNoteReviewed(activeDocNoteDetail)"
                    >{{ activeDocNoteDetail.review_status === "human_reviewed" ? "改回 AI 草稿" : "标为已人工复核" }}</button>
                    <button type="button" class="ghost" :disabled="noteWriteDisabled" @click="openEditNoteModal(activeDocNoteDetail)">编辑</button>
                    <button type="button" class="ghost" @click="exportActiveNote(activeDocNoteDetail)">导出 .md</button>
                  </div>
                  <TaxKbMarkdownView
                    :blocks="activeNoteBlocks"
                    :interactive-clauses="true"
                    @jump-clause="jumpToClause"
                  />
                </div>
              </template>
            </div>
          </template>

          <p class="tax-kb-compliance-footer">
            合规声明：AI 预解读、全局解读笔记与外部 Agent 问答仅供参考，不构成税务裁定、申报依据或筹划建议；具体执行请以税务机关官方原文及主管税务机关口径为准。
          </p>
        </aside>
      </div>
    </template>

    <TaxKbInsightModal
      v-if="doc"
      :open="insightModalOpen"
      :doc-id="doc.doc_id"
      :doc-title="doc.title"
      :existing-insight="insight"
      @close="insightModalOpen = false"
    />

    <TaxKbNoteEditorModal
      :open="noteModalOpen"
      :editing-note="editingNote"
      :note-company-id="noteCompanyId"
      :note-company-name="noteCompanyName"
      :readonly-reason="notesReadonlyReason"
      :default-doc="doc ? {
        doc_id: doc.doc_id,
        doc_no: doc.doc_no,
        title: doc.title,
        authority_level: doc.authority_level,
        content_hash: doc.content_hash,
        effective_status: doc.effective_status,
        tax_tags: doc.tax_tags,
      } : null"
      @close="noteModalOpen = false"
      @saved="onNoteSaved"
    />
  </section>
</template>
