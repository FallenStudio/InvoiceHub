<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { copyTextToClipboard } from "../settingsHelpers";
import {
  AGENT_SOURCE_LABELS,
  taxKbAuthorityLabel,
  EFFECTIVE_LABELS,
  RELATION_LABELS,
  REVIEW_STATUS_LABELS,
  extractTaxKbError,
  documentRegion,
  isTaxForm,
  formatKbBytes,
  type TaxKbRelationItem,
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
    online?: boolean;
    referenceUrl?: string;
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
  openDoc: [item: TaxKbRelationItem];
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
// Default ON so paired MCP Agents can directly submit a global note proposal for one-click in-app approval.
const includeMcpWriteback = ref(true);
const insightModalOpen = ref(false);
const noteModalOpen = ref(false);
const editingNote = ref<TaxKbNoteItem | null>(null);
const rightActionError = ref("");
const rightNoteDetail = ref<TaxKbNoteItem | null>(null);
const bodyContainer = ref<HTMLElement | null>(null);
const backButton = ref<HTMLButtonElement | null>(null);
let highlightTimer: ReturnType<typeof setTimeout> | undefined;
let rightNoteTurn = 0;

const doc = computed(() => props.detail?.document ?? null);
const safeRawUrl = computed(() => safeHrefOf(doc.value));
// A failed request has no detail. Only reuse the service-checked link from
// the same result, never the previous article when following related links.
const failedResult = computed(() => {
  if (!props.error || !store.activeDocId) return null;
  const matches = (item: { doc_id: string }) => item.doc_id === store.activeDocId;
  return store.searchResult?.items.find(matches) ?? store.companyMatches?.items.find(matches);
});
const recoveryUrl = computed(() => sanitizeHttpsUrl(failedResult.value?.official_url || props.referenceUrl));
const isForm = computed(() => isTaxForm(doc.value?.raw_url));
const validity = computed(() => doc.value && (doc.value.validity_label || EFFECTIVE_LABELS[doc.value.effective_status]));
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
  return revisionAlerts.value.length > 0 || (!isForm.value && doc.value.effective_status !== "VALID");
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
      if (docId) void nextTick(() => {
        if (doc.value?.doc_id !== docId) return;
        backButton.value?.focus({ preventScroll: true });
        backButton.value?.scrollIntoView?.({ block: "start" });
      });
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

watch(
  () => docNotes.value.map((n) => `${n.note_id}:${n.revision}`).join(","),
  () => {
    if (!docNotes.value.length) return;
    const current = docNotes.value.find((n) => n.note_id === selectedDocNoteId.value);
    const target = current ?? docNotes.value[0];
    if (!target) return;
    selectedDocNoteId.value = target.note_id;
    if (!rightNoteDetail.value || rightNoteDetail.value.note_id !== target.note_id || rightNoteDetail.value.revision !== target.revision) {
      void loadRightNote(target.note_id);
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
  mcpWritebackOnly?: boolean;
}): Promise<void> {
  if (!doc.value) return;
  const writeback = options.mcpWritebackOnly ? true : includeMcpWriteback.value;
  const activeGlobalNote = !isCompanyNoteScope.value ? activeDocNoteSummary.value : null;
  const prompt = buildTaxKbAgentPrompt({
    docId: doc.value.doc_id,
    title: doc.value.title,
    docNo: doc.value.doc_no,
    effectiveStatus: validity.value || doc.value.effective_status,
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
    regionCode: doc.value.region_code,
    stale: props.detail?.stale,
    revisionAlerts: revisionAlerts.value.map(alert => [
      RELATION_LABELS[alert.relation_type] ?? alert.relation_type, alert.title, alert.doc_no,
      alert.affected_clauses, alert.note,
    ].filter(Boolean).join(" · ")),
    includeReturnTemplate: !options.mcpWritebackOnly && includeFullContext.value,
    includeMcpWriteback: writeback,
    existingNoteId: activeGlobalNote?.note_id,
    existingNoteRevision: activeGlobalNote?.revision,
  });
  try {
    await copyTextToClipboard(prompt);
    toast(
      options.mcpWritebackOnly
        ? "已复制 MCP 回写笔记指令：发送给已配对 Agent 后在页面点击「批准并保存」即可生成全局笔记"
        : includeFullContext.value
          ? "已复制问题与完整政策原文（含 MCP 回写与手工粘贴说明）"
          : "已复制精简提问（含文档编号与 MCP 工具/回写提示）",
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

function safeHrefOf(item?: { official_url?: string | null; raw_url?: string | null } | null): string {
  // Only older API responses omit the field. An explicit null rejects the link.
  return sanitizeHttpsUrl(item?.official_url === undefined ? item?.raw_url : item.official_url);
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
        <button ref="backButton" type="button" class="ghost" @click="emit('back')">← 返回列表</button>
        <div v-if="doc" class="period-segment tax-kb-mobile-switch" role="group" aria-label="视图切换">
          <button
            type="button"
            :aria-pressed="mobilePane === 'original'"
            @click="mobilePane = 'original'"
          >{{ doc.authority_level === 'A_STATUTE' ? 'A 级原文' : 'B 级原文' }}</button>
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

    <div v-else-if="error || errorCode === 'TAX_KB_OFFLINE_UNCACHED'" class="empty-state tax-kb-reader__state" role="alert">
      <b>{{ errorCode === 'TAX_KB_OFFLINE_UNCACHED' ? "本机未缓存此原文" : "暂时无法读取原文" }}</b>
      <span v-if="failedResult">{{ failedResult.title }}</span>
      <p v-if="error" class="muted">{{ error }}</p>
      <div class="actions">
        <button type="button" class="primary" @click="emit('retry')">重新尝试获取</button>
        <a v-if="recoveryUrl" class="tax-kb-ext-link" :href="recoveryUrl" target="_blank" rel="noopener noreferrer">到官网查看原文 ↗</a>
      </div>
    </div>

    <template v-else-if="detail && doc">
      <div v-if="showRevisionBanner" class="tax-kb-alert" role="alert">
        <strong>政策效力与修订置顶提醒</strong>
        <p v-if="doc.effective_status !== 'VALID'">
          当前文档效力为<strong>{{ validity }}</strong>，请对照现行有效文件核实。
          <span v-if="doc.validity_note">官网说明 · {{ doc.validity_note }}</span>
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
              @click="emit('openDoc', alert)"
            >打开该文件</button>
            <a v-if="safeHrefOf(alert)" :href="safeHrefOf(alert)" target="_blank" rel="noopener noreferrer">官方链接 ↗</a>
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
          :aria-label="taxKbAuthorityLabel(doc.authority_level, doc.raw_url) + '原文区'"
          @mouseup="captureSelection"
          @keyup="captureSelection"
        >
          <header class="tax-kb-doc-head">
            <div class="tax-kb-doc-head__badges">
              <span class="tag" :class="doc.authority_level === 'A_STATUTE' ? 'pill-ok' : ''">
                {{ taxKbAuthorityLabel(doc.authority_level, doc.raw_url) }}
              </span>
              <span
                class="tag"
                v-if="!isForm"
                :class="doc.effective_status === 'VALID' ? 'pill-ok' : doc.effective_status === 'INVALID' ? 'pill-danger' : 'pill-warn'"
              >{{ validity }}</span>
              <span v-if="documentRegion(doc) && !doc.issuer?.endsWith('/ 统一税费知识库')" class="tag">{{ documentRegion(doc) }}</span>
              <span v-for="t in doc.tax_tags" :key="t" class="tag">{{ t }}</span>
            </div>
            <h1>{{ doc.title }}</h1>
            <p class="muted tax-kb-doc-meta">
              <span v-if="doc.doc_no">文号：{{ doc.doc_no }} · </span>
              <span v-if="doc.issuer?.endsWith('/ 统一税费知识库') || doc.issuer === '12366 纳税服务平台'">来源站点 · {{ doc.issuer }}</span>
              <span v-else-if="doc.issuer">发文机关：{{ doc.issuer }}</span>
              <span v-if="doc.publish_date"> · {{ doc.raw_url.includes('/znhdzsknsrd/') ? '发文' : '发布' }} {{ doc.publish_date }}</span>
              <span v-if="doc.effective_from"> · 生效：{{ doc.effective_from }}</span>
              <span v-if="doc.effective_to"> · 失效：{{ doc.effective_to }}</span>
            </p>
          </header>

          <p v-if="isForm" class="muted">此处仅展示原文文字。请到官网查看表格版式和填报要求。</p>
          <section v-if="doc.attachments?.length || doc.attachments_unavailable" class="tax-kb-attachments" aria-label="官方附件">
            <strong>官方附件</strong>
            <span class="muted">{{ doc.attachments_unavailable ? "附件清单暂不可用，请到官网核对。" : "点击后从官网获取，文件未缓存。" }}</span>
            <template v-for="file in doc.attachments" :key="file.url">
              <a v-if="sanitizeHttpsUrl(file.url)" :href="sanitizeHttpsUrl(file.url)" target="_blank" rel="noopener noreferrer">
                {{ file.name }}<span v-if="file.size_bytes != null"> · {{ formatKbBytes(file.size_bytes) }}</span> ↗
              </a>
            </template>
          </section>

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
              <strong>AI / Agent 辅助解读</strong>
              <span class="tag pill-ok">免配置 · 支持 MCP 回写</span>
            </div>
            <ol class="tax-kb-ai-steps">
              <li>点下方问题一键复制，粘贴给已配对 Agent 或任意 AI</li>
              <li>已连 MCP 的 Agent 解读后可调用 <strong>propose_tax_note</strong> 发起回写提案</li>
              <li>在页面点击「批准并保存」自动生成全局笔记，或点击下方手动粘贴</li>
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
                class="primary"
                @click="copyAgentPrompt({ question: '请完整解读本政策的核心结论、适用条件、实操步骤与风险提示，并通过 invoicehub.propose_tax_note 提交为待审批脱敏全局笔记。', mcpWritebackOnly: true })"
              ><WorkspaceIcon name="copy" />复制 MCP 解读并回写笔记指令</button>
              <button
                type="button"
                class="ghost"
                :disabled="Boolean(notesReadonlyReason)"
                @click="openCreateNoteModal"
              >+ 手动粘贴为{{ noteScopeLabel }}笔记</button>
            </div>
            <label class="tax-kb-checkbox tax-kb-ai-toggle">
              <input v-model="includeFullContext" type="checkbox">
              <span>附带政策全文（未连 MCP 时建议开启；已连 MCP 可取消以缩短提示词）</span>
            </label>
            <label class="tax-kb-checkbox tax-kb-ai-toggle">
              <input v-model="includeMcpWriteback" type="checkbox">
              <span>引导 MCP Agent 解读后直接发起回写笔记提案（页面点击「批准并保存」后落盘）</span>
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
                      @click="emit('openDoc', qa)"
                    >打开问答原文</button>
                    <a
                      v-if="safeHrefOf(qa)"
                      :href="safeHrefOf(qa)"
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
                  <span>{{ rel.title || rel.doc_no || rel.note || "关联文件" }}</span>
                  <span v-if="!rel.cached" class="tag">未缓存</span>
                  <div class="actions">
                    <button
                      v-if="rel.doc_id && (rel.cached || online)"
                      type="button"
                      class="link"
                      @click="emit('openDoc', rel)"
                    >{{ rel.cached ? "打开文件" : "联网阅读" }}</button>
                    <a
                      v-if="safeHrefOf(rel)"
                      :href="safeHrefOf(rel)"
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
