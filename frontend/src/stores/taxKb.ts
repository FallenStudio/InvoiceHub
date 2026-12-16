import { defineStore } from "pinia";
import { ref } from "vue";
import { ApiError, request } from "../api/client";
import { errorText } from "../format";

export type TaxKbAuthorityLevel = "A_STATUTE" | "B_OFFICIAL_QA" | "B_INTERPRETATION";
export type TaxKbSourceType = "REGULATION" | "FAQ" | "INTERPRETATION";
export type TaxKbEffectiveStatus = "VALID" | "PARTIAL" | "INVALID" | "PENDING" | "UNKNOWN";
export type TaxKbReviewStatus = "ai_draft" | "human_reviewed" | "stale";

export interface TaxKbSourceStatusItem {
  source_id: string;
  name: string;
  host: string;
  authority_level: TaxKbAuthorityLevel;
  status: "online" | "degraded" | "offline" | "unknown";
  last_online_ok_at: string | null;
  last_error: string | null;
}

export interface TaxKbCacheStats {
  budget_bytes: number;
  used_bytes: number;
  document_count: number;
  pinned_count: number;
  pinned_bytes: number;
  min_budget_bytes?: number;
  max_budget_bytes?: number;
  path_hint?: string;
}

export interface TaxKbSettings {
  revision: number;
  cache_budget_mib: number;
  online_enabled: boolean;
  default_region_code: string;
}

export interface TaxKbNotesSummary {
  count: number;
  stale_count: number;
  corrupt_count?: number;
  path_hint?: string;
}

export interface TaxKbStatusPayload {
  mode: "online_first" | "offline_only";
  provider: string;
  online_search_configured: boolean;
  fgk_search_enabled?: boolean;
  znhd_search_enabled?: boolean;
  znhd_province_count?: number;
  calendar_enabled?: boolean;
  sources: TaxKbSourceStatusItem[];
  cache: TaxKbCacheStats;
  notes?: TaxKbNotesSummary;
  settings: TaxKbSettings;
}

export interface TaxKbNoteRelatedDoc {
  doc_id: string;
  doc_no?: string | null;
  authority_level?: TaxKbAuthorityLevel;
  title?: string | null;
  source_content_hash?: string;
  source_effective_status?: TaxKbEffectiveStatus;
  cached?: boolean;
  current_effective_status?: TaxKbEffectiveStatus | null;
  current_title?: string | null;
}

export interface TaxKbNoteStaleRef {
  doc_id: string;
  doc_no?: string | null;
  title: string;
  current_effective_status: TaxKbEffectiveStatus;
  reasons: string[];
}

export interface TaxKbNoteItem {
  schema: string;
  note_id: string;
  title: string;
  created_at: string;
  updated_at: string;
  revision: number;
  author_kind: "external_agent" | "user";
  agent_source: string;
  model_version: string;
  review_status: "ai_draft" | "human_reviewed";
  review_label: string;
  tax_tags: string[];
  region_code: string;
  related_docs: TaxKbNoteRelatedDoc[];
  stale_refs: TaxKbNoteStaleRef[];
  stale_count: number;
  byte_size: number;
  excerpt: string;
  body_md?: string;
  raw_markdown?: string;
}

export interface TaxKbNotesPayload {
  total: number;
  page: number;
  page_size: number;
  corrupt_count?: number;
  items: TaxKbNoteItem[];
}

export interface TaxKbNotesParams {
  q?: string;
  doc_id?: string;
  tax_tag?: string;
  review_status?: "" | "ai_draft" | "human_reviewed";
  stale_only?: boolean;
  page?: number;
  page_size?: number;
}

export interface TaxKbNoteWritePayload {
  note_id?: string;
  title?: string;
  body_md?: string;
  raw_markdown?: string;
  author_kind?: "external_agent" | "user";
  agent_source?: string;
  model_version?: string;
  review_status?: "ai_draft" | "human_reviewed";
  tax_tags?: string[];
  region_code?: string;
  related_docs?: Array<TaxKbNoteRelatedDoc | { doc_id: string }>;
  pin_related_docs?: boolean;
  revision?: number;
}

export interface TaxKbInsightWritePayload {
  one_sentence: string;
  applicability_checklist: string[];
  action_steps: TaxKbInsightStep[];
  pitfalls: TaxKbInsightStep[];
  cpa_notes: TaxKbInsightStep[];
  review_status: "ai_draft" | "human_reviewed";
  model_version: string;
  prompt_version: string;
  pin_document?: boolean;
}

