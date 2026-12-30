<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, shallowRef, watch } from "vue";
import { ApiError } from "../api/client";
import { errorText } from "../format";
import {
  AGENT_SOURCE_LABELS,
  taxKbAuthorityLabel,
  isTaxForm,
  documentRegion,
  extractTaxKbError,
  type TaxKbCatalogNode,
  type TaxKbRelationItem,
  MAX_QUICK_QUERIES,
  MAX_QUICK_QUERY_LENGTH,
  normalizeTaxKbProvinceCode,
  taxKbOfficialStation,
  taxKbQueryRegion,
  TAX_KB_CATEGORIES,
  EFFECTIVE_LABELS,
  TAX_KB_QUICK_QUERIES,
  TAX_KB_QUERY_REGIONS,
  TAX_KB_SORT_LABELS,
  TAX_KB_SPECIALIZED_SOURCES,
  TAX_KB_TAGS,
  formatKbBytes,
  regionLabel,
  taxKbSourceLabel,
  type TaxKbAuthorityLevel,
  type TaxKbEffectiveStatus,
  type TaxKbNoteItem,
  type TaxKbSort,
  type TaxKbSpecializedSource,
  useTaxKbStore,
} from "../stores/taxKb";
import { sanitizeHttpsUrl } from "../taxKbMarkdown";
import { toast } from "../toast";
import TaxAgentPromptExamples from "./TaxAgentPromptExamples.vue";
import TaxFilingCalendarCard from "./TaxFilingCalendarCard.vue";
import TaxKbNoteEditorModal from "./TaxKbNoteEditorModal.vue";
import TaxKbNoteViewer from "./TaxKbNoteViewer.vue";
import TaxKbReader from "./TaxKbReader.vue";
import TaxProposalApprovals from "./TaxProposalApprovals.vue";
import WorkspaceIcon from "./WorkspaceIcon.vue";
import WsModal from "./WsModal.vue";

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

type TaxKbLibraryTab = "" | TaxKbAuthorityLevel | TaxKbSpecializedSource | "PRIMARY" | "CALENDAR" | "NOTES";

const viewMode = ref<"library" | "matches">(props.companyId && props.initialMode === "matches" ? "matches" : "library");
const queryText = ref("");
const submittedQuery = ref("");
const selectedSort = ref<TaxKbSort | "">("");
const resolvedSort = computed(() => selectedSort.value || (submittedQuery.value ? "relevance" : "publish_date_desc"));
const authorityTab = ref<TaxKbLibraryTab>("PRIMARY");
const primaryCategory = ref("");
const searchScope = ref<"online" | "local">("online");
const regionCode = ref("");
const savedRegion = computed(() => normalizeTaxKbProvinceCode(store.status?.settings.default_region_code));
const defaultRegion = computed(() => taxKbQueryRegion(savedRegion.value));
const quickEditorOpen = ref(false);
const quickDraft = ref("");
const quickError = ref("");
const quickInput = ref<HTMLInputElement>();
const specializedSource = computed(() => {
  const tab = authorityTab.value;
  return tab === "chinatax_12366_guide" || tab === "chinatax_12366_law" ? tab : undefined;
});
const officialSection = computed(() => {
  const source = specializedSource.value;
  if (source) return TAX_KB_SPECIALIZED_SOURCES[source];
  if (authorityTab.value === "PRIMARY") {
    const station = taxKbOfficialStation(queryRegion.value || defaultRegion.value);
    const fallback = queryRegion.value === "320000" ? "江苏网页入口受限，参考北京站" : "本地入口未核验，参考北京站";
    return { ...station, label: station.fallback ? fallback : station.label };
  }
  if (authorityTab.value === "B_OFFICIAL_QA") return { label: "12366 平台", url: "https://12366.chinatax.gov.cn/" };
  return { label: "总局政策法规库", url: "https://fgk.chinatax.gov.cn/" };
});
const taxTag = ref("");
const effectiveStatus = ref<"" | TaxKbEffectiveStatus>("");
const includeInvalid = ref(false);
const showAdvancedFilters = ref(false);
const page = ref(1);
const jumpPage = ref<number | string>(1);
const totalChange = ref("");
const resultsStart = ref<HTMLElement | null>(null);
const docList = ref<HTMLElement | null>(null);
let returnDocId = "";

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
const tryPromptsOpen = ref(false);

const PAGE_SIZE = 20;
const pageCount = computed(() => {
  const result = store.searchResult;
  return result ? Math.max(1, Math.ceil(result.total / result.page_size)) : 1;
});
const canJump = computed(() => Number.isInteger(jumpPage.value) && Number(jumpPage.value) >= 1
  && Number(jumpPage.value) <= pageCount.value && Number(jumpPage.value) !== page.value);
