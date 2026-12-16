<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { ApiError } from "../api/client";
import { errorText } from "../format";
import {
  AGENT_SOURCE_LABELS,
  AUTHORITY_LABELS,
  EFFECTIVE_LABELS,
  TAX_KB_REGIONS,
  TAX_KB_TAGS,
  formatKbBytes,
  regionLabel,
  type TaxKbAuthorityLevel,
  type TaxKbEffectiveStatus,
  type TaxKbNoteItem,
  useTaxKbStore,
} from "../stores/taxKb";
import { toast } from "../toast";
import TaxKbNoteEditorModal from "./TaxKbNoteEditorModal.vue";
import TaxKbNoteViewer from "./TaxKbNoteViewer.vue";
import TaxKbReader from "./TaxKbReader.vue";
import TaxProposalApprovals from "./TaxProposalApprovals.vue";
import WorkspaceIcon from "./WorkspaceIcon.vue";

const props = withDefaults(
  defineProps<{
    companyId?: string | null;
    companyName?: string | null;
    companyTaxpayerLabel?: string | null;
    companyNotesReadonlyReason?: string;
    embedded?: boolean;
    initialMode?: "library" | "matches";
  }>(),
  {
    companyId: null,
    companyName: null,
    companyTaxpayerLabel: null,
    companyNotesReadonlyReason: "",
    embedded: false,
    initialMode: "library",
  },
);

const emit = defineEmits<{ openSettings: [] }>();

const store = useTaxKbStore();

const viewMode = ref<"library" | "matches">(props.companyId && props.initialMode === "matches" ? "matches" : "library");
const queryText = ref("");
const authorityTab = ref<"" | TaxKbAuthorityLevel | "NOTES">("A_STATUTE");
const regionCode = ref("");
const taxTag = ref("");
const effectiveStatus = ref<"" | TaxKbEffectiveStatus>("");
const includeInvalid = ref(false);
const page = ref(1);

const noteQuery = ref("");
const noteTag = ref("");
const noteReviewStatus = ref<"" | "ai_draft" | "human_reviewed">("");
const noteStaleOnly = ref(false);
const noteScope = ref<"global" | "company">("global");
const notePage = ref(1);
const noteModalOpen = ref(false);
const editingNote = ref<TaxKbNoteItem | null>(null);
const readerInitialRightTab = ref<"insight" | "notes">("insight");
const readerInitialNoteId = ref("");

const actionError = ref("");

const PAGE_SIZE = 20;
const pageCount = computed(() => Math.max(1, Math.ceil((store.searchResult?.total ?? 0) / PAGE_SIZE)));
const notePageCount = computed(() => Math.max(1, Math.ceil((store.notesResult?.total ?? 0) / PAGE_SIZE)));
const activeNoteCompanyId = computed(() => (noteScope.value === "company" && props.companyId ? props.companyId : null));
const isCompanyNoteScope = computed(() => Boolean(activeNoteCompanyId.value));
const activeNotesReadonlyReason = computed(() => (isCompanyNoteScope.value ? props.companyNotesReadonlyReason : ""));
const scopeNoteLabel = computed(() => (isCompanyNoteScope.value ? "本公司" : "全局"));

async function runSearch(targetPage = 1): Promise<void> {
  page.value = targetPage;
  actionError.value = "";
  if (authorityTab.value === "NOTES") {
    await runNotesSearch(1);
    return;
  }
  await store.search({
    q: queryText.value,
    authority_level: authorityTab.value,
    region_code: regionCode.value,
    tax_tag: taxTag.value,
    effective_status: effectiveStatus.value,
    include_invalid: includeInvalid.value,
    page: targetPage,
    page_size: PAGE_SIZE,
  });
}