export interface TaxKbCalendarItem {
  calendar_id: string;
  tax_item: string;
  start_date: string | null;
  end_date: string | null;
  authority_code: string;
  authority_name: string;
  note: string;
}

export interface TaxKbCalendarPayload {
  month: string;
  region_code: string;
  region_label?: string;
  status: "available" | "unannounced" | "offline";
  mode: string;
  notice: string;
  degraded_reason?: string;
  items: TaxKbCalendarItem[];
  source_url: string;
}

export interface TaxKbListItem {
  doc_id: string;
  title: string;
  doc_no: string | null;
  authority_level: TaxKbAuthorityLevel;
  source_type: TaxKbSourceType;
  source_id?: string | null;
  raw_url: string;
  cached: boolean;
  pinned: boolean;
  issuer?: string;
  publish_date?: string | null;
  effective_status?: TaxKbEffectiveStatus;
  region_code?: string;
  tax_tags?: string[];
  byte_size?: number;
}

export type TaxKbSearchScope = "auto" | "online" | "local";

export interface TaxKbSearchPayload {
  mode: "local_cache" | "cache_fresh" | "online" | "offline_cache";
  scope?: TaxKbSearchScope;
  degraded_reason: string | null;
  notice: string;
  total: number;
  page: number;
  page_size: number;
  items: TaxKbListItem[];
}

export interface TaxKbRelationItem {
  doc_id: string | null;
  title: string | null;
  doc_no: string | null;
  authority_level?: TaxKbAuthorityLevel;
  raw_url: string | null;
  cached?: boolean;
  relation_type: string;
  affected_clauses: string | null;
  note: string | null;
}

export interface TaxKbInsightStep {
  text: string;
  clause_ref?: string | null;
}

export interface TaxKbInsight {
  one_sentence: string;
  applicability_checklist: string[];
  action_steps: TaxKbInsightStep[];
  pitfalls: TaxKbInsightStep[];
  cpa_notes: TaxKbInsightStep[];
  review_status: TaxKbReviewStatus;
  review_label: string;
  model_version: string;
  prompt_version: string;
  updated_at: string;
}

export interface TaxKbLinkedRule {
  rule_id: string;
  clause_ref: string | null;
  last_checked_hash: string | null;
  stale: boolean;
}

export interface TaxKbDocumentDetailPayload {
  mode: string;
  stale: boolean;
  degraded_reason: string | null;
  document: {
    doc_id: string;
    title: string;
    doc_no: string | null;
    doc_no_norm: string | null;
    authority_level: TaxKbAuthorityLevel;
    source_type: TaxKbSourceType;
    issuer: string;
    publish_date: string | null;
    effective_from: string | null;
    effective_to: string | null;
    effective_status: TaxKbEffectiveStatus;
    region_code: string;
    content_md: string;
    raw_url: string;
    content_hash: string;
    fetch_mode: string;
    fetched_at: string;
    expires_at: string | null;
    byte_size: number;
    tax_tags: string[];
    pinned: boolean;
  };
  revision_alerts: TaxKbRelationItem[];
  related_qa: TaxKbRelationItem[];
  relations: {
    incoming: TaxKbRelationItem[];
    outgoing: TaxKbRelationItem[];
  };
  insight: TaxKbInsight | null;
  linked_rules: TaxKbLinkedRule[];
}

export interface TaxKbCompanyMatchItem extends TaxKbListItem {
  match_reasons: string[];
}

export interface TaxKbCompanyMatchesPayload {
  mode: "local_cache";
  company_id: string;
  dimensions: {
    region_code: string | null;
    taxpayer_type: string | null;
    taxpayer_label: string | null;
    accounting_standard: string | null;
    accounting_standard_label?: string | null;
    industry?: string | null;
    tax_types: string[];
  };
  unavailable_dimensions: string[];
  items: TaxKbCompanyMatchItem[];
  notice: string;
}

export interface TaxKbSearchParams {
  q?: string;
  scope?: TaxKbSearchScope;
  authority_level?: "" | TaxKbAuthorityLevel;
  source_type?: "" | TaxKbSourceType;
  region_code?: string;
  tax_tag?: string;
  effective_status?: "" | TaxKbEffectiveStatus;
  include_invalid?: boolean;
  page?: number;
  page_size?: number;
}

