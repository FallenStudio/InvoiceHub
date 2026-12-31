<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { ApiError, request } from "../api/client";
import type {
  DocumentBatchSelectionItem,
  DocumentBatchSelectionPayload,
  DocumentDirValidationPayload,
  DocumentExportResult,
  DocumentExportStatusPayload,
  DocumentIndexStatus,
  DocumentInvoiceChoice,
  DocumentPreviewPayload,
  DocumentsStatePayload,
  PreferencesPayload,
} from "../api/types";
import { errorText } from "../format";
import { useCompaniesStore } from "../stores/companies";
import { useModulesStore } from "../stores/modules";
import { toast } from "../toast";
import WsModal from "./WsModal.vue";

const props = defineProps<{ active: boolean; companyId: string; dirKey: string; targetId: string }>();
const companies = useCompaniesStore();
const verified = ref(false);
const bound = computed(() => {
  const current = companies.selected;
  return props.active && !!props.targetId && !!props.dirKey && current?.id === props.companyId
    && current.monitored && current.monitored_subdir_key === props.dirKey
    && companies.list?.monitored_company_id === current.id && companies.list.target_id === props.targetId;
});
const ready = computed(() => bound.value && verified.value && payload.value?.target_id === props.targetId);
const emit = defineEmits<{ stateChanged: [] }>();
const modules = useModulesStore();

interface BatchRow extends DocumentBatchSelectionItem {
  selected: boolean;
  result?: "working" | "exported" | "skipped" | "failed" | "unknown";
  resultText?: string;
}

const activeTab = ref<"inbound" | "outbound">("inbound");
const payload = ref<DocumentsStatePayload | null>(null);
const banner = ref<{ tone: "ok" | "note" | "error"; text: string } | null>(null);
const existingStrategy = ref<"prompt" | "copy" | "open">("prompt");

const allInvoicesRequested = ref(false);
const listPages = reactive({ inbound: 1, outbound: 1 });
const searchQuery = reactive({ inbound: "", outbound: "" });
const selectedNumber = reactive({ inbound: "", outbound: "" });

const inboundDefaults = reactive<Record<string, string>>({ 采购员: "", 负责人: "", 仓管员: "", 制表人: "" });
const outboundDefaults = reactive<Record<string, string>>({
  收货单位: "",
  地址: "",
  电话: "",
  联系人: "",
  编辑人: "",
  收货人: "",
  项目负责人: "",
});
const defaultsLoaded = reactive({ inbound: false, outbound: false });

const inboundPreview = ref<DocumentPreviewPayload | null>(null);
const outboundPreview = ref<DocumentPreviewPayload | null>(null);
const lastExport = reactive({ inbound: "", outbound: "" });
const exportResultText = reactive({ inbound: "", outbound: "" });
const exporting = reactive({ inbound: false, outbound: false });
const savingDefaults = reactive({ inbound: false, outbound: false });
const openingDoc = reactive({ inbound: false, outbound: false });

const outboundDirInput = ref("");
const pendingOutboundDir = ref("");
const pendingOutboundValidation = ref<DocumentDirValidationPayload | null>(null);
const outboundDirBusy = ref<"" | "pick" | "save" | "remove">("");

const batchOpen = ref(false);
const batchHandoff = ref<Record<string, unknown> | null>(null);
const batchItems = ref<BatchRow[]>([]);
const batchExistingMode = ref<"skip_existing" | "copy_existing">("skip_existing");
const batchLoading = ref(false);
const batchRunning = ref(false);
const batchStopRequested = ref(false);
const batchInvalid = ref(false);
const batchProgress = ref("正在核对勾选发票…");

const existingDialog = ref<{ kind: "inbound" | "outbound"; status: DocumentExportStatusPayload } | null>(null);

let loadGeneration = 0;
let loadController: AbortController | null = null;
let indexTimer: ReturnType<typeof setTimeout> | undefined;
let validateTimer: ReturnType<typeof setTimeout> | undefined;
const previewRequest = { inbound: 0, outbound: 0 };

const indexInfo = computed<DocumentIndexStatus>(() => payload.value?.index ?? {});
const indexBusy = computed(() => Boolean(indexInfo.value.running || indexInfo.value.state === "running"));
const indexStatusText = computed(() => {
  const idx = indexInfo.value;
  if (indexBusy.value) {
    const labels: Record<string, string> = {
      starting: "正在启动加载",
      inbound: "正在读取入库明细",
      discovering: "正在统计出库文件",
      extracting: "正在加载出库发票",
    };
    return `${labels[idx.phase || ""] || "正在加载"} · ${idx.processed || 0} / ${idx.total || 0} · 缓存复用 ${idx.reused || 0}`;
  }
  const finished: Record<string, string> = {
    ready: `加载完成 · ${idx.total || 0} 个文件 · 失败 ${idx.errors || 0}`,
    cancelled: "已停止加载，进度已保留",
    interrupted: "加载已中断，进度已保留",
    failed: "加载失败，可继续重试",
  };
  return finished[idx.state || ""] || "";
});

function optionLabel(item: DocumentInvoiceChoice): string {
  return item.label || [item.invoice_number, item.invoice_date, item.seller].filter(Boolean).join(" · ") || item.invoice_number;
}

function choiceItems(kind: "inbound" | "outbound"): DocumentInvoiceChoice[] {
  const loaded = kind === "inbound" ? (payload.value?.inbound_invoices ?? []) : (payload.value?.outbound_invoices ?? []);
  if (loaded.length || kind !== "inbound" || !batchItems.value.length) return loaded;
  return batchItems.value
    .filter((item) => item && item.invoice_number)
    .map((item) => ({
      invoice_number: item.invoice_number,
      seller: item.seller || "",
      blocked: !item.ready,
      label: [item.invoice_number, item.seller].filter(Boolean).join(" · "),
    }));
}

function pagedChoices(kind: "inbound" | "outbound") {
  const all = choiceItems(kind);
  const query = searchQuery[kind].trim().toLocaleLowerCase();
  const matches = all.filter((item) => !query || [item.invoice_number, item.seller].some((v) => String(v || "").toLocaleLowerCase().includes(query)));
  const pages = Math.max(1, Math.ceil(matches.length / 100));
  const current = Math.min(listPages[kind], pages);
  const slice = matches.slice((current - 1) * 100, current * 100);
  const activeNumber = selectedNumber[kind];
  const selected = all.find((item) => item.invoice_number === activeNumber);
  if (selected && !slice.some((item) => item.invoice_number === selected.invoice_number)) {
    slice.unshift(selected);
  }
  return { items: slice, page: current, pages, total: matches.length };
}