const notePageCount = computed(() => Math.max(1, Math.ceil((store.notesResult?.total ?? 0) / PAGE_SIZE)));
const activeNoteCompanyId = computed(() => (noteScope.value === "company" && props.companyId ? props.companyId : null));
const isCompanyNoteScope = computed(() => Boolean(activeNoteCompanyId.value));
const activeNotesReadonlyReason = computed(() => (isCompanyNoteScope.value ? props.companyNotesReadonlyReason : ""));
const scopeNoteLabel = computed(() => (isCompanyNoteScope.value ? "本公司" : "全局"));
const isOnlineEnabled = computed(() => store.status?.settings.online_enabled === true);
const activeAdvancedCount = computed(
  () => Number(Boolean(taxTag.value)) + Number(Boolean(effectiveStatus.value)) + Number(includeInvalid.value),
);

const effectiveRequestScope = computed(() => isOnlineEnabled.value ? searchScope.value : "local");
const readerScope = computed(() => effectiveRequestScope.value === "local" || viewMode.value === "matches" ? "local" : "auto");

const localSearch = computed(() => effectiveRequestScope.value === "local");
// The 12366 forms have no province filter. Tax tags and validity are local
// document metadata and must not appear to filter an official page.
const queryRegion = computed(() => specializedSource.value ? "" : regionCode.value || (localSearch.value ? "" : defaultRegion.value));
const primaryOnline = computed(() => authorityTab.value === "PRIMARY" && !localSearch.value);
const catalogSource = computed(() => {
  if (localSearch.value) return;
  if (primaryOnline.value) return "chinatax_znhd";
  if (specializedSource.value === "chinatax_12366_guide") return specializedSource.value;
});
const catalog = shallowRef<TaxKbCatalogNode[]>([]);
const catalogOpen = ref(false);
const catalogLoading = ref(false);
const catalogError = ref("");
const path = ref<string[]>([]);
const submittedTopic = ref<TaxKbCatalogNode>();
const browsing = ref(false);
let catalogTurn = 0;

// Draft selections are independent of the list. Paging and retries only
// use the topic and keyword the user last explicitly submitted.
const levels = computed(() => {
  const children = new Map<string, TaxKbCatalogNode[]>();
  for (const node of catalog.value) {
    if (node.category && node.category !== primaryCategory.value) continue;
    const entries = children.get(node.parent_id) ?? [];
    entries.push(node);
    children.set(node.parent_id, entries);
  }
  const rows = [children.get("") ?? []];
  for (const id of path.value) {
    const next = children.get(id);
    if (next) rows.push(next);
  }
  return rows;
});
const draftTopic = computed(() => {
  const node = catalog.value.find(item => item.id === path.value.at(-1));
  return node?.parent_id || node?.group === "guide" ? node : undefined;
});

function resetCatalog(): void {
  catalogTurn++;
  catalog.value = [];
  catalogOpen.value = catalogLoading.value = browsing.value = false;
  catalogError.value = "";
  path.value = [];
  submittedTopic.value = undefined;
}
watch([authorityTab, queryRegion, primaryCategory, localSearch], resetCatalog, { flush: "sync" });

async function openCatalog(): Promise<void> {
  const source = catalogSource.value;
  if (!source) return;
  catalogOpen.value = true;
  if (primaryOnline.value && !primaryCategory.value) return;
  if (catalog.value.length || catalogLoading.value) return;
  const turn = ++catalogTurn;
  catalogLoading.value = true;
  catalogError.value = "";
  try {
    const nodes = await store.loadCatalog(source, queryRegion.value);
    if (turn === catalogTurn) catalog.value = nodes;
  } catch (cause) {
    if (turn === catalogTurn) catalogError.value = extractTaxKbError(cause).message;
  } finally {
    if (turn === catalogTurn) catalogLoading.value = false;
  }
}

function closeCatalog(): void {
  catalogOpen.value = false;
  path.value = [];
  let current = submittedTopic.value;
  while (current) {
    path.value.unshift(current.id);
    const parent = current.parent_id;
    current = catalog.value.find(node => node.id === parent);
  }
}

function chooseTopic(depth: number, event: Event): void {
  const id = (event.target as HTMLSelectElement).value;
  path.value = path.value.slice(0, depth).concat(id ? [id] : []);
}

function browseCatalog(): void {
  submittedQuery.value = "";
  submittedTopic.value = draftTopic.value;
  browsing.value = true;
  closeCatalog();
  void runSearch();
}

function clearTopic(): void {
  resetCatalog();
  void runSearch();
}

// A nationwide query uses the Beijing station. Show the requested scope
// independently of that host, including when a region has only a reference link.
function primaryRange(code: string): string {
  return code === "000000" ? "总局（全国）" : `总局 + ${regionLabel(code)}`;
}

function submitJump(): void {
  if (canJump.value) changePage(Number(jumpPage.value));
}

function selectPageNumber(event: FocusEvent): void {
  (event.target as HTMLInputElement).select();
}

const resultOriginBanner = computed(() => {
  const result = store.searchResult;
  if (!result) return null;
  const count = result.official_total != null ? `官网共 ${result.official_total} 条` : `本次返回 ${result.total} 条`;
  switch (result.mode) {
    case "online":
      return { label: "实时联网结果", tone: "pill-ok", detail: count };
    case "cache_fresh":
      return { label: "近期联网结果", tone: "", detail: count };
    case "online_unavailable":
      return { label: "联网查询暂不可用", tone: "pill-warn", detail: "" };
    case "online_query_required":
      return null;
    default:
      return { label: "本地缓存", tone: "", detail: `找到 ${result.total} 篇` };
  }
});