export const AUTHORITY_LABELS: Record<TaxKbAuthorityLevel, string> = {
  A_STATUTE: "A 级 · 官方政策原文",
  B_OFFICIAL_QA: "B 级 · 官方 12366 实务问答",
  B_INTERPRETATION: "B 级 · 官方解读",
};

export const EFFECTIVE_LABELS: Record<TaxKbEffectiveStatus, string> = {
  VALID: "现行有效",
  PARTIAL: "部分失效 / 修订中",
  INVALID: "已失效 / 废止",
  PENDING: "尚未生效",
  UNKNOWN: "效力待核实",
};

export const RELATION_LABELS: Record<string, string> = {
  AMENDS: "修订",
  REPEALS_FULL: "全文废止",
  REPEALS_PARTIAL: "部分废止",
  INTERPRETS: "官方解读",
  CITES: "引用",
  SUPERSEDES: "替代",
};

export const REVIEW_STATUS_LABELS: Record<TaxKbReviewStatus, string> = {
  ai_draft: "AI 预解读草稿",
  human_reviewed: "已人工复核",
  stale: "解读已失效",
};

export const SOURCE_STATUS_LABELS: Record<string, string> = {
  online: "在线可用",
  degraded: "受限",
  offline: "离线不可达",
  unknown: "尚未探测",
};

export const TAX_KB_REGIONS: ReadonlyArray<{ code: string; label: string }> = [
  { code: "000000", label: "全国（默认）" },
  { code: "110000", label: "北京市" },
  { code: "120000", label: "天津市" },
  { code: "130000", label: "河北省" },
  { code: "140000", label: "山西省" },
  { code: "150000", label: "内蒙古自治区" },
  { code: "210000", label: "辽宁省" },
  { code: "210200", label: "大连市" },
  { code: "220000", label: "吉林省" },
  { code: "230000", label: "黑龙江省" },
  { code: "310000", label: "上海市" },
  { code: "320000", label: "江苏省" },
  { code: "330000", label: "浙江省" },
  { code: "330200", label: "宁波市" },
  { code: "340000", label: "安徽省" },
  { code: "350000", label: "福建省" },
  { code: "350200", label: "厦门市" },
  { code: "360000", label: "江西省" },
  { code: "370000", label: "山东省" },
  { code: "370200", label: "青岛市" },
  { code: "410000", label: "河南省" },
  { code: "420000", label: "湖北省" },
  { code: "430000", label: "湖南省" },
  { code: "440000", label: "广东省" },
  { code: "440300", label: "深圳市" },
  { code: "450000", label: "广西壮族自治区" },
  { code: "460000", label: "海南省" },
  { code: "500000", label: "重庆市" },
  { code: "510000", label: "四川省" },
  { code: "520000", label: "贵州省" },
  { code: "530000", label: "云南省" },
  { code: "540000", label: "西藏自治区" },
  { code: "610000", label: "陕西省" },
  { code: "620000", label: "甘肃省" },
  { code: "630000", label: "青海省" },
  { code: "640000", label: "宁夏回族自治区" },
  { code: "650000", label: "新疆维吾尔自治区" },
];

export const AGENT_SOURCE_LABELS: Record<string, string> = {
  workbuddy: "WorkBuddy",
  codex: "Codex",
  claude_code: "Claude Code",
  manual: "人工整理",
  other: "外部 Agent",
};

export const TAX_KB_TAGS: ReadonlyArray<string> = [
  "增值税",
  "企业所得税",
  "个人所得税",
  "小规模纳税人",
  "一般纳税人",
  "数电票",
  "进项抵扣",
  "研发费用加计扣除",
  "印花税",
  "六税两费",
];

export const TAX_KB_QUICK_QUERIES: ReadonlyArray<string> = [
  "增值税",
  "小规模纳税人",
  "数电票",
  "企业所得税",
  "进项抵扣",
  "六税两费",
];

export const TAX_KB_SOURCE_LABELS: Record<string, string> = {
  chinatax_fgk: "总局法规库",
  chinatax_znhd: "统一税费知识库",
  chinatax_12366: "12366 平台",
  chinatax: "国家税务总局",
  mof: "财政部",
  mof_szs: "财政部税政司",
};

