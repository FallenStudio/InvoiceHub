<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { ApiError } from "../api/client";
import { errorText } from "../format";
import {
  AGENT_SOURCE_LABELS,
  AUTHORITY_LABELS,
  EFFECTIVE_LABELS,
  TAX_KB_QUICK_QUERIES,
  TAX_KB_REGIONS,
  TAX_KB_TAGS,
  formatKbBytes,
  regionLabel,
  taxKbSourceLabel,
  type TaxKbAuthorityLevel,
  type TaxKbEffectiveStatus,
  type TaxKbNoteItem,
  type TaxKbSearchScope,
  useTaxKbStore,
} from "../stores/taxKb";
import { toast } from "../toast";
import TaxFilingCalendarCard from "./TaxFilingCalendarCard.vue";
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

type TaxKbLibraryTab = "" | TaxKbAuthorityLevel | "CALENDAR" | "NOTES";

const viewMode = ref<"library" | "matches">(props.companyId && props.initialMode === "matches" ? "matches" : "library");
const queryText = ref("");
// Default to "" ("全部") so both A-level official statutes and B-level 12366 Q&As are immediately visible.
const authorityTab = ref<TaxKbLibraryTab>("");
// Explicit search scope: "online" sends scope=auto (online + local), "local" sends scope=local (local cache only).
const searchScope = ref<"online" | "local">("online");
const regionCode = ref("");
const taxTag = ref("");
const effectiveStatus = ref<"" | TaxKbEffectiveStatus>("");
const includeInvalid = ref(false);
const showAdvancedFilters = ref(false);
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
const onlineToggleBusy = ref(false);

const PAGE_SIZE = 20;
const pageCount = computed(() => Math.max(1, Math.ceil((store.searchResult?.total ?? 0) / PAGE_SIZE)));
const notePageCount = computed(() => Math.max(1, Math.ceil((store.notesResult?.total ?? 0) / PAGE_SIZE)));
const activeNoteCompanyId = computed(() => (noteScope.value === "company" && props.companyId ? props.companyId : null));
const isCompanyNoteScope = computed(() => Boolean(activeNoteCompanyId.value));
const activeNotesReadonlyReason = computed(() => (isCompanyNoteScope.value ? props.companyNotesReadonlyReason : ""));
const scopeNoteLabel = computed(() => (isCompanyNoteScope.value ? "本公司" : "全局"));
const isOnlineEnabled = computed(() => store.status?.mode !== "offline_only");
const activeAdvancedCount = computed(
  () => Number(Boolean(taxTag.value)) + Number(Boolean(effectiveStatus.value)) + Number(includeInvalid.value),
);

const effectiveRequestScope = computed<TaxKbSearchScope>(() => {
  if (!isOnlineEnabled.value || searchScope.value === "local") return "local";
  return "auto";
});

const resultOriginBanner = computed<{ tone: "ok" | "warn" | "neutral"; label: string; detail: string } | null>(() => {
  const result = store.searchResult;
  if (!result) return null;
  if (result.mode === "online") {
    return {
      tone: "ok",
      label: "实时联网结果",
      detail: `已检索免登录官方源并合并本机缓存，共 ${result.total} 条（点击「阅读原文」自动缓存到本机）`,
    };
  }
  if (result.mode === "cache_fresh") {
    return {
      tone: "ok",
      label: "近期联网缓存",
      detail: `命中近期官方检索结果，共 ${result.total} 条`,
    };
  }
  if (result.mode === "offline_cache") {
    return {
      tone: "warn",
      label: "已回退本机缓存",
      detail: `当前展示本机已存文档，共 ${result.total} 条`,
    };
  }
  if (effectiveRequestScope.value === "local") {
    return {
      tone: "neutral",
      label: "仅查本机缓存",
      detail: isOnlineEnabled.value
        ? `当前已选「仅查本机」，未发起联网请求（本机共命中 ${result.total} 篇）`
        : `当前为「仅离线缓存」模式，共命中 ${result.total} 篇`,
    };
  }
  return {
    tone: "neutral",
    label: "本机已存政策",
    detail: `共 ${result.total} 篇；输入关键词或点击上方热搜词即可实时联网查总局法规与 12366 问答`,
  };
});