async function runNotesSearch(targetPage = 1): Promise<void> {
  notePage.value = targetPage;
  actionError.value = "";
  const targetCompanyId = activeNoteCompanyId.value;
  store.setNotesCompany(targetCompanyId);
  if (activeNotesReadonlyReason.value) {
    return;
  }
  await store.loadNotes(
    {
      q: noteQuery.value,
      tax_tag: noteTag.value,
      review_status: noteReviewStatus.value,
      stale_only: noteStaleOnly.value,
      page: targetPage,
      page_size: PAGE_SIZE,
    },
    targetCompanyId,
  );
}

function resetFilters(): void {
  queryText.value = "";
  regionCode.value = "";
  taxTag.value = "";
  effectiveStatus.value = "";
  includeInvalid.value = false;
  void runSearch(1);
}

function resetNoteFilters(): void {
  noteQuery.value = "";
  noteTag.value = "";
  noteReviewStatus.value = "";
  noteStaleOnly.value = false;
  void runNotesSearch(1);
}

function switchNoteScope(scope: "global" | "company"): void {
  if (scope === "company" && !props.companyId) return;
  noteScope.value = scope;
  noteModalOpen.value = false;
  editingNote.value = null;
  store.setNotesCompany(scope === "company" ? props.companyId ?? null : null);
  store.clearNote();
  void runNotesSearch(1);
}

function selectTab(tab: "" | TaxKbAuthorityLevel | "NOTES"): void {
  authorityTab.value = tab;
  if (tab === "NOTES") {
    void runNotesSearch(1);
  } else {
    void runSearch(1);
  }
}

function openPolicyDoc(docId: string, rightTab: "insight" | "notes" = "insight", noteId = ""): void {
  readerInitialRightTab.value = rightTab;
  readerInitialNoteId.value = noteId;
  store.clearNote();
  void store.openDocument(docId);
}

async function openCompareFromNote(docId: string, noteId: string): Promise<void> {
  openPolicyDoc(docId, "notes", noteId);
}

function openCreateGlobalNote(): void {
  if (activeNotesReadonlyReason.value) return;
  editingNote.value = null;
  noteModalOpen.value = true;
}

function openEditGlobalNote(note: TaxKbNoteItem): void {
  if (activeNotesReadonlyReason.value) return;
  editingNote.value = note;
  noteModalOpen.value = true;
}

async function onGlobalNoteSaved(saved: TaxKbNoteItem): Promise<void> {
  authorityTab.value = "NOTES";
  await runNotesSearch(1);
  if (store.activeNoteId === saved.note_id) {
    await store.openNote(saved.note_id, activeNoteCompanyId.value);
  }
}

async function onPinToggle(docId: string, pinned: boolean): Promise<void> {
  actionError.value = "";
  try {
    await store.togglePin(docId, pinned);
    toast(pinned ? "已钉选为本机离线常驻政策" : "已取消钉选");
  } catch (cause) {
    actionError.value = cause instanceof ApiError ? cause.message : errorText(cause);
  }
}

async function refreshMatches(): Promise<void> {
  if (!props.companyId) return;
  await store.loadCompanyMatches(props.companyId);
}

watch(
  () => props.companyId,
  (id) => {
    if (!id && viewMode.value === "matches") viewMode.value = "library";
    if (id && viewMode.value === "matches") void store.loadCompanyMatches(id);
  },
);

watch(
  () => props.companyId,
  (id) => {
    // Switching companies must immediately close open note drafts and clear viewed notes
    // so content drafted for Company A can never be saved or deleted against Company B.
    noteModalOpen.value = false;
    editingNote.value = null;
    if (noteScope.value !== "company") return;
    store.clearNote();
    if (!id) {
      noteScope.value = "global";
      store.setNotesCompany(null);
    } else {
      store.setNotesCompany(id);
    }
    if (authorityTab.value === "NOTES") void runNotesSearch(1);
  },
);

watch(
  () => props.initialMode,
  (mode) => {
    store.clearDocument();
    store.clearNote();
    if (props.companyId && mode === "matches") {
      viewMode.value = "matches";
      void store.loadCompanyMatches(props.companyId);
    } else if (mode === "library") {
      viewMode.value = "library";
    }
  },
);