const inboundChoices = computed(() => pagedChoices("inbound"));
const outboundChoices = computed(() => pagedChoices("outbound"));

const recentOutboundDirs = computed(() => {
  const current = payload.value?.outbound_invoice_dir || "";
  return (payload.value?.recent_outbound_invoice_dirs || []).filter((item) => item && item !== current);
});

const outboundValidationText = computed(() => {
  const validation = pendingOutboundDir.value
    ? pendingOutboundValidation.value
    : payload.value?.outbound_dir_validation;
  return validation?.summary || (pendingOutboundDir.value ? "待保存目录正在校验…" : "尚未保存开具发票目录。");
});

const availableBatchRows = computed(() =>
  batchItems.value.filter((item) => item.ready && !["exported", "skipped", "unknown"].includes(item.result || "")),
);
const batchLocked = computed(() => batchLoading.value || batchRunning.value || batchInvalid.value || exporting.inbound);
const allBatchSelected = computed(
  () => availableBatchRows.value.length > 0 && availableBatchRows.value.every((item) => item.selected),
);
const someBatchSelected = computed(
  () => availableBatchRows.value.some((item) => item.selected) && !allBatchSelected.value,
);

function padRows(preview: DocumentPreviewPayload) {
  const rows = [...preview.rows];
  while (rows.length < preview.layout.minimum_rows) rows.push({});
  return rows;
}

function colWidthPct(preview: DocumentPreviewPayload, idx: number): string {
  const widths = preview.layout.column_widths;
  const total = widths.reduce((sum, w) => sum + w, 0) || 1;
  return `${((widths[idx] ?? 1) / total) * 100}%`;
}

function isBatchHandoffActive(): boolean {
  const cue = modules.inbound;
  return !!cue && bound.value && cue.companyId === props.companyId && cue.targetId === props.targetId
    && cue.generation === companies.contextGeneration;
}

async function loadPreferences(): Promise<void> {
  try {
    const resp = await request<PreferencesPayload>("/api/v1/preferences");
    const prefs = resp.preferences ?? (resp as unknown as { document_export_existing_strategy?: string });
    const strategy = String(prefs.document_export_existing_strategy || "prompt");
    existingStrategy.value = strategy === "copy" || strategy === "open" ? strategy : "prompt";
  } catch {
    existingStrategy.value = "prompt";
  }
}

function clearIndexTimer(): void {
  if (indexTimer) {
    clearTimeout(indexTimer);
    indexTimer = undefined;
  }
}

function scheduleIndexPoll(): void {
  clearIndexTimer();
  if (!props.active || !indexBusy.value) return;
  indexTimer = setTimeout(() => {
    void pollIndex();
  }, 700);
}

async function pollIndex(): Promise<void> {
  const generation = loadGeneration;
  try {
    const resp = await request<{ ok: boolean; index: DocumentIndexStatus }>("/api/v1/documents/index", {
      signal: loadController?.signal,
    });
    if (generation !== loadGeneration) return;
    if (payload.value) payload.value = { ...payload.value, index: resp.index };
    if (resp.index.state === "ready" || resp.index.revision !== payload.value?.index?.revision) {
      await loadState("index.progress");
    } else {
      scheduleIndexPoll();
    }
  } catch (cause) {
    if ((cause as Error)?.name !== "AbortError" && generation === loadGeneration) {
      banner.value = { tone: "error", text: `读取加载进度失败：${errorText(cause)}` };
      if (props.active) {
        indexTimer = setTimeout(() => {
          void pollIndex();
        }, 1500);
      }
    }
  }
}

async function stopIndex(): Promise<void> {
  const jobId = payload.value?.index?.job_id || "";
  loadGeneration += 1;
  loadController?.abort();
  clearIndexTimer();
  try {
    const resp = await request<{ ok: boolean; message?: string; index: DocumentIndexStatus }>("/api/v1/documents/index/cancel", {
      method: "POST",
      body: { job_id: jobId },
    });
    if (!resp.ok) throw new Error(resp.message || "停止失败");
    if (payload.value) payload.value = { ...payload.value, index: resp.index };
  } catch (cause) {
    banner.value = { tone: "error", text: `停止加载失败：${errorText(cause)}` };
  }
}

function syncOutboundDraft(validation?: DocumentDirValidationPayload | null): void {
  const current = payload.value?.outbound_invoice_dir || "";
  const value = outboundDirInput.value.trim();
  const nextPending = value && value !== current ? value : "";
  if (nextPending !== pendingOutboundDir.value) {
    pendingOutboundValidation.value = validation ?? null;
  } else if (validation !== undefined) {
    pendingOutboundValidation.value = validation;
  }
  pendingOutboundDir.value = nextPending;
  if (!pendingOutboundDir.value) pendingOutboundValidation.value = null;
}

function applyState(next: DocumentsStatePayload): void {
  if (!bound.value || next.target_id !== props.targetId) {
    verified.value = false;
    batchStopRequested.value = batchInvalid.value = true;
    throw new Error("监控目录已变化，请刷新公司清单并重新核对。");
  }
  verified.value = true;
  const finished = payload.value?.index?.state !== "ready" && next.index?.state === "ready";
  const targetChanged = Boolean(payload.value && payload.value.target_id !== next.target_id);
  if (payload.value && (targetChanged || payload.value.outbound_invoice_dir !== next.outbound_invoice_dir)) {
    previewRequest.outbound += 1;
    outboundPreview.value = null;
    lastExport.outbound = "";
    selectedNumber.outbound = "";
  }
  if (targetChanged) {
    selectedNumber.inbound = "";
    batchStopRequested.value = true;
    batchInvalid.value = true;
    previewRequest.inbound += 1;
    inboundPreview.value = null;
    lastExport.inbound = "";
    if (batchHandoff.value) batchProgress.value = "发票目录已切换，请返回首页重新勾选。";
  }
  payload.value = next;
  if (!outboundDirInput.value || !pendingOutboundDir.value) {
    outboundDirInput.value = next.outbound_invoice_dir || "";
  }
  if (!defaultsLoaded.inbound && next.defaults?.inbound) {
    Object.assign(inboundDefaults, next.defaults.inbound);
    defaultsLoaded.inbound = true;
  }
  if (!defaultsLoaded.outbound && next.defaults?.outbound) {
    Object.assign(outboundDefaults, next.defaults.outbound);
    defaultsLoaded.outbound = true;
  }
  syncOutboundDraft();
  scheduleIndexPoll();
  if (finished && selectedNumber.outbound && outboundPreview.value?.provisional) {
    void loadPreview("outbound");
  }
}