async function runSearch(targetPage = 1, submitQuery = false, paging = false): Promise<void> {
  const previousTotal = paging ? store.searchResult?.official_total : null;
  totalChange.value = "";
  page.value = targetPage;
  jumpPage.value = targetPage;
  actionError.value = "";
  if (authorityTab.value === "NOTES") {
    await runNotesSearch(1);
    return;
  }
  if (authorityTab.value === "CALENDAR") {
    return;
  }
  if (submitQuery) {
    submittedQuery.value = queryText.value.trim();
    submittedTopic.value = submittedQuery.value ? draftTopic.value : undefined;
    browsing.value = false;
    if (submittedQuery.value) closeCatalog();
  }
  const result = await store.search({
    q: submittedQuery.value,
    browse: browsing.value,
    topic_id: submittedTopic.value?.id,
    scope: effectiveRequestScope.value,
    sort_by: resolvedSort.value,
    source_id: authorityTab.value === "PRIMARY" ? "chinatax_znhd" : specializedSource.value,
    category: authorityTab.value === "PRIMARY" ? primaryCategory.value : "",
    authority_level: authorityTab.value === "A_STATUTE" || authorityTab.value === "B_OFFICIAL_QA" ? authorityTab.value : "",
    region_code: queryRegion.value,
    tax_tag: localSearch.value ? taxTag.value : "",
    effective_status: localSearch.value ? effectiveStatus.value : "",
    include_invalid: localSearch.value && includeInvalid.value,
    page: targetPage,
    page_size: primaryOnline.value ? 10 : PAGE_SIZE,
  });
  // The public index can change between two page requests, even for
  // identical filters. Use the current count without fetching extra pages.
  if (previousTotal != null && result?.official_total != null && previousTotal !== result.official_total) {
    totalChange.value = `官网总数从 ${previousTotal} 条变为 ${result.official_total} 条，翻页时可能有重复或遗漏。`;
  }
}

function changePage(target: number): void {
  if (store.searchLoading || !Number.isInteger(target) || target < 1) return;
  // Move before the list disappears so a long page cannot leave the user at
  // the footer of the replacement page. Keep the draft out of the request.
  resultsStart.value?.focus({ preventScroll: true });
  resultsStart.value?.scrollIntoView?.({ block: "start" });
  void runSearch(target, false, true);
}

function changeRegion(event: Event): void {
  regionCode.value = (event.target as HTMLSelectElement).value;
  void runSearch(1);
}

function changeSort(event: Event): void {
  selectedSort.value = (event.target as HTMLSelectElement).value as TaxKbSort;
  void runSearch(store.searchResult?.official_total != null ? page.value : 1);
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
  resetCatalog();
  queryText.value = "";
  selectedSort.value = "";
  primaryCategory.value = "";
  // Clearing a keyword must not switch a regional online lookup back
  // to the default station before the next column is browsed.
  if (localSearch.value) regionCode.value = "";
  taxTag.value = "";
  effectiveStatus.value = "";
  includeInvalid.value = false;
  void runSearch(1, true);
}

async function openQuickEditor(): Promise<void> {
  quickDraft.value = "";
  quickError.value = "";
  quickEditorOpen.value = true;
  // Wait for WsModal to focus the panel before focusing its field.
  await nextTick();
  await nextTick();
  quickInput.value?.focus();
}

function addQuickQuery(): void {
  quickError.value = store.addQuickQuery(quickDraft.value);
  if (!quickError.value) {
    quickEditorOpen.value = false;
    toast("常用词已添加");
  }
}

function removeQuickQuery(term: string): void {
  quickError.value = store.removeQuickQuery(term);
  // The focused button is about to disappear. Keep Escape inside the dialog.
  if (!quickError.value) quickInput.value?.focus();
}

function applyQuickQuery(term: string): void {
  queryText.value = term;
  if (authorityTab.value === "NOTES" || authorityTab.value === "CALENDAR") {
    authorityTab.value = "";
  }
  void runSearch(1, true);
}