export function normalizeTaxKbProvinceCode(code?: string | null): string {
  const cleaned = String(code || "").trim();
  if (!/^\d{6}$/.test(cleaned)) return "000000";
  if (TAX_KB_REGIONS.some((item) => item.code === cleaned)) return cleaned;
  const prov = `${cleaned.slice(0, 2)}0000`;
  return TAX_KB_REGIONS.some((item) => item.code === prov) ? prov : "000000";
}

export function taxKbSourceLabel(sourceId?: string | null, rawUrl?: string | null): string {
  if (sourceId && TAX_KB_SOURCE_LABELS[sourceId]) return TAX_KB_SOURCE_LABELS[sourceId]!;
  const url = String(rawUrl || "").toLowerCase();
  if (url.includes("fgk.chinatax.gov.cn")) return "总局法规库";
  if (url.includes("znhd.") && url.includes("chinatax.gov.cn")) return "统一税费知识库";
  if (url.includes("12366.chinatax.gov.cn")) return "12366 平台";
  if (url.includes("mof.gov.cn")) return "财政部";
  if (url.includes("chinatax.gov.cn")) return "国家税务总局";
  return "";
}

export function regionLabel(code?: string | null): string {
  const hit = TAX_KB_REGIONS.find((item) => item.code === code);
  if (hit) return hit.label;
  if (code && /^\d{6}$/.test(code)) {
    const prov = TAX_KB_REGIONS.find((item) => item.code === `${code.slice(0, 2)}0000`);
    if (prov) return `${prov.label}（${code}）`;
  }
  return code || "全国";
}

export function formatKbBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 ** 2) return `${(bytes / 1024).toFixed(1)} KiB`;
  return `${(bytes / 1024 ** 2).toFixed(1)} MiB`;
}

export function extractTaxKbError(cause: unknown): {
  code: string;
  message: string;
  reasons: string[];
  revision?: number;
} {
  if (cause instanceof ApiError) {
    const data = cause.data ?? {};
    const reasons = Array.isArray(data.reasons)
      ? data.reasons.map((item) => String(item))
      : [];
    const revision = typeof data.revision === "number" ? data.revision : undefined;
    return {
      code: cause.code || "",
      message: cause.message || errorText(cause),
      reasons,
      revision,
    };
  }
  return { code: "", message: errorText(cause), reasons: [] };
}