async function loadState(reason = "manual"): Promise<void> {
  if (!bound.value) return;
  if (reason === "resume" || reason === "outbound.tab") allInvoicesRequested.value = true;
  const generation = ++loadGeneration;
  loadController?.abort();
  loadController = new AbortController();
  try {
    const selectionOnly = !allInvoicesRequested.value && isBatchHandoffActive() && activeTab.value !== "outbound";
    const next = reason === "resume"
      ? await request<DocumentsStatePayload>("/api/v1/documents/index/resume", {
          method: "POST",
          body: {},
          signal: loadController.signal,
        })
      : await request<DocumentsStatePayload>(
          `/api/v1/documents/state?selection_only=${selectionOnly}&revalidate=${reason !== "index.progress"}`,
          { signal: loadController.signal },
        );
    if (generation !== loadGeneration) return;
    applyState(next);
    if (isBatchHandoffActive()) void receiveBatchSelection();
    if (reason !== "eventsource.open") banner.value = null;
  } catch (cause) {
    if ((cause as Error)?.name === "AbortError" || generation !== loadGeneration) return;
    verified.value = false;
    banner.value = { tone: "error", text: `读取单据状态失败：${errorText(cause)}` };
  }
}

async function receiveBatchSelection(): Promise<void> {
  if (!ready.value || !isBatchHandoffActive()) return;
  // Claim before the first await so polling and reactivation cannot replay this selection.
  modules.inbound = null;
  if (batchRunning.value || batchLoading.value) {
    banner.value = { tone: "error", text: "上一批仍在处理，请完成后重新勾选。" };
    return;
  }
  activeTab.value = "inbound";
  batchItems.value = [];
  batchHandoff.value = null;
  batchOpen.value = true;
  batchInvalid.value = false;
  batchStopRequested.value = false;
  try {
    const raw = sessionStorage.getItem("invoicehub.inbound-selection");
    sessionStorage.removeItem("invoicehub.inbound-selection");
    const handoff = JSON.parse(raw || "null") as Record<string, unknown> | null;
    if (
      !handoff ||
      handoff.version !== 1 || handoff.target_id !== props.targetId ||
      !Array.isArray(handoff.items) ||
      typeof handoff.created_at !== "number" ||
      !Number.isFinite(handoff.created_at) ||
      Date.now() - handoff.created_at > 30 * 60 * 1000 ||
      handoff.created_at > Date.now()
    ) {
      throw new Error("勾选已过期，请返回首页重新勾选。");
    }
    batchHandoff.value = handoff;
    await checkBatchSelection();
  } catch (cause) {
    batchItems.value = [];
    batchProgress.value = errorText(cause) || "勾选已过期，请返回首页重新勾选。";
  }
}

async function checkBatchSelection(): Promise<void> {
  if (!batchHandoff.value || batchLoading.value || batchRunning.value || batchInvalid.value) return;
  batchLoading.value = true;
  batchProgress.value = "正在核对勾选发票…";
  try {
    const resp = await request<DocumentBatchSelectionPayload>("/api/v1/documents/inbound/selection", {
      method: "POST",
      body: batchHandoff.value,
    });
    if (batchInvalid.value) return;
    const previous = new Map(batchItems.value.map((item) => [item.invoice_number, item]));
    batchItems.value = resp.items.map((item) => {
      const old = previous.get(item.invoice_number);
      const retained = Boolean(old && ["exported", "skipped", "unknown"].includes(old.result || ""));
      return {
        ...item,
        selected: item.ready && !retained,
        ...(retained && old ? { result: old.result, resultText: old.resultText } : {}),
      };
    });
    const blocked = batchItems.value.filter((item) => !item.ready).length;
    batchProgress.value = `${resp.record_count} 条勾选记录，共 ${resp.invoice_count} 张发票${blocked ? `，${blocked} 张待处理` : ""}。`;
  } catch (cause) {
    batchItems.value = batchItems.value.map((item) => ({ ...item, ready: false }));
    batchProgress.value = `核对失败：${errorText(cause)}`;
  } finally {
    batchLoading.value = false;
  }
}

async function exportBatchInbound(): Promise<void> {
  if (batchRunning.value || batchLoading.value || batchInvalid.value || exporting.inbound) return;
  const queue = batchItems.value.filter(
    (item) => item.selected && item.ready && !["exported", "skipped", "unknown"].includes(item.result || ""),
  );
  if (!queue.length) return;
  const defaults = { ...inboundDefaults };
  const mode = batchExistingMode.value;
  batchRunning.value = true;
  batchStopRequested.value = false;
  let completed = 0;
  try {
    for (const item of queue) {
      if (!ready.value || batchStopRequested.value) break;
      item.result = "working";
      item.resultText = "正在导出";
      batchProgress.value = `正在导出 ${completed + 1} / ${queue.length}：${item.invoice_number}`;
      try {
        const res = await request<DocumentExportResult>("/api/v1/documents/inbound/export", {
          method: "POST",
          body: { invoice_number: item.invoice_number, defaults, mode, selection: item.selection },
        });
        item.result = res.skipped ? "skipped" : res.exported ? "exported" : "failed";
        item.resultText = res.skipped
          ? "已跳过已有文件"
          : res.exported
            ? res.copy
              ? "已导出副本"
              : "已导出"
            : res.message || "导出失败";
        if (res.exported || res.skipped) item.selected = false;
      } catch (cause) {
        const status = cause instanceof ApiError ? cause.status : 0;
        item.result = status > 0 && status < 500 ? "failed" : "unknown";
        item.resultText = item.result === "unknown" ? "结果未确认，请核对入库单文件夹" : errorText(cause);
        if (item.result === "unknown" || status === 409) batchStopRequested.value = true;
      }
      completed += 1;
    }
  } finally {
    batchRunning.value = false;
    const exported = queue.filter((item) => item.result === "exported").length;
    const skipped = queue.filter((item) => item.result === "skipped").length;
    const failed = queue.filter((item) => item.result === "failed" || item.result === "unknown").length;
    batchProgress.value = `${batchInvalid.value ? "目录已切换。" : ""}已导出 ${exported} 张，跳过 ${skipped} 张，待处理 ${failed} 张，未执行 ${queue.length - completed} 张。`;
    if (inboundPreview.value) await refreshExportStatus("inbound");
    emit("stateChanged");
  }
}