function setSearchScope(next: "online" | "local"): void {
  if (next === "online" && !isOnlineEnabled.value) return;
  if (searchScope.value === next) return;
  // Switching to online must never submit a local-only term or unfinished text.
  if (next === "online") submittedQuery.value = "";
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
    if (nextOnline) submittedQuery.value = "";
    searchScope.value = nextOnline ? "online" : "local";
    toast(nextOnline ? "已开启联网查询（总局法规库 · 统一税费知识库 · 12366）" : "已切换为本地缓存");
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

const reference = ref<{ id: string; parent: string; url: string }>();
function openRelated(item: TaxKbRelationItem): void {
  if (!item.doc_id || (item.cached === false && readerScope.value === "local")) return;
  const parent = item.cached === false ? store.activeDocId : "";
  openPolicyDoc(item.doc_id, "insight", "", parent);
  reference.value = { id: item.doc_id, parent, url: sanitizeHttpsUrl(item.official_url) };
}

function openPolicyDoc(docId: string, rightTab: "insight" | "notes" = "insight", noteId = "", parent = ""): void {
  reference.value = undefined;
  if (docList.value) returnDocId = docId;
  readerInitialRightTab.value = rightTab;
  readerInitialNoteId.value = noteId;
  store.clearNote();
  void store.openDocument(docId, readerScope.value, parent);
}

async function backToList(): Promise<void> {
  store.clearDocument();
  store.clearNote();
  readerInitialRightTab.value = "insight";
  readerInitialNoteId.value = "";
  await nextTick();
  const title = Array.from(docList.value?.querySelectorAll<HTMLButtonElement>("[data-doc-id]") ?? [])
    .find((button) => button.dataset.docId === returnDocId);
  title?.focus({ preventScroll: true });
  title?.scrollIntoView?.({ block: "center" });
  returnDocId = "";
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
  (mode, previousMode) => {
    if (mode === "offline_only" && searchScope.value !== "local") {
      searchScope.value = "local";
      if (previousMode && !onlineToggleBusy.value && viewMode.value === "library") void runSearch(1);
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

function refreshApprovedNotes(): void {
  // Agent proposals target global notes and document insights. Refresh both the
  // open reader (notes tab + insight card) and the global notes list without disturbing company drafts.
  if (store.activeDocId) {
    if (!isCompanyNoteScope.value) {
      void store.loadDocNotes(store.activeDocId, null);
    }
    if (store.docDetail?.document.doc_id === store.activeDocId) {
      void store.openDocument(store.activeDocId, "local");
    }
  }
  if (authorityTab.value === "NOTES" && !isCompanyNoteScope.value && viewMode.value === "library") {
    void runNotesSearch(notePage.value);
  }
}
onUnmounted(() => window.removeEventListener("workspace:tax-kb-updated", refreshApprovedNotes));
onMounted(async () => {
  window.addEventListener("workspace:tax-kb-updated", refreshApprovedNotes);
  store.setNotesCompany(null);
  noteScope.value = "global";
  if (props.embedded) {
    store.clearDocument();
    store.clearNote();
  }
  const status = await store.loadStatus(false);
  regionCode.value = defaultRegion.value === "000000" ? "" : defaultRegion.value;
  if (!status || status.mode === "offline_only") {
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
      <div class="tax-kb-status-bar__title">
        <WorkspaceIcon name="book" />
        <h2>{{ companyName ? companyName + " · " : "" }}税务公开知识库与 12366 实务问答</h2>
      </div>
      <div class="tax-kb-status-bar__actions">
        <button
          type="button"
          class="ghost tax-kb-try-toggle"
          :aria-expanded="tryPromptsOpen"
          @click="tryPromptsOpen = !tryPromptsOpen"
        >试试这样用（问 Agent）{{ tryPromptsOpen ? " ▴" : " ▾" }}</button>
        <details v-if="store.status" class="tax-kb-connection">
          <summary>联网与缓存</summary>
          <div class="tax-kb-connection__body">
            <p>{{ isOnlineEnabled ? "已允许知识库和日历联网。阅读过的原文自动保存在本机。" : "已关闭联网，知识库和日历均不访问官网。" }}</p>
            <p v-if="store.status.cache" class="muted">
              已存 {{ store.status.cache.document_count }} 篇，钉选 {{ store.status.cache.pinned_count }} 篇 ·
              {{ formatKbBytes(store.status.cache.used_bytes) }} / {{ formatKbBytes(store.status.cache.budget_bytes) }}
            </p>
            <p v-if="store.status.notes" class="muted">全局笔记 {{ store.status.notes.count }} 篇，清缓存时保留。</p>
            <div class="actions">
              <button v-if="isOnlineEnabled" type="button" :disabled="onlineToggleBusy || store.settingsSaving" @click="toggleOnlineMode">
                {{ onlineToggleBusy ? "切换中…" : "关闭知识库与日历联网" }}
              </button>
              <button type="button" class="ghost" @click="emit('openSettings')">缓存与源设置</button>
            </div>
          </div>
        </details>
        <button v-if="store.status && !isOnlineEnabled" type="button" class="primary" :disabled="onlineToggleBusy || store.settingsSaving" @click="toggleOnlineMode">开启联网</button>
      </div>
    </header>

    <TaxAgentPromptExamples v-if="tryPromptsOpen" compact />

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
      @back="backToList"
      :online="readerScope !== 'local'"
      :reference-url="reference?.id === store.activeDocId ? reference.url : ''"
      @open-doc="openRelated"
      @toggle-pin="onPinToggle"
      @retry="store.activeDocId && store.openDocument(store.activeDocId, readerScope, reference?.id === store.activeDocId ? reference.parent : '')"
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
        >本公司政策候选（本机匹配）</button>
      </div>

      <template v-if="viewMode === 'library'">
        <div class="tabs tax-kb-authority-tabs" role="tablist" aria-label="知识库栏目">
          <button
            type="button"
            role="tab"
            :aria-selected="authorityTab === 'PRIMARY'"
            @click="selectTab('PRIMARY')"
          >税费知识库</button>
          <button
            type="button"
            role="tab"
            :aria-selected="authorityTab === ''"
            @click="selectTab('')"
          >综合检索</button>
          <button
            type="button"
            role="tab"
            :aria-selected="authorityTab === 'A_STATUTE'"
            @click="selectTab('A_STATUTE')"
          >政策原文</button>
          <button
            type="button"
            role="tab"
            :aria-selected="authorityTab === 'B_OFFICIAL_QA'"
            @click="selectTab('B_OFFICIAL_QA')"
          >实务问答</button>
          <button
            v-for="(source, key) in TAX_KB_SPECIALIZED_SOURCES"
            :key="key"
            type="button"
            role="tab"
            :aria-selected="authorityTab === key"
            :aria-label="source.label"
            @click="selectTab(key)"
          ><span class="tax-kb-tab-prefix">12366 </span>{{ source.label.replace("12366 ", "") }}</button>
          <button
            type="button"
            role="tab"
            :aria-selected="authorityTab === 'CALENDAR'"
            @click="selectTab('CALENDAR')"
            aria-label="月度办税日历"
          ><span class="tax-kb-tab-prefix">月度</span>办税日历</button>
          <button
            type="button"
            role="tab"
            :aria-selected="authorityTab === 'NOTES'"
            @click="selectTab('NOTES')"
            :aria-label="`解读笔记（${scopeNoteLabel}）`"
          >解读笔记<span class="tax-kb-tab-prefix">（{{ scopeNoteLabel }}）</span></button>
        </div>

        <TaxFilingCalendarCard
          v-if="authorityTab === 'CALENDAR'"
          :default-region-code="regionCode || store.status?.settings?.default_region_code || ''"
          :local-only="localSearch"
          @enable-online="isOnlineEnabled ? setSearchScope('online') : toggleOnlineMode()"
          @open-settings="emit('openSettings')"
        />

        <template v-else-if="authorityTab === 'NOTES'">
          <a class="tax-cal-card__ext" href="https://fgk.chinatax.gov.cn/" target="_blank" rel="noopener noreferrer">总局政策法规库官网 ↗</a>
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
                  <span v-if="note.stale_count > 0" class="tag pill-danger">{{ note.stale_refs.some(ref => ref.current_effective_status === null) ? "所引法规待核对" : "所引法规已变化" }}（{{ note.stale_count }}）</span>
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
                <a v-if="sanitizeHttpsUrl(note.related_docs[0]?.official_url)" class="tax-cal-card__ext"
                  :href="sanitizeHttpsUrl(note.related_docs[0]?.official_url)" target="_blank" rel="noopener noreferrer">查看引用官网 ↗</a>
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
          <form class="tax-kb-search-box tax-kb-filters" @submit.prevent="runSearch(1, true)">
            <div class="tax-kb-search-row">
              <label class="field tax-kb-filters__search">
                <span class="sr-only">检索关键词或文号</span>
                <input v-model="queryText" maxlength="100" placeholder="输入政策关键词、文号或办税事项">
              </label>
              <button type="submit" class="primary" :disabled="store.searchLoading">{{ store.searchLoading ? "检索中…" : "检索" }}</button>
              <button type="button" class="ghost" :disabled="store.searchLoading" @click="resetFilters">清空</button>
            </div>
            <div class="tax-kb-search-options">
              <div class="field tax-kb-scope-field">
                <span class="sr-only">查询范围</span>
                <div class="period-segment" role="group" aria-label="查询范围">
                  <button
                    type="button"
                    :aria-pressed="effectiveRequestScope === 'online'"
                    :disabled="!isOnlineEnabled || store.searchLoading || onlineToggleBusy"
                    :title="isOnlineEnabled ? '按关键词查询官方来源' : '在顶部开启联网即可使用'"
                    @click="setSearchScope('online')"
                  >联网查询</button>
                  <button
                    type="button"
                    :aria-pressed="effectiveRequestScope === 'local'"
                    :disabled="store.searchLoading"
                    @click="setSearchScope('local')"
                  >本地缓存</button>
                </div>
              </div>

              <label v-if="!specializedSource" class="field tax-kb-region-field">
                <span class="sr-only">{{ localSearch ? '适用地区' : '知识库查询地区' }}</span>
                <select aria-label="适用地区" :value="queryRegion" @change="changeRegion">
                  <option v-if="localSearch" value="">全部地区</option>
                  <option v-for="reg in TAX_KB_QUERY_REGIONS" :key="reg.code" :value="reg.code">
                    {{ primaryOnline ? primaryRange(reg.code) : reg.label }}
                  </option>
                </select>
              </label>

              <label v-if="authorityTab === 'PRIMARY'" class="field">
                <span class="sr-only">官方栏目</span>
                <select v-model="primaryCategory" aria-label="官方栏目" @change="runSearch(1)">
                  <option value="">全部栏目</option>
                  <option v-for="(label, code) in TAX_KB_CATEGORIES" :key="code" :value="String(code)">{{ label }}</option>
                </select>
              </label>
              <button
                v-if="localSearch"
                type="button"
                class="ghost"
                :aria-expanded="showAdvancedFilters"
                @click="showAdvancedFilters = !showAdvancedFilters"
              >更多筛选{{ activeAdvancedCount ? `（${activeAdvancedCount}）` : "" }}</button>
              <a class="tax-cal-card__ext" :href="officialSection.url" target="_blank" rel="noopener noreferrer">{{ officialSection.label }}官网 ↗</a>
            </div>
            <p v-if="!specializedSource && !localSearch && !regionCode && savedRegion !== defaultRegion" class="muted" role="status">
              原默认地区{{ regionLabel(savedRegion) }}暂未开放检索，本次使用总局范围。办税日历仍保留原地区。
            </p>
            <div v-if="localSearch && showAdvancedFilters" class="tax-kb-advanced-row">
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
              <button v-if="catalogSource" type="button" class="tax-kb-quick-chip"
                :aria-expanded="catalogOpen" @click="catalogOpen ? closeCatalog() : openCatalog()"
              >{{ primaryOnline ? "主题目录" : "指南目录" }} {{ catalogOpen ? "▴" : "▾" }}</button>
              <button v-if="primaryOnline && primaryCategory && !catalogOpen && !path.length" type="button"
                class="tax-kb-quick-chip" :disabled="store.searchLoading" @click="browseCatalog">浏览栏目</button>
              <span class="muted">常用词</span>
              <button
                v-for="term in [...TAX_KB_QUICK_QUERIES, ...store.customQueries]"
                :key="term"
                type="button"
                class="tax-kb-quick-chip"
                :class="{ 'is-active': submittedQuery === term }"
                :disabled="store.searchLoading"
                @click="applyQuickQuery(term)"
              >{{ term }}</button>
              <button type="button" class="tax-kb-quick-chip tax-kb-quick-add" aria-label="添加常用词"
                v-tooltip="'添加或管理常用词'" aria-haspopup="dialog" @click="openQuickEditor">+</button>
            </div>
            <div v-if="catalogOpen" class="tax-kb-catalog" role="group" aria-label="官网目录">
              <span v-if="catalogLoading" role="status">正在读取官网目录…</span>
              <template v-else-if="catalogError">
                <span role="alert">{{ catalogError }}</span>
                <button type="button" class="ghost" @click="openCatalog">重试目录</button>
              </template>
              <span v-else-if="primaryOnline && !primaryCategory" class="muted">请先在上方“全部栏目”中选择一个栏目，再按业务或场景浏览。</span>
              <template v-else>
                <select v-for="(nodes, index) in levels" :key="index" :aria-label="`第${index + 1}级目录`"
                  :value="path[index] ?? ''" @change="chooseTopic(index, $event)">
                  <option value="">{{ index ? "选择下级目录" : primaryOnline ? "选择主题分类" : "选择办税事项" }}</option>
                  <option v-for="node in nodes" :key="node.id" :value="node.id">{{ node.label }}</option>
                </select>
                <button type="button" class="ghost" :disabled="store.searchLoading || (!primaryOnline && !draftTopic)"
                  @click="browseCatalog">{{ draftTopic ? "浏览目录" : "浏览栏目" }}</button>
                <span class="muted">浏览时忽略输入框。点「检索」可在所选目录内查找。</span>
              </template>
            </div>
            <button v-if="submittedTopic" type="button" class="tax-kb-quick-chip is-active tax-kb-topic" @click="clearTopic">
              当前目录 · {{ submittedTopic.label }} ×
            </button>
          </form>

          <div ref="resultsStart" class="tax-kb-results-start" tabindex="-1" role="region" aria-label="检索结果">
            <div v-if="store.searchError" class="banner banner--error" role="alert">
              <strong>{{ store.searchError }}</strong>
              <ul v-if="store.searchErrorReasons.length">
                <li v-for="(reason, idx) in store.searchErrorReasons" :key="idx">{{ reason }}</li>
              </ul>
            </div>

            <div v-if="store.searchResult && resultOriginBanner" class="tax-kb-result-controls">
              <div v-if="resultOriginBanner" class="tax-kb-origin-strip" role="status">
                <span class="tag" :class="resultOriginBanner.tone">{{ resultOriginBanner.label }}</span>
                <strong v-if="submittedQuery">“{{ submittedQuery }}”</strong>
                <span v-if="primaryOnline">检索范围 · {{ primaryRange(queryRegion) }}</span>
                <span v-if="resultOriginBanner.detail" class="muted">{{ resultOriginBanner.detail }}</span>
                <span v-if="pageCount > 1 && page <= pageCount" class="tax-kb-page-index">第 {{ page }} / {{ pageCount }} 页</span>
              </div>
              <form v-if="pageCount > 1 && page <= pageCount" class="tax-kb-top-jump" @submit.prevent="submitJump">
                <label>页码 <input v-model.number="jumpPage" aria-label="顶部跳转页码" type="number" inputmode="numeric" min="1" :max="pageCount" step="1" required @focus="selectPageNumber"></label>
                <button type="submit" class="ghost" :disabled="!canJump">跳转</button>
              </form>
              <label class="tax-kb-sort">
                <span>{{ store.searchResult.sort_scope === "page" ? "本页排序" : "排序" }}</span>
                <select aria-label="排序" :value="resolvedSort" :disabled="store.searchLoading" @change="changeSort">
                  <option v-for="(label, value) in TAX_KB_SORT_LABELS" :key="value" :value="value">{{ label }}</option>
                </select>
              </label>
            </div>

            <p v-if="totalChange" class="tax-kb-result-note muted" role="status">{{ totalChange }}</p>
            <p v-if="store.searchResult?.notice" class="tax-kb-result-note muted" :class="{ 'overview-notice overview-notice--warn': store.searchResult.mode === 'online_unavailable' }" role="status">
              {{ store.searchResult.notice }}
            </p>

            <div v-if="store.searchLoading" class="tax-kb-loading muted" aria-busy="true">
              {{ effectiveRequestScope === "local" ? "正在检索本地缓存…" : `正在查询官网第 ${page} 页…` }}
            </div>

            <div v-else-if="store.searchError" class="actions">
              <button v-if="submittedTopic && store.searchErrorCode === 'TAX_KB_OFFLINE_UNCACHED'" type="button"
                @click="resetCatalog(); openCatalog()">重新加载目录</button>
              <button v-else-if="!store.searchErrorCode.includes('PII')" type="button" @click="changePage(page)">重试第 {{ page }} 页</button>
              <button v-if="page > 1" type="button" @click="changePage(1)">回到第一页</button>
              <button type="button" class="ghost" @click="resetFilters">清空检索条件</button>
            </div>
            <div v-else-if="store.searchResult?.mode === 'online_query_required'" class="empty-state">
              <b>{{ queryText.trim() ? "点击「检索」后才会联网查询输入的内容" : "输入关键词或选择常用词，查询官方公开资料" }}</b>
            </div>
            <div v-else-if="store.searchResult?.mode === 'online_unavailable'" class="empty-state">
              <div class="actions">
                <button type="button" @click="changePage(page)">重试第 {{ page }} 页</button>
                <button v-if="page > 1" type="button" @click="changePage(1)">回到第一页</button>
                <button type="button" class="ghost" @click="setSearchScope('local')">查看本地缓存</button>
              </div>
            </div>
            <div v-else-if="page > pageCount" class="empty-state">
              <b>结果数量已变化，第 {{ page }} 页已不存在</b>
              <button type="button" @click="changePage(1)">回到第一页</button>
            </div>
            <div v-else-if="!store.searchResult?.items.length && store.searchResult?.official_total" class="empty-state">
              <b>本页暂无可阅读的条目</b>
              <a class="tax-cal-card__ext" :href="officialSection.url" target="_blank" rel="noopener noreferrer">{{ officialSection.label }}官网 ↗</a>
            </div>
            <div v-else-if="!store.searchResult?.items?.length" class="empty-state">
              <b>{{ localSearch ? "当前栏目没有匹配的本地文档" : "当前来源未返回匹配的文档" }}</b>
              <span v-if="localSearch">可在综合检索中查看所有来源的缓存，或联网查找并打开原文。</span>
              <span v-else>试试缩短关键词、切换栏目，或到官网核对。</span>
              <button v-if="authorityTab !== ''" type="button" @click="selectTab('')">综合检索</button>
            </div>

            <ul v-else ref="docList" class="tax-kb-doc-list">
              <li v-for="item in store.searchResult.items" :key="item.doc_id" class="tax-kb-doc-card">
                <div class="tax-kb-doc-card__main">
                  <div class="tax-kb-doc-card__tags">
                    <span class="tag" :class="item.authority_level === 'A_STATUTE' ? 'pill-ok' : ''">
                      {{ taxKbAuthorityLabel(item.authority_level, item.raw_url) }}
                    </span>
                    <span v-if="taxKbSourceLabel(item.source_id, item.raw_url)" class="tag">
                      {{ taxKbSourceLabel(item.source_id, item.raw_url) }}
                    </span>
                    <span
                      v-if="item.effective_status && !isTaxForm(item.raw_url)"
                      class="tag"
                      :class="item.effective_status === 'VALID' ? 'pill-ok' : item.effective_status === 'INVALID' ? 'pill-danger' : 'pill-warn'"
                    >{{ item.validity_label || EFFECTIVE_LABELS[item.effective_status] || item.effective_status }}</span>
                    <span class="tag" :class="item.cached ? 'pill-ok' : ''">{{ item.cached ? "本机已存" : "在线待读" }}</span>
                    <span v-if="item.pinned" class="tag pill-ok">已钉选常驻</span>
                  </div>
                  <button
                    type="button"
                    class="tax-kb-doc-card__title"
                    :data-doc-id="item.doc_id"
                    @click="openPolicyDoc(item.doc_id)"
                  >{{ item.title }}</button>
                  <p class="muted tax-kb-doc-card__meta">
                    <template v-if="item.issuer?.endsWith('/ 统一税费知识库')">
                      <span v-if="item.doc_no">{{ item.doc_no }} · </span>
                      <span>来源站点 · {{ item.issuer.split(' / ')[0] }}</span>
                    </template>
                    <template v-else>
                      <span>{{ [item.doc_no, item.issuer, documentRegion(item)].filter(Boolean).join(' · ') }}</span>
                    </template>
                    <span class="tax-kb-doc-card__dates-inline">
                      <template v-if="!item.publish_date && !item.effective_from"> · 发布和生效日期均未载明</template>
                      <template v-else>
                        <span> · {{ item.raw_url?.includes('/znhdzsknsrd/') && item.publish_date ? '发文' : '发布' }} <time v-if="item.publish_date" :datetime="item.publish_date">{{ item.publish_date }}</time><template v-else>日期未载明</template></span>
                        <span> · 生效 <time v-if="item.effective_from" :datetime="item.effective_from">{{ item.effective_from }}</time><template v-else>日期未载明</template></span>
                      </template>
                    </span>
                  </p>
                  <div v-if="item.tax_tags?.length" class="tax-kb-doc-card__tax-tags">
                    <span v-for="tag in item.tax_tags" :key="tag" class="tag">{{ tag }}</span>
                  </div>
                </div>
                <div class="actions">
                  <button type="button" class="primary" @click="openPolicyDoc(item.doc_id)">阅读原文</button>
                  <a
                    v-if="sanitizeHttpsUrl(item.official_url)"
                    class="tax-cal-card__ext"
                    :href="sanitizeHttpsUrl(item.official_url)"
                    target="_blank"
                    rel="noopener noreferrer"
                  >查看官网 ↗</a>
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

            <nav v-if="pageCount > 1 && page <= pageCount" class="tax-kb-pager" aria-label="检索结果翻页">
              <button type="button" :disabled="page <= 1" @click="changePage(page - 1)">上一页</button>
              <span class="tax-kb-page-index">第 {{ page }} / {{ pageCount }} 页</span>
              <button type="button" :disabled="page >= pageCount" @click="changePage(page + 1)">下一页</button>
              <form v-if="pageCount > 2" @submit.prevent="submitJump">
                <label>跳至 <input v-model.number="jumpPage" aria-label="跳转页码" type="number" inputmode="numeric" min="1" :max="pageCount" step="1" required @focus="selectPageNumber"> 页</label>
                <button type="submit" class="ghost" :disabled="!canJump">跳转</button>
              </form>
            </nav>
          </div>
        </template>
      </template>

      <template v-else>
        <a class="tax-cal-card__ext" href="https://fgk.chinatax.gov.cn/" target="_blank" rel="noopener noreferrer">总局政策法规库官网 ↗</a>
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
            <b>当前本机缓存中暂无匹配候选</b>
            <span>请确认已在公司档案设置纳税人身份、地区码、会计准则或行业，或在全部知识库标签下浏览/导入政策文档。</span>
          </div>
          <ul v-else class="tax-kb-doc-list">
            <li v-for="item in store.companyMatches.items" :key="item.doc_id" class="tax-kb-doc-card">
              <div class="tax-kb-doc-card__main">
                <div class="tax-kb-doc-card__tags">
                  <span class="tag pill-ok">{{ taxKbAuthorityLabel(item.authority_level, item.raw_url) }}</span>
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
                <a
                  v-if="sanitizeHttpsUrl(item.official_url)"
                  class="tax-cal-card__ext"
                  :href="sanitizeHttpsUrl(item.official_url)"
                  target="_blank"
                  rel="noopener noreferrer"
                >查看官网 ↗</a>
              </div>
            </li>
          </ul>
        </template>
      </template>
    </template>

    <WsModal v-if="quickEditorOpen" title="管理常用词" subtitle="仅保存在当前浏览器，点击常用词才会检索。" @close="quickEditorOpen = false">
      <form class="tax-kb-quick-editor" @submit.prevent="addQuickQuery">
        <label class="field">
          <span>新常用词</span>
          <input ref="quickInput" v-model="quickDraft" :maxlength="MAX_QUICK_QUERY_LENGTH" placeholder="例如：研发费用加计扣除"
            autocomplete="off" @input="quickError = ''">
        </label>
        <button type="submit" class="primary" :disabled="!quickDraft.trim()">添加</button>
      </form>
      <p v-if="quickError" class="banner banner--error" role="alert">{{ quickError }}</p>
      <p class="muted">请只添加公开政策关键词，勿填写公司名、税号或业务数据。</p>
      <div v-if="store.customQueries.length" class="tax-kb-quick-bar">
        <span class="muted">自定义 {{ store.customQueries.length }} / {{ MAX_QUICK_QUERIES }}</span>
        <button v-for="term in store.customQueries" :key="term" type="button" class="tax-kb-quick-chip"
          :aria-label="`移除常用词 ${term}`" @click="removeQuickQuery(term)">{{ term }} ×</button>
      </div>
    </WsModal>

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