onMounted(() => {
  store.setNotesCompany(null);
  noteScope.value = "global";
  if (props.embedded) {
    store.clearDocument();
    store.clearNote();
  }
  void store.loadStatus(false);
  void runSearch(1);
  if (props.companyId && viewMode.value === "matches") {
    void store.loadCompanyMatches(props.companyId);
  }
});
</script>

<template>
  <section class="tax-kb-shell" :class="{ 'tax-kb-shell--embedded': embedded }" aria-label="税务公开知识库与 12366 实务问答">
    <header class="tax-kb-status-bar">
      <div class="tax-kb-status-bar__left">
        <div class="tax-kb-status-bar__title">
          <WorkspaceIcon name="book" />
          <div>
            <h2>{{ companyName ? `${companyName} · 税务公开知识库` : "税务公开知识库与 12366 实务问答" }}</h2>
            <p class="muted">免登录官方三源按需直连与有界本机缓存，严禁外发公司敏感名称与税号；全局解读笔记独立保存、清缓存不删除。</p>
          </div>
        </div>
        <div class="tax-kb-status-bar__pills">
          <span
            v-if="store.status"
            class="tag"
            :class="store.status.mode === 'online_first' ? 'pill-ok' : 'pill-warn'"
          >{{ store.status.mode === "online_first" ? "联网优先 + 本机缓存" : "仅离线缓存模式" }}</span>
          <span
            v-if="store.status"
            class="tag"
            :class="store.status.online_search_configured ? 'pill-ok' : 'pill-warn'"
          >
            {{
              store.status.online_search_configured
                ? `免登录官方三源已接入（${store.status.znhd_province_count ?? 36} 省知识库）`
                : "官方在线搜索端点未配置（当前检索本机缓存）"
            }}
          </span>
          <span v-if="store.status?.cache" class="tag">
            已用 {{ formatKbBytes(store.status.cache.used_bytes) }} / {{ formatKbBytes(store.status.cache.budget_bytes) }}
            · {{ store.status.cache.document_count }} 篇（钉选 {{ store.status.cache.pinned_count }}）
          </span>
          <span v-if="store.status?.notes" class="tag">
            全局笔记 {{ store.status.notes.count }} 篇（清缓存不删除）
          </span>
        </div>
      </div>

      <div class="tax-kb-status-bar__actions">
        <button
          type="button"
          class="ghost"
          :disabled="store.statusLoading"
          @click="store.loadStatus(true)"
        >{{ store.statusLoading ? "探测中…" : "探测官方源" }}</button>
        <button type="button" class="ghost" @click="emit('openSettings')">缓存与源设置</button>
      </div>
    </header>

    <TaxProposalApprovals />

    <p v-if="store.statusError" class="banner banner--error" role="alert">{{ store.statusError }}</p>
    <p v-if="actionError" class="banner banner--error" role="alert">{{ actionError }}</p>

    <TaxKbReader
      v-if="store.activeDocId || store.docLoading || store.docError"
      :detail="store.docDetail"
      :loading="store.docLoading"
      :error="store.docError"
      :error-code="store.docErrorCode"
      :pin-busy="Boolean(store.pinBusyId)"
      :company-name="companyName"
      :company-taxpayer-label="companyTaxpayerLabel"
      :note-company-id="activeNoteCompanyId"
      :note-company-name="isCompanyNoteScope ? companyName : null"
      :notes-readonly-reason="activeNotesReadonlyReason"
      :initial-right-tab="readerInitialRightTab"
      :initial-note-id="readerInitialNoteId"
      @back="store.clearDocument(); store.clearNote(); readerInitialRightTab = 'insight'; readerInitialNoteId = ''"
      @open-doc="openPolicyDoc($event)"
      @toggle-pin="onPinToggle"
      @retry="store.activeDocId && store.openDocument(store.activeDocId)"
    />

    <TaxKbNoteViewer
      v-else-if="store.activeNoteId || store.noteLoading || store.noteError"
      :note="store.noteDetail"
      :loading="store.noteLoading"
      :error="store.noteError"
      :note-company-id="activeNoteCompanyId"
      :note-company-name="isCompanyNoteScope ? companyName : null"
      :readonly-reason="activeNotesReadonlyReason"
      @back="store.clearNote()"
      @edit="openEditGlobalNote"
      @open-compare="openCompareFromNote"
      @deleted="runNotesSearch(notePage)"
      @retry="store.activeNoteId && store.openNote(store.activeNoteId, activeNoteCompanyId)"
    />

    <template v-else>
      <div v-if="companyId" class="tabs" role="tablist" aria-label="知识库范围">
        <button
          type="button"
          role="tab"
          :aria-selected="viewMode === 'library'"
          @click="viewMode = 'library'; store.clearDocument(); store.clearNote()"
        >全部公开知识库</button>
        <button
          type="button"
          role="tab"
          :aria-selected="viewMode === 'matches'"
          @click="viewMode = 'matches'; store.clearDocument(); store.clearNote(); refreshMatches()"
        >本公司适用政策（本机匹配）</button>
      </div>

      <template v-if="viewMode === 'library'">
        <div class="tabs tax-kb-authority-tabs" role="tablist" aria-label="权威层级筛选">
          <button
            type="button"
            role="tab"
            :aria-selected="authorityTab === 'A_STATUTE'"
            @click="selectTab('A_STATUTE')"
          >A 级政策原文</button>
          <button
            type="button"
            role="tab"
            :aria-selected="authorityTab === 'B_OFFICIAL_QA'"
            @click="selectTab('B_OFFICIAL_QA')"
          >12366 实务问答</button>
          <button
            type="button"
            role="tab"
            :aria-selected="authorityTab === ''"
            @click="selectTab('')"
          >全部层级</button>
          <button
            type="button"
            role="tab"
            :aria-selected="authorityTab === 'NOTES'"
            @click="selectTab('NOTES')"
          >解读笔记（{{ scopeNoteLabel }}）</button>
        </div>

        <template v-if="authorityTab === 'NOTES'">
          <div v-if="companyId" class="period-segment" role="group" aria-label="解读笔记归档范围">
            <button
              type="button"
              :aria-pressed="noteScope === 'global'"
              @click="switchNoteScope('global')"
            >全局解读笔记</button>
            <button
              type="button"
              :aria-pressed="noteScope === 'company'"
              @click="switchNoteScope('company')"
            >本公司资料夹笔记</button>
          </div>
          <p v-if="activeNotesReadonlyReason" class="overview-notice overview-notice--warn" role="status">
            {{ activeNotesReadonlyReason }}
          </p>
          <p v-else-if="isCompanyNoteScope" class="muted">
            公司级笔记保存在本公司资料夹「税务解读笔记」内，可写本公司名称与税号；不会进入全局笔记或公共知识库。
          </p>
          <form class="filters tax-kb-filters" @submit.prevent="runNotesSearch(1)">
            <label class="field tax-kb-filters__search">
              <span>检索{{ scopeNoteLabel }}解读笔记（标题 / 正文 / 文号）</span>
              <input
                v-model="noteQuery"
                maxlength="100"
                placeholder="输入关键字搜索已保存的外部 Agent 解读笔记"
              >
            </label>
            <label class="field">
              <span>税种标签</span>
              <select v-model="noteTag" @change="runNotesSearch(1)">
                <option value="">全部税种</option>
                <option v-for="tag in TAX_KB_TAGS" :key="tag" :value="tag">{{ tag }}</option>
              </select>
            </label>
            <label class="field">
              <span>复核状态</span>
              <select v-model="noteReviewStatus" @change="runNotesSearch(1)">
                <option value="">全部状态</option>
                <option value="ai_draft">AI 解读草稿</option>
                <option value="human_reviewed">已人工复核</option>
              </select>
            </label>
            <label class="tax-kb-checkbox">
              <input v-model="noteStaleOnly" type="checkbox" @change="runNotesSearch(1)">
              <span>仅看引用已变更</span>
            </label>
            <div class="actions">
              <button type="submit" class="primary" :disabled="store.notesLoading || Boolean(activeNotesReadonlyReason)">筛选</button>
              <button type="button" class="ghost" :disabled="store.notesLoading || Boolean(activeNotesReadonlyReason)" @click="resetNoteFilters">清空</button>
              <button type="button" class="primary" :disabled="Boolean(activeNotesReadonlyReason)" @click="openCreateGlobalNote">新建 / 粘贴解读笔记</button>
            </div>
          </form>

          <p v-if="store.notesError" class="banner banner--error" role="alert">{{ store.notesError }}</p>
          <div v-if="store.notesLoading" class="tax-kb-loading muted" aria-busy="true">正在读取{{ scopeNoteLabel }}解读笔记…</div>
          <div v-else-if="!activeNotesReadonlyReason && !store.notesResult?.items.length" class="empty-state">
            <b>暂无符合条件的{{ scopeNoteLabel }}解读笔记</b>
            <span v-if="isCompanyNoteScope">公司级笔记保存在本公司资料夹「税务解读笔记」内，独立于政策缓存。可点击上方「新建 / 粘贴解读笔记」归档外部 Agent 的解答。</span>
            <span v-else>全局解读笔记独立于政策缓存目录保存（清缓存不会删除）。可点击上方「新建 / 粘贴解读笔记」导入外部 Agent 的解答。</span>
          </div>
          <ul v-else-if="!activeNotesReadonlyReason && store.notesResult?.items.length" class="tax-kb-doc-list">
            <li v-for="note in store.notesResult.items" :key="note.note_id" class="tax-kb-doc-card">
              <div class="tax-kb-doc-card__main">
                <div class="tax-kb-doc-card__tags">
                  <span class="tag" :class="note.review_status === 'human_reviewed' ? 'pill-ok' : 'pill-warn'">
                    {{ scopeNoteLabel }}笔记 · {{ note.review_status === "human_reviewed" ? "已人工复核" : "AI 草稿" }}
                  </span>
                  <span class="tag">{{ AGENT_SOURCE_LABELS[note.agent_source] ?? note.agent_source }}</span>
                  <span v-if="note.stale_count > 0" class="tag pill-danger">所引法规已变化（{{ note.stale_count }}）</span>
                  <span class="tag">关联法规 {{ note.related_docs.length }} 篇</span>
                </div>
                <button
                  type="button"
                  class="tax-kb-doc-card__title"
                  @click="store.openNote(note.note_id, activeNoteCompanyId)"
                >{{ note.title }}</button>
                <p class="muted tax-kb-doc-card__meta">
                  <span>{{ note.updated_at }} · {{ regionLabel(note.region_code) }} · r{{ note.revision }}</span>
                </p>
                <p class="muted tax-kb-doc-card__excerpt">{{ note.excerpt }}</p>
                <div v-if="note.tax_tags.length" class="tax-kb-doc-card__tax-tags">
                  <span v-for="tag in note.tax_tags" :key="tag" class="tag">{{ tag }}</span>
                </div>
              </div>
              <div class="actions">
                <button type="button" class="primary" @click="store.openNote(note.note_id, activeNoteCompanyId)">阅读笔记</button>
                <button
                  v-if="note.related_docs[0]?.doc_id"
                  type="button"
                  class="ghost"
                  @click="openCompareFromNote(note.related_docs[0].doc_id, note.note_id)"
                >对照原文</button>
              </div>
            </li>
          </ul>

          <div v-if="notePageCount > 1" class="actions">
            <button type="button" :disabled="store.notesLoading || notePage <= 1" @click="runNotesSearch(notePage - 1)">上一页</button>
            <span class="muted">第 {{ notePage }} / {{ notePageCount }} 页（共 {{ store.notesResult?.total ?? 0 }} 篇）</span>
            <button type="button" :disabled="store.notesLoading || notePage >= notePageCount" @click="runNotesSearch(notePage + 1)">下一页</button>
          </div>
        </template>

        <template v-else>
          <form class="filters tax-kb-filters" @submit.prevent="runSearch(1)">
            <label class="field tax-kb-filters__search">
              <span>检索词（禁含公司名、税号或流水）</span>
              <input
                v-model="queryText"
                maxlength="100"
                placeholder="输入政策标题、文号或税种关键词，如 增值税 / 小规模"
              >
            </label>
            <label class="field">
              <span>适用地区</span>
              <select v-model="regionCode" @change="runSearch(1)">
                <option value="">全部地区</option>
                <option v-for="reg in TAX_KB_REGIONS" :key="reg.code" :value="reg.code">{{ reg.label }}</option>
              </select>
            </label>
            <label class="field">
              <span>税种标签</span>
              <select v-model="taxTag" @change="runSearch(1)">
                <option value="">全部税种</option>
                <option v-for="tag in TAX_KB_TAGS" :key="tag" :value="tag">{{ tag }}</option>
              </select>
            </label>
            <label class="field">
              <span>效力状态</span>
              <select v-model="effectiveStatus" @change="runSearch(1)">
                <option value="">全部有效性</option>
                <option v-for="(label, key) in EFFECTIVE_LABELS" :key="key" :value="key">{{ label }}</option>
              </select>
            </label>
            <label class="tax-kb-checkbox">
              <input v-model="includeInvalid" type="checkbox" @change="runSearch(1)">
              <span>含已废止文件</span>
            </label>
            <div class="actions">
              <button type="submit" class="primary" :disabled="store.searchLoading">检索</button>
              <button type="button" class="ghost" :disabled="store.searchLoading" @click="resetFilters">清空</button>
            </div>
          </form>

          <div v-if="store.searchError" class="banner banner--error" role="alert">
            <strong>{{ store.searchError }}</strong>
            <ul v-if="store.searchErrorReasons.length">
              <li v-for="(reason, idx) in store.searchErrorReasons" :key="idx">{{ reason }}</li>
            </ul>
          </div>

          <p v-if="store.searchResult?.notice" class="overview-notice overview-notice--warn" role="status">
            {{ store.searchResult.notice }}
          </p>

          <div v-if="store.searchLoading" class="tax-kb-loading muted" aria-busy="true">正在检索税务公开知识库…</div>

          <div v-else-if="!store.searchResult?.items.length" class="empty-state">
            <b>未找到符合条件的税务文档</b>
            <span>当前本机已缓存 {{ store.status?.cache?.document_count ?? 0 }} 篇政策文档；可输入关键词联网检索官方 36 省统一税费知识库，或在设置页导入策展种子包。</span>
          </div>

          <ul v-else class="tax-kb-doc-list">
            <li v-for="item in store.searchResult.items" :key="item.doc_id" class="tax-kb-doc-card">
              <div class="tax-kb-doc-card__main">
                <div class="tax-kb-doc-card__tags">
                  <span class="tag" :class="item.authority_level === 'A_STATUTE' ? 'pill-ok' : ''">
                    {{ AUTHORITY_LABELS[item.authority_level] ?? item.authority_level }}
                  </span>
                  <span
                    v-if="item.effective_status"
                    class="tag"
                    :class="item.effective_status === 'VALID' ? 'pill-ok' : item.effective_status === 'INVALID' ? 'pill-danger' : 'pill-warn'"
                  >{{ EFFECTIVE_LABELS[item.effective_status] ?? item.effective_status }}</span>
                  <span class="tag" :class="item.cached ? 'pill-ok' : ''">{{ item.cached ? "已缓存" : "在线索引" }}</span>
                  <span v-if="item.pinned" class="tag pill-ok">已钉选</span>
                </div>
                <button
                  type="button"
                  class="tax-kb-doc-card__title"
                  @click="openPolicyDoc(item.doc_id)"
                >{{ item.title }}</button>
                <p class="muted tax-kb-doc-card__meta">
                  <span v-if="item.doc_no">{{ item.doc_no }} · </span>
                  <span v-if="item.issuer">{{ item.issuer }} · </span>
                  <span v-if="item.publish_date">{{ item.publish_date }} · </span>
                  <span>{{ regionLabel(item.region_code) }}</span>
                </p>
                <div v-if="item.tax_tags?.length" class="tax-kb-doc-card__tax-tags">
                  <span v-for="tag in item.tax_tags" :key="tag" class="tag">{{ tag }}</span>
                </div>
              </div>
              <div class="actions">
                <button type="button" class="primary" @click="openPolicyDoc(item.doc_id)">阅读原文</button>
                <button
                  v-if="item.cached"
                  type="button"
                  class="ghost"
                  :disabled="store.pinBusyId === item.doc_id"
                  @click="onPinToggle(item.doc_id, !item.pinned)"
                >{{ item.pinned ? "取消钉选" : "钉选常驻" }}</button>
              </div>
            </li>
          </ul>

          <div v-if="pageCount > 1" class="actions">
            <button type="button" :disabled="store.searchLoading || page <= 1" @click="runSearch(page - 1)">上一页</button>
            <span class="muted">第 {{ page }} / {{ pageCount }} 页（共 {{ store.searchResult?.total ?? 0 }} 篇）</span>
            <button type="button" :disabled="store.searchLoading || page >= pageCount" @click="runSearch(page + 1)">下一页</button>
          </div>
        </template>
      </template>

      <template v-else>
        <p v-if="store.matchesError" class="banner banner--error" role="alert">{{ store.matchesError }}</p>
        <template v-else-if="store.companyMatches">
          <p class="overview-notice" role="status">{{ store.companyMatches.notice }}</p>
          <p
            v-if="store.companyMatches.unavailable_dimensions.length"
            class="overview-notice overview-notice--warn"
            role="status"
          >
            以下企业画像维度当前未登记，系统未作猜测匹配：{{ store.companyMatches.unavailable_dimensions.join("、") }}
          </p>
          <div v-if="!store.companyMatches.items.length" class="empty-state">
            <b>当前本机缓存中暂无匹配的适用政策</b>
            <span>请确认已在公司档案设置纳税人身份、地区码、会计准则或行业，或在全部知识库标签下浏览/导入政策文档。</span>
          </div>
          <ul v-else class="tax-kb-doc-list">
            <li v-for="item in store.companyMatches.items" :key="item.doc_id" class="tax-kb-doc-card">
              <div class="tax-kb-doc-card__main">
                <div class="tax-kb-doc-card__tags">
                  <span class="tag pill-ok">{{ AUTHORITY_LABELS[item.authority_level] ?? item.authority_level }}</span>
                  <span v-for="reason in item.match_reasons" :key="reason" class="tag">{{ reason }}</span>
                </div>
                <button
                  type="button"
                  class="tax-kb-doc-card__title"
                  @click="openPolicyDoc(item.doc_id)"
                >{{ item.title }}</button>
                <p class="muted tax-kb-doc-card__meta">
                  <span v-if="item.doc_no">{{ item.doc_no }} · </span>
                  <span v-if="item.issuer">{{ item.issuer }}</span>
                </p>
              </div>
              <div class="actions">
                <button type="button" class="primary" @click="openPolicyDoc(item.doc_id)">阅读原文</button>
              </div>
            </li>
          </ul>
        </template>
      </template>
    </template>

    <TaxKbNoteEditorModal
      :open="noteModalOpen"
      :editing-note="editingNote"
      :note-company-id="activeNoteCompanyId"
      :note-company-name="isCompanyNoteScope ? companyName : null"
      :readonly-reason="activeNotesReadonlyReason"
      @close="noteModalOpen = false"
      @saved="onGlobalNoteSaved"
    />
  </section>
</template>