function toggleSelectAllBatch(checked: boolean): void {
  for (const item of batchItems.value) {
    if (item.ready && !["exported", "skipped", "unknown"].includes(item.result || "")) {
      item.selected = checked;
    }
  }
}

async function previewBatchRow(item: BatchRow): Promise<void> {
  if (!item.invoice_number) return;
  if (activeTab.value !== "inbound") switchTab("inbound");
  searchQuery.inbound = item.invoice_number;
  listPages.inbound = 1;
  selectedNumber.inbound = item.invoice_number;
  await loadPreview("inbound");
}

async function refreshExportStatus(kind: "inbound" | "outbound"): Promise<DocumentExportStatusPayload | null> {
  if (!ready.value) return null;
  const num = selectedNumber[kind];
  const reqId = previewRequest[kind];
  if (!num) {
    lastExport[kind] = "";
    return null;
  }
  try {
    const status = await request<DocumentExportStatusPayload>(`/api/v1/documents/${kind}/export-status`, {
      method: "POST",
      body: { invoice_number: num },
    });
    if (num !== selectedNumber[kind] || reqId !== previewRequest[kind]) return null;
    lastExport[kind] = status.exists ? status.path || "" : "";
    return status;
  } catch {
    lastExport[kind] = "";
    return null;
  }
}

async function loadPreview(kind: "inbound" | "outbound"): Promise<void> {
  if (!ready.value) return;
  const num = selectedNumber[kind];
  const reqId = ++previewRequest[kind];
  lastExport[kind] = "";
  exportResultText[kind] = "";
  if (kind === "inbound") inboundPreview.value = null;
  else outboundPreview.value = null;
  if (!num) return;
  try {
    const data = await request<DocumentPreviewPayload>(
      `/api/v1/documents/${kind}/preview?invoice_number=${encodeURIComponent(num)}`,
    );
    if (reqId !== previewRequest[kind] || num !== selectedNumber[kind]) return;
    if (kind === "inbound") {
      inboundPreview.value = data;
    } else {
      outboundPreview.value = data;
      if (data.provisional) {
        banner.value = { tone: "note", text: "临时预览：出库目录仍在核对，完成后可导出。" };
      }
    }
    await refreshExportStatus(kind);
  } catch (cause) {
    if (reqId === previewRequest[kind]) {
      banner.value = { tone: "error", text: `生成预览失败：${errorText(cause)}` };
    }
  }
}

async function saveDefaults(kind: "inbound" | "outbound"): Promise<void> {
  savingDefaults[kind] = true;
  try {
    const res = await request<{ ok?: boolean; defaults?: DocumentsStatePayload["defaults"] }>("/api/v1/documents/defaults", {
      method: "PUT",
      body: { inbound: { ...inboundDefaults }, outbound: { ...outboundDefaults } },
    });
    if (res.defaults?.inbound) Object.assign(inboundDefaults, res.defaults.inbound);
    if (res.defaults?.outbound) Object.assign(outboundDefaults, res.defaults.outbound);
    banner.value = { tone: "ok", text: "默认信息已保存。" };
    toast("默认信息已保存");
  } catch (cause) {
    banner.value = { tone: "error", text: `保存默认信息失败：${errorText(cause)}` };
  } finally {
    savingDefaults[kind] = false;
  }
}

async function openDocument(kind: "inbound" | "outbound", locationOnly = false): Promise<void> {
  if (!ready.value) return;
  const num = selectedNumber[kind];
  if (!num || openingDoc[kind]) return;
  openingDoc[kind] = true;
  const action = locationOnly ? "open-location" : "open";
  try {
    const res = await request<DocumentExportResult>(`/api/v1/documents/${kind}/${action}`, {
      method: "POST",
      body: { invoice_number: num },
    });
    const text = res.ok
      ? locationOnly
        ? `已请求打开文件所在位置：${res.folder_path || res.path || ""}`
        : `已请求打开：${res.path || ""}`
      : res.message || (locationOnly ? "无法打开文件所在位置" : "单据尚未导出");
    banner.value = { tone: res.ok ? "ok" : res.occupied ? "note" : "error", text };
    if (res.path) lastExport[kind] = res.path;
  } catch (cause) {
    banner.value = { tone: "error", text: `打开失败：${errorText(cause)}` };
  } finally {
    openingDoc[kind] = false;
  }
}

async function performExport(kind: "inbound" | "outbound", mode = ""): Promise<void> {
  if (!ready.value) return;
  const num = selectedNumber[kind];
  if (!num) return;
  exporting[kind] = true;
  try {
    const defaults = kind === "inbound" ? { ...inboundDefaults } : { ...outboundDefaults };
    const res = await request<DocumentExportResult>(`/api/v1/documents/${kind}/export`, {
      method: "POST",
      body: { invoice_number: num, defaults, ...(mode ? { mode } : {}) },
    });
    if (res.ok === false) {
      banner.value = { tone: res.occupied ? "note" : "error", text: res.message || "导出失败。" };
      return;
    }
    lastExport[kind] = res.path || "";
    exportResultText[kind] = `已导出：${res.path || ""}`;
    const label = kind === "inbound" ? "入库单" : "出库单";
    banner.value = { tone: "ok", text: `${label}已导出${res.copy ? "副本" : ""}。` };
    toast(`${label}已导出${res.copy ? "副本" : ""}`);
    emit("stateChanged");
  } catch (cause) {
    banner.value = { tone: "error", text: `导出失败：${errorText(cause)}` };
  } finally {
    exporting[kind] = false;
  }
}

async function exportDocument(kind: "inbound" | "outbound"): Promise<void> {
  if (exporting[kind] || (kind === "inbound" && batchRunning.value)) return;
  if (!ready.value) return;
  const num = selectedNumber[kind];
  if (!num) return;
  exporting[kind] = true;
  let status: DocumentExportStatusPayload | null = null;
  try {
    status = await request<DocumentExportStatusPayload>(`/api/v1/documents/${kind}/export-status`, {
      method: "POST",
      body: { invoice_number: num },
    });
  } catch (cause) {
    exporting[kind] = false;
    banner.value = { tone: "error", text: `检查已导出文件失败：${errorText(cause)}` };
    return;
  }
  exporting[kind] = false;
  if (!ready.value) return;
  if (status.exists) {
    lastExport[kind] = status.path || "";
    if (status.occupied) {
      banner.value = { tone: "note", text: `文件被占用，请关闭后再操作：${status.path || ""}` };
      return;
    }
    if (existingStrategy.value === "open") {
      await openDocument(kind);
      return;
    }
    if (existingStrategy.value === "copy") {
      await performExport(kind, "copy");
      return;
    }
    existingDialog.value = { kind, status };
    return;
  }
  await performExport(kind);
}