async function runSearch(targetPage = 1): Promise<void> {
  page.value = targetPage;
  actionError.value = "";
  if (authorityTab.value === "NOTES") {
    await runNotesSearch(1);
    return;
  }
  if (authorityTab.value === "CALENDAR") {
    return;
  }
  await store.search({
    q: queryText.value,
    scope: effectiveRequestScope.value,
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

function applyQuickQuery(term: string): void {
  queryText.value = term;
  if (isOnlineEnabled.value) {
    searchScope.value = "online";
  }
  if (authorityTab.value === "NOTES" || authorityTab.value === "CALENDAR") {
    authorityTab.value = "";
  }
  void runSearch(1);
}

function setSearchScope(next: "online" | "local"): void {
  if (next === "online" && !isOnlineEnabled.value) return;
  if (searchScope.value === next) return;
  searchScope.value = next;
  void runSearch(1);
}

async function toggleOnlineMode(): Promise<void> {
  if (onlineToggleBusy.value || store.settingsSaving) return;
  const current = store.status;
  if (!current) {
    await store.loadStatus(false);
    return;
  }
  const nextOnline = !current.settings.online_enabled;
  onlineToggleBusy.value = true;
  actionError.value = "";
  try {
    await store.updateSettings({
      revision: current.settings.revision,
      cache_budget_mib: current.settings.cache_budget_mib,
      online_enabled: nextOnline,
      default_region_code: current.settings.default_region_code,
    });
    searchScope.value = nextOnline ? "online" : "local";
    toast(nextOnline ? "已开启联网查询（总局法规库 · 36 省知识库 · 12366）" : "已切换为仅查本机离线缓存");
    if (authorityTab.value !== "NOTES" && authorityTab.value !== "CALENDAR") {
      await runSearch(1);
    }
  } catch (cause) {
    actionError.value = cause instanceof ApiError ? cause.message : errorText(cause);
    if (cause instanceof ApiError && cause.status === 409) {
      await store.loadStatus(false);
    }
  } finally {
    onlineToggleBusy.value = false;
  }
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

function selectTab(tab: TaxKbLibraryTab): void {
  authorityTab.value = tab;
  if (tab === "NOTES") {
    void runNotesSearch(1);
  } else if (tab !== "CALENDAR") {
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
  () => store.status?.mode,
  (mode) => {
    if (mode === "offline_only") {
      searchScope.value = "local";
    }
  },
);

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

onMounted(async () => {
  store.setNotesCompany(null);
  noteScope.value = "global";
  if (props.embedded) {
    store.clearDocument();
    store.clearNote();
  }
  const status = await store.loadStatus(false);
  if (status?.mode === "offline_only") {
    searchScope.value = "local";
  }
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
            <h2>{{ companyName ? `${companyName} · 税务公开知识库与 12366 实务问答` : "税务公开知识库与 12366 实务问答 · 办税日历" }}</h2>
            <p class="muted">免登录直连国家税务总局法规库、36 省统一税费知识库与 12366 办税日历；读过的原文自动存本机，外发查询自动拦截公司名与税号。</p>
          </div>
        </div>
        <div class="tax-kb-status-bar__pills">
          <span
            v-if="store.status"
            class="tag tax-kb-mode-pill"
            :class="isOnlineEnabled ? 'pill-ok' : 'pill-warn'"
          >
            <i class="tax-kb-live-dot" :class="isOnlineEnabled ? 'is-online' : 'is-offline'" aria-hidden="true" />
            {{ isOnlineEnabled ? "联网优先 + 本机缓存" : "仅离线缓存模式" }}
          </span>
          <span
            v-if="store.status"
            class="tag"
            :class="store.status.online_search_configured ? 'pill-ok' : 'pill-warn'"
          >
            {{
              store.status.online_search_configured
                ? `免登录官方三源已接入（总局法规库 · ${store.status.znhd_province_count ?? 36} 省知识库 · 12366 日历）`
                : "官方在线搜索未配置（仅查本机缓存）"
            }}
          </span>
          <span v-if="store.status?.cache" class="tag">
            本机缓存 {{ store.status.cache.document_count }} 篇 · {{ formatKbBytes(store.status.cache.used_bytes) }} / {{ formatKbBytes(store.status.cache.budget_bytes) }}（钉选 {{ store.status.cache.pinned_count }}）
          </span>
          <span v-if="store.status?.notes" class="tag">
            全局笔记 {{ store.status.notes.count }} 篇（清缓存不删除）
          </span>
        </div>
      </div>

      <div class="tax-kb-status-bar__actions">
        <button
          v-if="store.status"
          type="button"
          :class="isOnlineEnabled ? 'ghost' : 'primary'"
          :disabled="onlineToggleBusy || store.settingsSaving"
          @click="toggleOnlineMode"
        >{{ onlineToggleBusy ? "切换中…" : isOnlineEnabled ? "切到仅离线" : "开启联网" }}</button>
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
        <div class="tabs tax-kb-authority-tabs" role="tablist" aria-label="知识库栏目">
          <button
            type="button"
            role="tab"
            :aria-selected="authorityTab === ''"
            @click="selectTab('')"
          >全部（法规 + 问答）</button>
          <button
            type="button"
            role="tab"
            :aria-selected="authorityTab === 'A_STATUTE'"
            @click="selectTab('A_STATUTE')"
          >官方政策原文</button>
          <button
            type="button"
            role="tab"
            :aria-selected="authorityTab === 'B_OFFICIAL_QA'"
            @click="selectTab('B_OFFICIAL_QA')"
          >12366 实务问答</button>
          <button
            type="button"
            role="tab"
            :aria-selected="authorityTab === 'CALENDAR'"
            @click="selectTab('CALENDAR')"
          >月度办税日历</button>
          <button
            type="button"
            role="tab"
            :aria-selected="authorityTab === 'NOTES'"
            @click="selectTab('NOTES')"
          >解读笔记（{{ scopeNoteLabel }}）</button>
        </div>

        <TaxFilingCalendarCard
          v-if="authorityTab === 'CALENDAR'"
          :default-region-code="regionCode || store.status?.settings?.default_region_code || ''"
          @open-settings="emit('openSettings')"
        />

        <template v-else-if="authorityTab === 'NOTES'">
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
                placeholder="输入关键字搜索已保存的 AI / 人工解读笔记"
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
            <span v-if="isCompanyNoteScope">公司级笔记保存在本公司资料夹「税务解读笔记」内，独立于政策缓存。可点击上方「新建 / 粘贴解读笔记」保存 AI 或人工整理结果。</span>
            <span v-else>全局解读笔记独立于政策缓存目录保存（清缓存不会删除）。可点击上方「新建 / 粘贴解读笔记」保存 AI 或人工整理结果。</span>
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
          <form class="tax-kb-search-box tax-kb-filters" @submit.prevent="runSearch(1)">
            <div class="tax-kb-search-row">
              <label class="field tax-kb-filters__search">
                <span>查政策、文号或 12366 问答（自动防外发公司名与税号）</span>
                <input
                  v-model="queryText"
                  maxlength="100"
                  placeholder="输入关键词，如：小规模纳税人免税 / 数电票 / 进项抵扣"
                >
              </label>

              <div class="field tax-kb-scope-field">
                <span>查询范围</span>
                <div class="period-segment" role="group" aria-label="查询范围">
                  <button
                    type="button"
                    :aria-pressed="effectiveRequestScope === 'auto'"
                    :disabled="!isOnlineEnabled || store.searchLoading"
                    :title="isOnlineEnabled ? '联网检索总局法规库与 36 省知识库，同时合并本机缓存' : '当前为仅离线模式，点击顶部「开启联网」即可启用'"
                    @click="setSearchScope('online')"
                  >联网 + 本机</button>
                  <button
                    type="button"
                    :aria-pressed="effectiveRequestScope === 'local'"
                    :disabled="store.searchLoading"
                    @click="setSearchScope('local')"
                  >仅查本机（{{ store.status?.cache?.document_count ?? 0 }}）</button>
                </div>
              </div>

              <label class="field tax-kb-region-field">
                <span>适用地区</span>
                <select v-model="regionCode" @change="runSearch(1)">
                  <option value="">全部地区</option>
                  <option v-for="reg in TAX_KB_REGIONS" :key="reg.code" :value="reg.code">{{ reg.label }}</option>
                </select>
              </label>

              <div class="actions tax-kb-search-actions">
                <button type="submit" class="primary" :disabled="store.searchLoading">检索</button>
                <button type="button" class="ghost" :disabled="store.searchLoading" @click="resetFilters">清空</button>
                <button
                  type="button"
                  class="ghost"
                  :aria-expanded="showAdvancedFilters"
                  @click="showAdvancedFilters = !showAdvancedFilters"
                >更多筛选{{ activeAdvancedCount ? `（${activeAdvancedCount}）` : "" }}</button>
              </div>
            </div>

            <div v-if="showAdvancedFilters" class="tax-kb-advanced-row">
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
            </div>

            <div class="tax-kb-quick-bar" aria-label="常用检索词">
              <span class="muted">一键热搜：</span>
              <button
                v-for="term in TAX_KB_QUICK_QUERIES"
                :key="term"
                type="button"
                class="tax-kb-quick-chip"
                :class="{ 'is-active': queryText.trim() === term }"
                :disabled="store.searchLoading"
                @click="applyQuickQuery(term)"
              >{{ term }}</button>
            </div>
          </form>

          <div v-if="store.searchError" class="banner banner--error" role="alert">
            <strong>{{ store.searchError }}</strong>
            <ul v-if="store.searchErrorReasons.length">
              <li v-for="(reason, idx) in store.searchErrorReasons" :key="idx">{{ reason }}</li>
            </ul>
          </div>

          <div v-if="resultOriginBanner" class="tax-kb-origin-strip" role="status">
            <span
              class="tag"
              :class="resultOriginBanner.tone === 'ok' ? 'pill-ok' : resultOriginBanner.tone === 'warn' ? 'pill-warn' : ''"
            >{{ resultOriginBanner.label }}</span>
            <span class="muted">{{ resultOriginBanner.detail }}</span>
            <button
              v-if="effectiveRequestScope === 'local' && isOnlineEnabled"
              type="button"
              class="link"
              @click="setSearchScope('online')"
            >切回联网 + 本机</button>
          </div>

          <p v-if="store.searchResult?.notice" class="overview-notice overview-notice--warn" role="status">
            {{ store.searchResult.notice }}
          </p>

          <div v-if="store.searchLoading" class="tax-kb-loading muted" aria-busy="true">
            {{ effectiveRequestScope === "local" ? "正在本机缓存中检索…" : "正在检索免登录官方三源与本机缓存…" }}
          </div>

          <div v-else-if="!store.searchResult?.items?.length" class="empty-state">
            <b>未找到符合条件的税务文档</b>
            <span>
              当前本机已存 {{ store.status?.cache?.document_count ?? 0 }} 篇政策文档；
              {{
                effectiveRequestScope === "local" && isOnlineEnabled
                  ? "当前仅在查本机缓存，可切回「联网 + 本机」检索总局法规库与 36 省知识库。"
                  : "可点上方热搜词或输入关键词实时联网查总局法规库与 36 省 12366 问答。"
              }}
            </span>
          </div>

          <ul v-else class="tax-kb-doc-list">
            <li v-for="item in store.searchResult.items" :key="item.doc_id" class="tax-kb-doc-card">
              <div class="tax-kb-doc-card__main">
                <div class="tax-kb-doc-card__tags">
                  <span class="tag" :class="item.authority_level === 'A_STATUTE' ? 'pill-ok' : ''">
                    {{ AUTHORITY_LABELS[item.authority_level] ?? item.authority_level }}
                  </span>
                  <span v-if="taxKbSourceLabel(item.source_id, item.raw_url)" class="tag">
                    {{ taxKbSourceLabel(item.source_id, item.raw_url) }}
                  </span>
                  <span
                    v-if="item.effective_status"
                    class="tag"
                    :class="item.effective_status === 'VALID' ? 'pill-ok' : item.effective_status === 'INVALID' ? 'pill-danger' : 'pill-warn'"
                  >{{ EFFECTIVE_LABELS[item.effective_status] ?? item.effective_status }}</span>
                  <span class="tag" :class="item.cached ? 'pill-ok' : ''">{{ item.cached ? "本机已存" : "在线待读" }}</span>
                  <span v-if="item.pinned" class="tag pill-ok">已钉选常驻</span>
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
