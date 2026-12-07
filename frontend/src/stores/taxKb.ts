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

export interface TaxKbStatusPayload {
  mode: "online_first" | "offline_only";
  provider: string;
  online_search_configured: boolean;
  sources: TaxKbSourceStatusItem[];
  cache: TaxKbCacheStats;
  settings: TaxKbSettings;
}

export interface TaxKbListItem {
  doc_id: string;
  title: string;
  doc_no: string | null;
  authority_level: TaxKbAuthorityLevel;
  source_type: TaxKbSourceType;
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

export interface TaxKbSearchPayload {
  mode: "local_cache" | "cache_fresh" | "online" | "offline_cache";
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
    tax_types: string[];
  };
  unavailable_dimensions: string[];
  items: TaxKbCompanyMatchItem[];
  notice: string;
}

export interface TaxKbSearchParams {
  q?: string;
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
  { code: "310000", label: "上海市" },
  { code: "320000", label: "江苏省" },
  { code: "330000", label: "浙江省" },
  { code: "440000", label: "广东省" },
];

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

export function regionLabel(code?: string | null): string {
  const hit = TAX_KB_REGIONS.find((item) => item.code === code);
  return hit?.label ?? (code || "全国");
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

  const settingsSaving = ref(false);
  const pinBusyId = ref("");
  const clearBusy = ref(false);
  const seedBusy = ref(false);

  let statusTurn = 0;
  let searchTurn = 0;
  let docTurn = 0;
  let matchesTurn = 0;

  async function loadStatus(probe = false): Promise<TaxKbStatusPayload | null> {
    const turn = ++statusTurn;
    statusLoading.value = true;
    statusError.value = "";
    try {
      const data = await request<TaxKbStatusPayload>(`/api/v1/tax-kb/status${probe ? "?probe=true" : ""}`);
      if (turn === statusTurn && data && data.cache && data.settings) status.value = data;
      return data;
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
      if (turn === searchTurn) searchResult.value = data;
      return data;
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
  };
});