async function resolveExistingDialog(action: "copy" | "open" | "cancel"): Promise<void> {
  const current = existingDialog.value;
  existingDialog.value = null;
  if (!current) return;
  if (action === "open") {
    await openDocument(current.kind);
  } else if (action === "copy") {
    await performExport(current.kind, "copy");
  } else {
    banner.value = { tone: "note", text: "已取消导出。" };
  }
}

function validateOutboundDirSoon(target: string): void {
  if (validateTimer) clearTimeout(validateTimer);
  if (!target) return;
  validateTimer = setTimeout(async () => {
    try {
      const result = await request<DocumentDirValidationPayload>("/api/v1/documents/validate-outbound-dir", {
        method: "POST",
        body: { outbound_invoice_dir: target },
      });
      if (pendingOutboundDir.value === target) pendingOutboundValidation.value = result;
    } catch (cause) {
      if (pendingOutboundDir.value === target) {
        pendingOutboundValidation.value = { summary: `待保存目录校验失败：${errorText(cause)}` };
      }
    }
  }, 250);
}

function onOutboundDirInput(): void {
  syncOutboundDraft();
  validateOutboundDirSoon(pendingOutboundDir.value);
}

async function pickOutboundDir(): Promise<void> {
  if (outboundDirBusy.value) return;
  outboundDirBusy.value = "pick";
  try {
    const mac = (window as unknown as { invoiceHubMac?: { pickOutboundDir?: () => Promise<{ selected?: boolean; outbound_invoice_dir?: string; validation?: DocumentDirValidationPayload }> } }).invoiceHubMac;
    const res = mac && typeof mac.pickOutboundDir === "function"
      ? await mac.pickOutboundDir()
      : await request<{ selected?: boolean; outbound_invoice_dir?: string; validation?: DocumentDirValidationPayload }>(
          "/api/v1/documents/pick-outbound-dir",
          { method: "POST", body: {} },
        );
    if (res.selected && res.outbound_invoice_dir) {
      outboundDirInput.value = res.outbound_invoice_dir;
      syncOutboundDraft(res.validation ?? null);
    }
  } catch (cause) {
    banner.value = { tone: "error", text: `选择目录失败：${errorText(cause)}` };
  } finally {
    outboundDirBusy.value = "";
  }
}

async function saveOutboundDir(): Promise<void> {
  const dir = outboundDirInput.value.trim();
  if (!dir) {
    banner.value = { tone: "note", text: "请先选择或输入开具发票目录。" };
    return;
  }
  outboundDirBusy.value = "save";
  loadGeneration += 1;
  loadController?.abort();
  clearIndexTimer();
  try {
    const next = await request<DocumentsStatePayload>("/api/v1/documents/outbound-dir", {
      method: "PUT",
      body: { outbound_invoice_dir: dir },
    });
    if (next.ok === false) {
      banner.value = { tone: "error", text: next.message || "保存目录失败。" };
    } else {
      pendingOutboundDir.value = "";
      pendingOutboundValidation.value = null;
      outboundPreview.value = null;
      lastExport.outbound = "";
      applyState(next);
      banner.value = { tone: "ok", text: "开具发票目录已保存。" };
      toast("开具发票目录已保存");
    }
  } catch (cause) {
    banner.value = { tone: "error", text: `保存目录失败：${errorText(cause)}` };
  } finally {
    outboundDirBusy.value = "";
  }
}

async function removeRecentOutboundDir(dir: string): Promise<void> {
  if (outboundDirBusy.value) return;
  outboundDirBusy.value = "remove";
  try {
    const next = await request<DocumentsStatePayload>("/api/v1/documents/recent-outbound-dirs/remove", {
      method: "POST",
      body: { outbound_invoice_dir: dir },
    });
    applyState(next);
  } catch (cause) {
    banner.value = { tone: "error", text: `删除目录记录失败：${errorText(cause)}` };
  } finally {
    outboundDirBusy.value = "";
  }
}

function selectRecentOutboundDir(dir: string): void {
  outboundDirInput.value = dir;
  syncOutboundDraft();
  validateOutboundDirSoon(pendingOutboundDir.value);
}

function switchTab(kind: "inbound" | "outbound"): void {
  activeTab.value = kind;
  if (kind === "outbound" && !(payload.value?.outbound_invoices?.length)) {
    void loadState("outbound.tab");
  }
}

function onInvoicesUpdated(): void {
  if (props.active) void loadState("invoice.changed");
}

watch(bound, active => {
  verified.value = false;
  existingDialog.value = null;
  if (active) void loadState("activate");
  else {
    ++loadGeneration;
    loadController?.abort();
    batchStopRequested.value = true;
    clearIndexTimer();
  }
}, { flush: "sync" });
watch(() => modules.inbound?.token, token => {
  if (token && isBatchHandoffActive()) void loadState("batch");
});

onMounted(() => {
  void loadPreferences();
  void loadState("initial");
  window.addEventListener("workspace:invoices-updated", onInvoicesUpdated);
});

onBeforeUnmount(() => {
  verified.value = false;
  batchStopRequested.value = true;
  loadGeneration += 1;
  loadController?.abort();
  clearIndexTimer();
  if (validateTimer) clearTimeout(validateTimer);
  window.removeEventListener("workspace:invoices-updated", onInvoicesUpdated);
});
</script>