export const useTaxKbStore = defineStore("taxKb", () => {
  const status = ref<TaxKbStatusPayload | null>(null);
  const statusLoading = ref(false);
  const statusError = ref("");

  const searchResult = ref<TaxKbSearchPayload | null>(null);
  const searchLoading = ref(false);
  const searchError = ref("");
  const searchErrorCode = ref("");
  const searchErrorReasons = ref<string[]>([]);

  const activeDocId = ref("");
  const docDetail = ref<TaxKbDocumentDetailPayload | null>(null);
  const docLoading = ref(false);
  const docError = ref("");
  const docErrorCode = ref("");

  const companyMatches = ref<TaxKbCompanyMatchesPayload | null>(null);
  const matchesLoading = ref(false);
  const matchesError = ref("");

  const notesResult = ref<TaxKbNotesPayload | null>(null);
  const notesLoading = ref(false);
  const notesError = ref("");
  // null = the global notes directory; a company id selects that company's folder notes.
  const notesCompanyId = ref<string | null>(null);
  function normalizeScope(companyId?: string | null): string | null {
    if (companyId === undefined) return notesCompanyId.value;
    return companyId || null;
  }
  function setNotesCompany(companyId: string | null): void {
    const next = companyId || null;
    if (notesCompanyId.value === next) return;
    notesCompanyId.value = next;
    // Invalidate all in-flight note requests and drop stale results from the prior scope.
    notesTurn += 1;
    docNotesTurn += 1;
    noteTurn += 1;
    notesResult.value = null;
    notesError.value = "";
    notesLoading.value = false;
    docNotes.value = [];
    docNotesError.value = "";
    docNotesLoading.value = false;
    activeNoteId.value = "";
    noteDetail.value = null;
    noteError.value = "";
    noteLoading.value = false;
  }
  function notesBase(companyId?: string | null): string {
    const scope = normalizeScope(companyId);
    return scope
      ? `/api/v1/companies/${encodeURIComponent(scope)}/tax-kb/notes`
      : "/api/v1/tax-kb/notes";
  }

  const docNotes = ref<TaxKbNoteItem[]>([]);
  const docNotesLoading = ref(false);
  const docNotesError = ref("");

  const activeNoteId = ref("");
  const noteDetail = ref<TaxKbNoteItem | null>(null);
  const noteLoading = ref(false);
  const noteError = ref("");

  const noteSaving = ref(false);
  const insightSaving = ref(false);
  const calendarData = ref<TaxKbCalendarPayload | null>(null);
  const calendarLoading = ref(false);
  const calendarError = ref("");

  const settingsSaving = ref(false);
  const pinBusyId = ref("");
  const clearBusy = ref(false);
  const seedBusy = ref(false);

  let statusTurn = 0;
  let searchTurn = 0;
  let docTurn = 0;
  let matchesTurn = 0;
  let notesTurn = 0;
  let docNotesTurn = 0;
  let noteTurn = 0;
  let calendarTurn = 0;

  async function loadStatus(probe = false): Promise<TaxKbStatusPayload | null> {
    const turn = ++statusTurn;
    statusLoading.value = true;
    statusError.value = "";
    try {
      const data = await request<TaxKbStatusPayload>(`/api/v1/tax-kb/status${probe ? "?probe=true" : ""}`);
      const valid = Boolean(data && typeof data.mode === "string" && data.cache && data.settings);
      if (turn === statusTurn && valid) status.value = data;
      return valid ? data : null;
    } catch (cause) {
      if (turn === statusTurn) statusError.value = extractTaxKbError(cause).message;
      return null;
    } finally {
      if (turn === statusTurn) statusLoading.value = false;
    }
  }

  async function search(params: TaxKbSearchParams = {}): Promise<TaxKbSearchPayload | null> {
    const turn = ++searchTurn;
    searchLoading.value = true;
    searchError.value = "";
    searchErrorCode.value = "";
    searchErrorReasons.value = [];
    const query = new URLSearchParams();
    if (params.q?.trim()) query.set("q", params.q.trim());
    if (params.scope && params.scope !== "auto") query.set("scope", params.scope);
    if (params.authority_level) query.set("authority_level", params.authority_level);
    if (params.source_type) query.set("source_type", params.source_type);
    if (params.region_code) query.set("region_code", params.region_code);
    if (params.tax_tag) query.set("tax_tag", params.tax_tag);
    if (params.effective_status) query.set("effective_status", params.effective_status);
    if (params.include_invalid) query.set("include_invalid", "true");
    if (params.page && params.page > 1) query.set("page", String(params.page));
    if (params.page_size && params.page_size !== 20) query.set("page_size", String(params.page_size));
    const qs = query.toString();

    try {
      const data = await request<TaxKbSearchPayload>(`/api/v1/tax-kb/documents${qs ? `?${qs}` : ""}`);
      const valid = Boolean(data && Array.isArray(data.items));
      if (turn === searchTurn && valid) searchResult.value = data;
      return valid ? data : null;
    } catch (cause) {
      if (turn === searchTurn) {
        const parsed = extractTaxKbError(cause);
        searchError.value = parsed.message;
        searchErrorCode.value = parsed.code;
        searchErrorReasons.value = parsed.reasons;
      }
      return null;
    } finally {
      if (turn === searchTurn) searchLoading.value = false;
    }
  }

  async function openDocument(docId: string): Promise<TaxKbDocumentDetailPayload | null> {
    const turn = ++docTurn;
    activeDocId.value = docId;
    docLoading.value = true;
    docError.value = "";
    docErrorCode.value = "";
    try {
      const data = await request<TaxKbDocumentDetailPayload>(`/api/v1/tax-kb/documents/${encodeURIComponent(docId)}`);
      if (turn === docTurn) docDetail.value = data;
      return data;
    } catch (cause) {
      if (turn === docTurn) {
        const parsed = extractTaxKbError(cause);
        docError.value = parsed.message;
        docErrorCode.value = parsed.code;
        docDetail.value = null;
      }
      return null;
    } finally {
      if (turn === docTurn) docLoading.value = false;
    }
  }

  function clearDocument(): void {
    docTurn += 1;
    activeDocId.value = "";
    docDetail.value = null;
    docError.value = "";
    docErrorCode.value = "";
  }

  async function loadCompanyMatches(companyId: string): Promise<TaxKbCompanyMatchesPayload | null> {
    const turn = ++matchesTurn;
    matchesLoading.value = true;
    matchesError.value = "";
    try {
      const data = await request<TaxKbCompanyMatchesPayload>(
        `/api/v1/tax-kb/companies/${encodeURIComponent(companyId)}/matches`,
      );
      if (turn === matchesTurn) companyMatches.value = data;
      return data;
    } catch (cause) {
      if (turn === matchesTurn) matchesError.value = extractTaxKbError(cause).message;
      return null;
    } finally {
      if (turn === matchesTurn) matchesLoading.value = false;
    }
  }

  async function updateSettings(payload: TaxKbSettings): Promise<{ settings: TaxKbSettings; evicted: number; cache: TaxKbCacheStats }> {
    settingsSaving.value = true;
    try {
      const result = await request<{ settings: TaxKbSettings; evicted: number; cache: TaxKbCacheStats }>(
        "/api/v1/tax-kb/cache/settings",
        { method: "PUT", body: payload },
      );
      if (status.value) {
        status.value = {
          ...status.value,
          mode: result.settings.online_enabled ? "online_first" : "offline_only",
          settings: result.settings,
          cache: { ...status.value.cache, ...result.cache },
        };
      }
      return result;
    } finally {
      settingsSaving.value = false;
    }
  }

  async function togglePin(docId: string, pinned: boolean): Promise<TaxKbCacheStats & { doc_id: string; pinned: boolean }> {
    pinBusyId.value = docId;
    try {
      const result = await request<TaxKbCacheStats & { doc_id: string; pinned: boolean }>(
        `/api/v1/tax-kb/documents/${encodeURIComponent(docId)}/pin`,
        { method: "POST", body: { pinned } },
      );
      if (docDetail.value && docDetail.value.document.doc_id === docId) {
        docDetail.value = {
          ...docDetail.value,
          document: { ...docDetail.value.document, pinned: result.pinned },
        };
      }
      if (searchResult.value) {
        searchResult.value = {
          ...searchResult.value,
          items: searchResult.value.items.map((item) =>
            item.doc_id === docId ? { ...item, pinned: result.pinned, cached: true } : item,
          ),
        };
      }
      if (companyMatches.value) {
        companyMatches.value = {
          ...companyMatches.value,
          items: companyMatches.value.items.map((item) =>
            item.doc_id === docId ? { ...item, pinned: result.pinned, cached: true } : item,
          ),
        };
      }
      if (status.value) {
        status.value = {
          ...status.value,
          cache: {
            ...status.value.cache,
            budget_bytes: result.budget_bytes,
            used_bytes: result.used_bytes,
            document_count: result.document_count,
            pinned_count: result.pinned_count,
            pinned_bytes: result.pinned_bytes,
          },
        };
      }
      return result;
    } finally {
      pinBusyId.value = "";
    }
  }

  async function clearCache(keepPinned: boolean): Promise<TaxKbCacheStats & { removed: number }> {
    clearBusy.value = true;
    try {
      const result = await request<TaxKbCacheStats & { removed: number }>("/api/v1/tax-kb/cache/clear", {
        method: "POST",
        body: { keep_pinned: keepPinned },
      });
      if (!keepPinned || !docDetail.value?.document.pinned) {
        docDetail.value = null;
        activeDocId.value = "";
      }
      if (status.value) {
        status.value = {
          ...status.value,
          cache: {
            ...status.value.cache,
            budget_bytes: result.budget_bytes,
            used_bytes: result.used_bytes,
            document_count: result.document_count,
            pinned_count: result.pinned_count,
            pinned_bytes: result.pinned_bytes,
          },
        };
      }
      return result;
    } finally {
      clearBusy.value = false;
    }
  }

  async function importSeed(seedPackage: Record<string, unknown>): Promise<TaxKbCacheStats & { imported: number }> {
    seedBusy.value = true;
    try {
      const result = await request<TaxKbCacheStats & { imported: number }>("/api/v1/tax-kb/seed/import", {
        method: "POST",
        body: seedPackage,
      });
      await loadStatus(false);
      return result;
    } finally {
      seedBusy.value = false;
    }
  }

  async function saveInsight(docId: string, payload: TaxKbInsightWritePayload): Promise<TaxKbDocumentDetailPayload> {
    insightSaving.value = true;
    try {
      const updated = await request<TaxKbDocumentDetailPayload>(
        `/api/v1/tax-kb/documents/${encodeURIComponent(docId)}/insight`,
        { method: "PUT", body: payload },
      );
      if (activeDocId.value === docId) {
        docDetail.value = updated;
      }
      if (payload.pin_document) {
        void loadStatus(false);
      }
      return updated;
    } finally {
      insightSaving.value = false;
    }
  }

  async function loadNotes(
    params: TaxKbNotesParams = {},
    companyId?: string | null,
  ): Promise<TaxKbNotesPayload | null> {
    const scope = normalizeScope(companyId);
    if (companyId !== undefined && notesCompanyId.value !== scope) {
      setNotesCompany(scope);
    }
    const turn = ++notesTurn;
    notesLoading.value = true;
    notesError.value = "";
    const query = new URLSearchParams();
    if (params.q?.trim()) query.set("q", params.q.trim());
    if (params.doc_id) query.set("doc_id", params.doc_id);
    if (params.tax_tag) query.set("tax_tag", params.tax_tag);
    if (params.review_status) query.set("review_status", params.review_status);
    if (params.stale_only) query.set("stale_only", "true");
    if (params.page && params.page > 1) query.set("page", String(params.page));
    if (params.page_size && params.page_size !== 20) query.set("page_size", String(params.page_size));
    const qs = query.toString();
    try {
      const data = await request<TaxKbNotesPayload>(`${notesBase(scope)}${qs ? `?${qs}` : ""}`);
      if (turn === notesTurn && notesCompanyId.value === scope) notesResult.value = data;
      return data;
    } catch (cause) {
      if (turn === notesTurn && notesCompanyId.value === scope) {
        notesResult.value = null;
        notesError.value = extractTaxKbError(cause).message;
      }
      return null;
    } finally {
      if (turn === notesTurn) notesLoading.value = false;
    }
  }

  async function loadDocNotes(docId: string, companyId?: string | null): Promise<TaxKbNoteItem[]> {
    const scope = normalizeScope(companyId);
    const turn = ++docNotesTurn;
    docNotesLoading.value = true;
    docNotesError.value = "";
    try {
      const data = await request<TaxKbNotesPayload>(
        `${notesBase(scope)}?doc_id=${encodeURIComponent(docId)}&page_size=50`,
      );
      if (turn === docNotesTurn && notesCompanyId.value === scope) docNotes.value = data.items ?? [];
      return data.items ?? [];
    } catch (cause) {
      if (turn === docNotesTurn && notesCompanyId.value === scope) {
        docNotesError.value = extractTaxKbError(cause).message;
        docNotes.value = [];
      }
      return [];
    } finally {
      if (turn === docNotesTurn) docNotesLoading.value = false;
    }
  }

  async function fetchNote(noteId: string, companyId?: string | null): Promise<TaxKbNoteItem | null> {
    const scope = normalizeScope(companyId);
    try {
      return await request<TaxKbNoteItem>(`${notesBase(scope)}/${encodeURIComponent(noteId)}`);
    } catch {
      return null;
    }
  }

  async function openNote(noteId: string, companyId?: string | null): Promise<TaxKbNoteItem | null> {
    const scope = normalizeScope(companyId);
    if (companyId !== undefined && notesCompanyId.value !== scope) {
      setNotesCompany(scope);
    }
    const turn = ++noteTurn;
    activeNoteId.value = noteId;
    noteLoading.value = true;
    noteError.value = "";
    try {
      const data = await request<TaxKbNoteItem>(`${notesBase(scope)}/${encodeURIComponent(noteId)}`);
      if (turn === noteTurn && notesCompanyId.value === scope) noteDetail.value = data;
      return data;
    } catch (cause) {
      if (turn === noteTurn && notesCompanyId.value === scope) {
        noteError.value = extractTaxKbError(cause).message;
        noteDetail.value = null;
      }
      return null;
    } finally {
      if (turn === noteTurn) noteLoading.value = false;
    }
  }

  function clearNote(): void {
    noteTurn += 1;
    activeNoteId.value = "";
    noteDetail.value = null;
    noteError.value = "";
  }

  async function createNote(
    payload: TaxKbNoteWritePayload,
    companyId?: string | null,
  ): Promise<TaxKbNoteItem> {
    const scope = normalizeScope(companyId);
    noteSaving.value = true;
    try {
      const created = await request<TaxKbNoteItem>(notesBase(scope), {
        method: "POST",
        body: payload,
      });
      await loadStatus(false);
      return created;
    } finally {
      noteSaving.value = false;
    }
  }

  async function updateNote(
    noteId: string,
    payload: TaxKbNoteWritePayload,
    companyId?: string | null,
  ): Promise<TaxKbNoteItem> {
    const scope = normalizeScope(companyId);
    noteSaving.value = true;
    try {
      const updated = await request<TaxKbNoteItem>(`${notesBase(scope)}/${encodeURIComponent(noteId)}`, {
        method: "PUT",
        body: payload,
      });
      if (notesCompanyId.value === scope) {
        if (noteDetail.value?.note_id === noteId) {
          noteDetail.value = updated;
        }
        docNotes.value = docNotes.value.map((item) => (item.note_id === noteId ? updated : item));
        if (notesResult.value) {
          notesResult.value = {
            ...notesResult.value,
            items: notesResult.value.items.map((item) => (item.note_id === noteId ? updated : item)),
          };
        }
      }
      return updated;
    } finally {
      noteSaving.value = false;
    }
  }

  async function deleteNote(
    noteId: string,
    companyId?: string | null,
    revision?: number,
  ): Promise<{ note_id: string; method: string }> {
    const scope = normalizeScope(companyId);
    const revQuery = typeof revision === "number" && Number.isInteger(revision) && revision >= 1
      ? `?revision=${revision}`
      : "";
    noteSaving.value = true;
    try {
      const result = await request<{ note_id: string; method: string }>(
        `${notesBase(scope)}/${encodeURIComponent(noteId)}${revQuery}`,
        { method: "DELETE" },
      );
      if (notesCompanyId.value === scope) {
        if (activeNoteId.value === noteId) {
          clearNote();
        }
        docNotes.value = docNotes.value.filter((item) => item.note_id !== noteId);
        if (notesResult.value) {
          notesResult.value = {
            ...notesResult.value,
            total: Math.max(0, notesResult.value.total - 1),
            items: notesResult.value.items.filter((item) => item.note_id !== noteId),
          };
        }
      }
      await loadStatus(false);
      return result;
    } finally {
      noteSaving.value = false;
    }
  }

  async function loadCalendar(month: string, regionCode = "000000"): Promise<TaxKbCalendarPayload | null> {
    const turn = ++calendarTurn;
    calendarLoading.value = true;
    calendarError.value = "";
    try {
      const data = await request<TaxKbCalendarPayload>(
        `/api/v1/tax-kb/calendar?month=${encodeURIComponent(month)}&region_code=${encodeURIComponent(regionCode)}`,
      );
      const valid = Boolean(data && typeof data.status === "string" && Array.isArray(data.items));
      if (turn === calendarTurn && valid) calendarData.value = data;
      return valid ? data : null;
    } catch (cause) {
      if (turn === calendarTurn) calendarError.value = extractTaxKbError(cause).message;
      return null;
    } finally {
      if (turn === calendarTurn) calendarLoading.value = false;
    }
  }

  return {
    status,
    statusLoading,
    statusError,
    searchResult,
    searchLoading,
    searchError,
    searchErrorCode,
    searchErrorReasons,
    activeDocId,
    docDetail,
    docLoading,
    docError,
    docErrorCode,
    companyMatches,
    matchesLoading,
    matchesError,
    notesResult,
    notesLoading,
    notesError,
    notesCompanyId,
    setNotesCompany,
    docNotes,
    docNotesLoading,
    docNotesError,
    activeNoteId,
    noteDetail,
    noteLoading,
    noteError,
    noteSaving,
    insightSaving,
    calendarData,
    calendarLoading,
    calendarError,
    settingsSaving,
    pinBusyId,
    clearBusy,
    seedBusy,
    loadStatus,
    search,
    openDocument,
    clearDocument,
    loadCompanyMatches,
    updateSettings,
    togglePin,
    clearCache,
    importSeed,
    saveInsight,
    loadNotes,
    loadDocNotes,
    fetchNote,
    openNote,
    clearNote,
    createNote,
    updateNote,
    deleteNote,
    loadCalendar,
  };
});