<template>
  <div class="ws-native-stack" aria-label="单据工作台">
    <div v-if="!ready" role="status">
      <p v-if="banner" class="banner banner--error" role="alert">{{ banner.text }}</p>
      <span v-else>正在核对监控目录…</span>
      <button v-if="banner" @click="companies.load().then(() => loadState())">重新核对</button>
    </div>
    <template v-else>
    <div class="ws-row-actions">
      <div class="tabs" role="tablist" aria-label="单据类型" style="flex:1">
        <button type="button" role="tab" :aria-selected="activeTab === 'inbound'" @click="switchTab('inbound')">入库单</button>
        <button type="button" role="tab" :aria-selected="activeTab === 'outbound'" @click="switchTab('outbound')">出库单</button>
      </div>
      <span class="muted" role="status" aria-live="polite">{{ indexStatusText }}</span>
      <button v-if="indexBusy" type="button" class="ghost" @click="stopIndex">停止加载</button>
      <button type="button" class="ghost" :disabled="indexBusy" @click="loadState('resume')">
        {{ ["cancelled", "interrupted", "failed"].includes(indexInfo.state || "") ? "继续加载" : "刷新列表" }}
      </button>
    </div>

    <p v-if="payload" class="muted">
      {{ payload.selection_only
        ? "当前优先处理首页已勾选的发票；点击刷新列表可加载全部发票"
        : `入库发票 ${payload.inbound_invoices?.length || 0} 张 · 出库发票 ${payload.outbound_invoices?.length || 0} 张` }}
    </p>
    <p v-if="banner" class="banner" :class="`banner--${banner.tone}`" :role="banner.tone === 'error' ? 'alert' : 'status'">
      {{ banner.text }}
    </p>

    <section v-show="activeTab === 'inbound'" class="ws-native-stack" aria-label="入库单视图">
      <section v-if="batchOpen" class="panel" aria-label="批量开具入库单">
        <div class="panel__head">
          <div>
            <h3>批量开具入库单</h3>
            <p class="muted" role="status" aria-live="polite">{{ batchProgress }}</p>
          </div>
          <div class="ws-row-actions">
            <label class="field">
              已有文件
              <select v-model="batchExistingMode" :disabled="batchLocked">
                <option value="skip_existing">跳过</option>
                <option value="copy_existing">导出副本</option>
              </select>
            </label>
            <button
              type="button"
              class="primary"
              :disabled="batchLocked || !availableBatchRows.some((item) => item.selected)"
              :aria-busy="batchRunning"
              @click="exportBatchInbound"
            >{{ batchRunning ? "导出中…" : "批量导出" }}</button>
            <button v-if="batchRunning" type="button" class="ghost" :disabled="batchStopRequested" @click="batchStopRequested = true">停止剩余</button>
            <button type="button" :disabled="batchLocked || !batchHandoff" @click="checkBatchSelection">重新核对</button>
          </div>
        </div>
        <div class="ws-table-scroll">
          <table class="grid">
            <thead>
              <tr>
                <th>
                  <input
                    type="checkbox"
                    aria-label="全选可导出入库单"
                    :disabled="batchLocked || !availableBatchRows.length"
                    :checked="allBatchSelected"
                    :indeterminate="someBatchSelected"
                    @change="toggleSelectAllBatch(($event.target as HTMLInputElement).checked)"
                  >
                </th>
                <th>发票号码</th>
                <th>供应商</th>
                <th class="num">明细行数</th>
                <th class="num">合计金额</th>
                <th>状态</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(item, idx) in batchItems" :key="`${item.invoice_number}-${idx}`">
                <td>
                  <input
                    v-model="item.selected"
                    type="checkbox"
                    :aria-label="`选择入库单 ${item.invoice_number || idx + 1}`"
                    :disabled="batchLocked || !availableBatchRows.includes(item)"
                  >
                </td>
                <td>{{ item.invoice_number || "未识别" }}</td>
                <td>{{ item.seller || "--" }}</td>
                <td class="num">{{ item.row_count || 0 }}</td>
                <td class="num">{{ item.total_with_tax || "--" }}</td>
                <td>
                  <span class="tag" :class="item.result === 'exported' ? 'pill-ok' : !item.ready || item.result === 'failed' || item.result === 'unknown' ? 'pill-warn' : ''">
                    {{ item.resultText || item.message || (item.export_status?.exists ? "已导出" : "待导出") }}
                  </span>
                </td>
                <td>
                  <button
                    type="button"
                    class="ghost"
                    :disabled="!item.ready || batchInvalid || exporting.inbound"
                    @click="previewBatchRow(item)"
                  >预览</button>
                </td>
              </tr>
              <tr v-if="!batchItems.length">
                <td colspan="7" class="muted">暂无批量入库队列项</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <div class="ws-native-grid">
        <article class="panel" aria-label="入库单发票选择">
          <div class="panel__head">
            <div><h3>入库单发票</h3><p class="muted">来自当前发票目录的成本明细。</p></div>
          </div>
          <div class="ws-native-stack">
            <label class="field">
              发票号码
              <select v-model="selectedNumber.inbound" :disabled="exporting.inbound" @change="loadPreview('inbound')">
                <option value="">请选择入库发票</option>
                <option v-for="item in inboundChoices.items" :key="item.invoice_number" :value="item.invoice_number" :disabled="item.blocked">
                  {{ optionLabel(item) }}{{ item.blocked ? " · 明细冲突，待核对" : "" }}
                </option>
              </select>
            </label>
            <label class="field">
              搜索发票
              <input v-model="searchQuery.inbound" type="search" placeholder="发票号码或销售方" @input="listPages.inbound = 1">
            </label>
            <div class="ws-row-actions">
              <button type="button" class="ghost" :disabled="inboundChoices.page <= 1" @click="listPages.inbound -= 1">←</button>
              <span class="muted">第 {{ inboundChoices.page }} / {{ inboundChoices.pages }} 页 · {{ inboundChoices.total }} 张</span>
              <button type="button" class="ghost" :disabled="inboundChoices.page >= inboundChoices.pages" @click="listPages.inbound += 1">→</button>
            </div>
            <p class="muted">
              {{ inboundPreview ? `供应商：${inboundPreview.supplier || "--"} · 合计金额：${inboundPreview.total_with_tax || "0.00"}` : "未选择入库发票" }}
            </p>
          </div>
        </article>

        <article class="panel" aria-label="入库单默认信息">
          <div class="panel__head">
            <div><h3>默认信息</h3><p class="muted">保存后作为入库单默认值复用。</p></div>
          </div>
          <div class="ws-form-grid">
            <label class="field">采购员<input v-model="inboundDefaults['采购员']" type="text" autocomplete="off"></label>
            <label class="field">负责人<input v-model="inboundDefaults['负责人']" type="text" autocomplete="off"></label>
            <label class="field">仓管员<input v-model="inboundDefaults['仓管员']" type="text" autocomplete="off"></label>
            <label class="field">制表人<input v-model="inboundDefaults['制表人']" type="text" autocomplete="off"></label>
          </div>
          <div class="actions" style="margin-top:12px">
            <button type="button" class="ghost" :disabled="savingDefaults.inbound" @click="saveDefaults('inbound')">
              {{ savingDefaults.inbound ? "保存中…" : "保存默认信息" }}
            </button>
            <button
              type="button"
              class="primary"
              :disabled="exporting.inbound || batchRunning || !selectedNumber.inbound || !inboundPreview"
              @click="exportDocument('inbound')"
            >{{ exporting.inbound ? "导出中…" : "导出入库单" }}</button>
            <button type="button" :disabled="!lastExport.inbound || openingDoc.inbound" @click="openDocument('inbound')">打开入库单</button>
            <button type="button" :disabled="!lastExport.inbound || openingDoc.inbound" @click="openDocument('inbound', true)">打开文件所在位置</button>
          </div>
        </article>
      </div>

      <p v-if="exportResultText.inbound" class="banner banner--ok path" role="status">{{ exportResultText.inbound }}</p>

      <section class="panel" aria-label="入库单预览">
        <div class="panel__head">
          <h3>入库单预览</h3>
          <span class="muted">
            {{ inboundPreview ? `${inboundPreview.invoice_number} · ${inboundPreview.invoice_date || "--"} · ${inboundPreview.rows.length} 行明细` : "选择发票后生成预览" }}
          </span>
        </div>
        <div class="ws-doc-preview-scroll">
          <table v-if="inboundPreview" class="document-table document-table--inbound">
            <colgroup>
              <col v-for="(_w, idx) in inboundPreview.layout.column_widths" :key="idx" :style="{ width: colWidthPct(inboundPreview, idx) }">
            </colgroup>
            <tbody>
              <tr class="document-title-row"><th colspan="10">入 库 单</th></tr>
              <tr>
                <td>供应商</td><td colspan="2">{{ inboundPreview.supplier || "" }}</td>
                <td>送货时间</td><td colspan="2">{{ inboundPreview.invoice_date || "" }}</td>
                <td colspan="4">NO：{{ inboundPreview.invoice_number || "" }}</td>
              </tr>
              <tr><th v-for="h in ['编码', '品名', '规格', '单位', '数量', '单价', '金额', '税金', '税率', '备注']" :key="h">{{ h }}</th></tr>
              <tr v-for="(row, rIdx) in padRows(inboundPreview)" :key="rIdx">
                <td></td><td>{{ row.item_name || "" }}</td><td>{{ row.spec || "" }}</td><td>{{ row.unit || "" }}</td>
                <td class="document-number">{{ row.quantity || "" }}</td><td class="document-number">{{ row.unit_price || "" }}</td>
                <td class="document-number">{{ row.amount || "" }}</td><td class="document-number">{{ row.tax_amount || "" }}</td>
                <td>{{ row.tax_rate || "" }}</td><td></td>
              </tr>
              <tr>
                <td>合计（大写）</td><td colspan="4">{{ inboundPreview.total_with_tax_upper || "" }}</td>
                <td>合计（小写）</td><td colspan="4" class="document-total-amount">{{ inboundPreview.total_with_tax || "0.00" }}</td>
              </tr>
              <tr>
                <td>采购员</td><td>{{ inboundDefaults['采购员'] || "" }}</td>
                <td>负责人</td><td colspan="2">{{ inboundDefaults['负责人'] || "" }}</td>
                <td>仓管员</td><td colspan="2">{{ inboundDefaults['仓管员'] || "" }}</td>
                <td>制表人</td><td>{{ inboundDefaults['制表人'] || "" }}</td>
              </tr>
            </tbody>
          </table>
          <table v-else class="document-table"><tbody><tr><td>请选择发票</td></tr></tbody></table>
        </div>
      </section>
    </section>

    <section v-show="activeTab === 'outbound'" class="ws-native-stack" aria-label="出库单视图">
      <section class="panel" aria-label="开具发票目录">
        <div class="panel__head">
          <div><h3>开具发票目录</h3><p class="muted">选择目录后保存，出库单按该目录中的发票生成。</p></div>
        </div>
        <div class="ws-row-actions">
          <input
            v-model="outboundDirInput"
            type="text"
            style="flex:1;min-width:220px"
            autocomplete="off"
            placeholder="选择开具发票所在文件夹"
            aria-label="开具发票文件夹"
            @input="onOutboundDirInput"
          >
          <button type="button" class="ghost" :disabled="Boolean(outboundDirBusy)" @click="pickOutboundDir">
            {{ outboundDirBusy === "pick" ? "选择中…" : "选择文件夹" }}
          </button>
          <button type="button" class="primary" :disabled="Boolean(outboundDirBusy)" @click="saveOutboundDir">
            {{ outboundDirBusy === "save" ? "保存中…" : "保存目录" }}
          </button>
        </div>
        <p v-if="pendingOutboundDir" class="overview-notice overview-notice--warn" role="status">
          待保存目录：{{ pendingOutboundDir }}
        </p>
        <p class="muted">{{ outboundValidationText }}</p>
        <div v-if="payload?.outbound_invoice_dir || recentOutboundDirs.length" class="ws-native-stack">
          <div class="ws-row-actions">
            <span class="muted">当前使用：</span>
            <span v-if="payload?.outbound_invoice_dir" class="tag pill-ok path">{{ payload.outbound_invoice_dir }}</span>
            <span v-else class="muted">尚未保存</span>
          </div>
          <div v-if="recentOutboundDirs.length" class="ws-row-actions">
            <span class="muted">过去保存：</span>
            <span v-for="dir in recentOutboundDirs" :key="dir" class="ws-row-actions" style="gap:4px">
              <button type="button" class="ghost path" @click="selectRecentOutboundDir(dir)">{{ dir }}</button>
              <button type="button" class="ghost" aria-label="删除出库目录记录" @click="removeRecentOutboundDir(dir)">×</button>
            </span>
          </div>
        </div>
      </section>

      <div class="ws-native-grid">
        <article class="panel" aria-label="出库单发票选择">
          <div class="panel__head">
            <div><h3>出库单发票</h3><p class="muted">来自已保存的开具发票目录。</p></div>
          </div>
          <div class="ws-native-stack">
            <label class="field">
              发票号码
              <select v-model="selectedNumber.outbound" :disabled="exporting.outbound" @change="loadPreview('outbound')">
                <option value="">请选择出库发票</option>
                <option v-for="item in outboundChoices.items" :key="item.invoice_number" :value="item.invoice_number" :disabled="item.blocked">
                  {{ optionLabel(item) }}{{ item.blocked ? " · 明细冲突，待核对" : "" }}
                </option>
              </select>
            </label>
            <label class="field">
              搜索发票
              <input v-model="searchQuery.outbound" type="search" placeholder="发票号码或销售方" @input="listPages.outbound = 1">
            </label>
            <div class="ws-row-actions">
              <button type="button" class="ghost" :disabled="outboundChoices.page <= 1" @click="listPages.outbound -= 1">←</button>
              <span class="muted">第 {{ outboundChoices.page }} / {{ outboundChoices.pages }} 页 · {{ outboundChoices.total }} 张</span>
              <button type="button" class="ghost" :disabled="outboundChoices.page >= outboundChoices.pages" @click="listPages.outbound += 1">→</button>
            </div>
            <p class="muted">
              {{ outboundPreview ? `来源文件：${outboundPreview.source_file || "--"} · 合计：${outboundPreview.total_with_tax || "0.00"}` : "未选择出库发票" }}
            </p>
          </div>
        </article>

        <article class="panel" aria-label="出库单默认信息">
          <div class="panel__head">
            <div><h3>默认信息</h3><p class="muted">保存后作为出库单默认值复用。</p></div>
          </div>
          <div class="ws-form-grid">
            <label class="field">收货单位<input v-model="outboundDefaults['收货单位']" type="text" autocomplete="off"></label>
            <label class="field">地址<input v-model="outboundDefaults['地址']" type="text" autocomplete="off"></label>
            <label class="field">电话<input v-model="outboundDefaults['电话']" type="tel" autocomplete="off"></label>
            <label class="field">联系人<input v-model="outboundDefaults['联系人']" type="text" autocomplete="off"></label>
            <label class="field">编辑人<input v-model="outboundDefaults['编辑人']" type="text" autocomplete="off"></label>
            <label class="field">收货人<input v-model="outboundDefaults['收货人']" type="text" autocomplete="off"></label>
            <label class="field">项目负责人<input v-model="outboundDefaults['项目负责人']" type="text" autocomplete="off"></label>
          </div>
          <div class="actions" style="margin-top:12px">
            <button type="button" class="ghost" :disabled="savingDefaults.outbound" @click="saveDefaults('outbound')">
              {{ savingDefaults.outbound ? "保存中…" : "保存默认信息" }}
            </button>
            <button
              type="button"
              class="primary"
              :disabled="exporting.outbound || !selectedNumber.outbound || !outboundPreview || outboundPreview.provisional"
              @click="exportDocument('outbound')"
            >{{ exporting.outbound ? "导出中…" : "导出出库单" }}</button>
            <button type="button" :disabled="!lastExport.outbound || openingDoc.outbound" @click="openDocument('outbound')">打开出库单</button>
            <button type="button" :disabled="!lastExport.outbound || openingDoc.outbound" @click="openDocument('outbound', true)">打开文件所在位置</button>
          </div>
        </article>
      </div>

      <p v-if="exportResultText.outbound" class="banner banner--ok path" role="status">{{ exportResultText.outbound }}</p>

      <section class="panel" aria-label="出库单预览">
        <div class="panel__head">
          <h3>出库单预览</h3>
          <span class="muted">
            {{ outboundPreview ? `${outboundPreview.invoice_number} · ${outboundPreview.invoice_date || "--"} · ${outboundPreview.rows.length} 行明细` : "选择发票后生成预览" }}
          </span>
        </div>
        <div class="ws-doc-preview-scroll">
          <table v-if="outboundPreview" class="document-table document-table--outbound">
            <colgroup>
              <col v-for="(_w, idx) in outboundPreview.layout.column_widths" :key="idx" :style="{ width: colWidthPct(outboundPreview, idx) }">
            </colgroup>
            <tbody>
              <tr class="document-title-row"><th colspan="8">出 库 单</th></tr>
              <tr>
                <td colspan="2">收货单位：{{ outboundDefaults['收货单位'] || "" }}</td>
                <td colspan="3">开单日期：{{ outboundPreview.invoice_date || "" }}</td>
                <td colspan="3">单据编号：{{ outboundPreview.invoice_number || "" }}</td>
              </tr>
              <tr>
                <td colspan="2">地    址：{{ outboundDefaults['地址'] || "" }}</td>
                <td colspan="3">电    话：{{ outboundDefaults['电话'] || "" }}</td>
                <td colspan="3">联 系 人：{{ outboundDefaults['联系人'] || "" }}</td>
              </tr>
              <tr><th v-for="h in ['序号', '名称', '规格', '单位', '数量', '单价', '金额', '备 注']" :key="h">{{ h }}</th></tr>
              <tr v-for="(row, rIdx) in padRows(outboundPreview)" :key="rIdx">
                <td class="document-number">{{ row.index ?? "" }}</td><td>{{ row.item_name || "" }}</td>
                <td>{{ row.spec || "" }}</td><td>{{ row.unit || "" }}</td>
                <td class="document-number">{{ row.quantity || "" }}</td><td class="document-number">{{ row.unit_price || "" }}</td>
                <td class="document-number">{{ row.amount || "" }}</td><td></td>
              </tr>
              <tr>
                <td>合计(大写)</td><td colspan="3">{{ outboundPreview.total_with_tax_upper || "" }}</td>
                <td>合计（小写）</td><td colspan="3" class="document-total-amount">{{ outboundPreview.total_with_tax || "0.00" }}</td>
              </tr>
              <tr><td>备      注</td><td colspan="7"></td></tr>
              <tr>
                <td>编辑人</td><td>{{ outboundDefaults['编辑人'] || "" }}</td>
                <td colspan="2">收货人</td><td>{{ outboundDefaults['收货人'] || "" }}</td>
                <td colspan="2">项目负责人</td><td>{{ outboundDefaults['项目负责人'] || "" }}</td>
              </tr>
            </tbody>
          </table>
          <table v-else class="document-table"><tbody><tr><td>请选择发票</td></tr></tbody></table>
        </div>
      </section>
    </section>

    <WsModal
      v-if="existingDialog"
      :title="`${existingDialog.kind === 'inbound' ? '入库单' : '出库单'}已导出`"
      :subtitle="`该单据已导出在 ${existingDialog.status.folder_path || ''} 路径的文件夹内，是否继续导出副本？`"
      @close="resolveExistingDialog('cancel')"
    >
      <div class="ws-native-stack">
        <p class="path">{{ existingDialog.status.path || "" }}</p>
        <div class="actions">
          <button type="button" class="primary" @click="resolveExistingDialog('copy')">是，导出副本</button>
          <button type="button" @click="resolveExistingDialog('open')">打开该文件</button>
          <button type="button" class="ghost" @click="resolveExistingDialog('cancel')">否</button>
        </div>
      </div>
    </WsModal>
    </template>
  </div>
</template>
