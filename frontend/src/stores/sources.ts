import { defineStore } from "pinia";
import { computed, ref } from "vue";
import { request } from "../api/client";
import { errorText } from "../format";

export type SourceAuthMode = "ssh_agent" | "credential_password" | "credential_key";

export interface ServerSourceProgress {
  phase: string;
  completed?: number;
  total?: number;
  enumerated?: number;
  bytes?: number;
  total_bytes?: number;
  downloaded?: number;
}

export interface ServerSourceCapabilities {
  mounted: boolean;
  sftp_agent: boolean;
  private_key: boolean;
  password: boolean;
  remote_write: boolean;
  change_cursor: boolean;
}

export interface ServerSource {
  id: string;
  name: string;
  protocol: "mounted" | "sftp";
  root: string;
  host?: string;
  port?: number;
  username?: string;
  revision: number;
  connection: string;
  sync: string;
  error: string;
  error_code?: string;
  task_id: string;
  auth_mode?: SourceAuthMode;
  has_credential?: boolean;
  fingerprints: string[];
  fingerprint?: string;
  generation: string;
  snapshot: string;
  scan_complete?: boolean;
  last_complete_at: string;
  last_verified_at?: string;
  coverage: string;
  entry_count: number;
  cached_count: number;
  cache_budget: number;
  cache_usage?: { objects?: number; bytes?: number; files?: number };
  summarized_scopes?: string[];
  binding?: { company_id: string; role: string; scope_parent_id?: string; binding_revision?: number } | null;
  modules?: Record<string, boolean>;
  progress?: ServerSourceProgress;
}

export interface MountedShare {
  name: string;
  path: string;
  remote: string;
  fs_type: string;
}

export interface ServerEntry {
  id: string;
  name: string;
  relative: string;
  kind: "file" | "directory";
  size: number;
  cached?: boolean;
}

export interface ServerBreadcrumb {
  id: string;
  name: string;
}

export interface ServerListing {
  source: ServerSource;
  items: ServerEntry[];
  count: number;
  page: number;
  breadcrumbs: ServerBreadcrumb[];
  scope: { files: number; bytes: number; readable_files?: number };
}

export interface ServerInvoiceRow {
  entry_id: string;
  invoice_key: string;
  relative: string;
  source_path: string;
  source_file: string;
  file_format: string;
  invoice_number: string;
  invoice_type: string;
  business_type: string;
  classification_status: string;
  classification_issue: string;
  tax_rate: string;
  invoice_date: string;
  amount: string;
  tax_amount: string;
  pretax_amount: string;
  seller: string;
  buyer: string;
  duplicate: boolean;
  status: string;
  cached?: boolean;
}

export interface ServerInvoiceStatsBucket {
  total: number;
  recognized: number;
  needs_review: number;
  duplicates: number;
  total_amount: string;
  total_amount_valid_count: number;
  total_amount_missing_count: number;
  total_amount_conflict_count: number;
}

export interface ServerSummaryPayload {
  available: boolean;
  message?: string;
  generation?: string;
  source_generation?: string;
  last_complete_at?: string;
  stale?: boolean;
  items?: ServerInvoiceRow[];
  count?: number;
  total_count?: number;
  page?: number;
  page_size?: number;
  breadcrumbs?: ServerBreadcrumb[];
  scope_parent_id?: string;
  scope_name?: string;
  invoice_stats?: {
    all: ServerInvoiceStatsBucket;
    filtered: ServerInvoiceStatsBucket;
  };
  cost_failed_count?: number;
  cost_error?: string;
  ledger?: { totals: { input: { count: number; total: string; pretax: string; tax: string } } };
  scope?: string;
  stats?: { parsed: number; reused: number };
}

export interface ServerPreviewFile {
  file_number: number;
  entry_id: string;
  name: string;
  preview_type: string;
  page_count: number;
  reason: string;
  stale: boolean;
  verified_at: string;
  page_url_template: string;
  text_url: string;
}

export interface ServerPreviewJob {
  job_id: string;
  preview_type: string;
  page_count: number;
  reason: string;
  stale: boolean;
  verified_at: string;
  source_id: string;
  entry_id: string;
  record_count?: number;
  idle_timeout_seconds?: number;
  keep_alive_url?: string;
  files?: ServerPreviewFile[];
}

export const MAX_SFTP_PASSWORD_BYTES = 1023;
export const MAX_SFTP_KEY_BYTES = 8192;

export const RUNNING_SYNC_STATES = new Set(["connecting", "scanning", "downloading", "parsing", "publishing"]);

export const PHASE_LABELS: Record<string, string> = {
  connecting: "正在连接",
  scanning: "正在核对目录",
  downloading: "正在校验下载",
  parsing: "正在解析",
  publishing: "正在发布",
  idle: "就绪",
  failed: "失败",
  cancelled: "已取消",
};

export const CONNECTION_LABELS: Record<string, string> = {
  online: "已连接",
  offline: "离线",
  connecting: "连接中",
  auth_required: "需要认证",
  host_key_changed: "主机指纹变化",
  root_changed: "根目录身份变化",
};

export const AUTH_MODE_LABELS: Record<SourceAuthMode, string> = {
  ssh_agent: "SSH Agent",
  credential_password: "系统凭据 · 密码",
  credential_key: "系统凭据 · 私钥",
};

export const SNAPSHOT_LABELS: Record<string, string> = {
  none: "尚无快照",
  current: "快照最新",
  unknown: "离线 / 待核验",
  stale: "可能过期",
};

export const SOURCE_READONLY_MODULES: ReadonlyArray<{ key: string; label: string }> = [
  { key: "company_directories", label: "目录" },
  { key: "company_ledger", label: "账簿" },
  { key: "company_projects", label: "项目" },
  { key: "company_costs_v2", label: "成本 V2" },
  { key: "company_inventory", label: "进销存" },
  { key: "company_compare", label: "勾稽" },
];

export const SOURCE_BLOCKED_MODULES: ReadonlyArray<{ key: string; label: string }> = [
  { key: "bookkeeping", label: "做账" },
  { key: "tax", label: "税费" },
  { key: "workspace_search", label: "全局搜索" },
  { key: "export", label: "导出" },
  { key: "remote_write", label: "远程写入" },
];

export function isSourceRunning(source?: ServerSource | null): boolean {
  return !!source && RUNNING_SYNC_STATES.has(source.sync);
}

export function formatBytes(value: number): string {
  if (value < 1024) return `${value} B`;
  if (value < 1024 ** 2) return `${(value / 1024).toFixed(1)} KiB`;
  return `${(value / 1024 ** 2).toFixed(1)} MiB`;
}

export function isCredentialStoreSupported(
  capabilities: ServerSourceCapabilities | null,
  mode: SourceAuthMode,
): boolean {
  if (!capabilities || mode === "ssh_agent") return true;
  if (mode === "credential_password") return Boolean(capabilities.password);
  return Boolean(capabilities.private_key);
}

export function validateCredentialInput(mode: SourceAuthMode, rawSecret: string): string {
  if (mode === "ssh_agent") return "";
  if (!rawSecret || rawSecret.includes("\0")) {
    return "请填写有效的 SFTP 凭据（不能包含空字符）。";
  }
  const encoder = new TextEncoder();
  if (mode === "credential_password") {
    if (rawSecret.includes("\r") || rawSecret.includes("\n")) {
      return "密码不能包含换行符。";
    }
    if (encoder.encode(rawSecret).length > MAX_SFTP_PASSWORD_BYTES) {
      return `密码长度不能超过 ${MAX_SFTP_PASSWORD_BYTES} 字节。`;
    }
    return "";
  }
  const normalized = `${rawSecret.replace(/\r\n/g, "\n").replace(/^\n+|\n+$/g, "")}\n`;
  if (encoder.encode(normalized).length > MAX_SFTP_KEY_BYTES) {
    return `私钥长度不能超过 ${MAX_SFTP_KEY_BYTES} 字节。`;
  }
  const firstBreak = normalized.indexOf("\n");
  const header = firstBreak >= 0 ? normalized.slice(0, firstBreak) : "";
  const trimmedTail = normalized.replace(/\n+$/, "");
  const lastBreak = trimmedTail.lastIndexOf("\n");
  const footer = lastBreak >= 0 ? trimmedTail.slice(lastBreak + 1) : "";
  const labels = ["OPENSSH PRIVATE KEY", "RSA PRIVATE KEY", "EC PRIVATE KEY", "PRIVATE KEY"];
  const validPem = labels.some(
    (label) => header === `-----BEGIN ${label}-----` && footer === `-----END ${label}-----`,
  );
  if (!validPem) {
    return "请粘贴完整的 OpenSSH 或 PEM 私钥文本（含 BEGIN/END 头尾行；带口令私钥请改用 SSH Agent）。";
  }
  return "";
}

export async function fetchSourceById(sourceId: string): Promise<ServerSource> {
  const result = await request<{ source: ServerSource }>(`/api/v1/sources/${encodeURIComponent(sourceId)}`);
  return result.source;
}

export interface SourceSettingsPatch {
  revision: number;
  cache_budget: number;
  binding: {
    company_id: string;
    role: string;
    scope_parent_id?: string;
    binding_revision?: number;
  } | null;
}

export async function saveSourceSettingsWithPreview(
  sourceId: string,
  payload: SourceSettingsPatch,
): Promise<ServerSource> {
  const url = `/api/v1/sources/${encodeURIComponent(sourceId)}`;
  // Two-step CAS per BE-P3-02: preview binding/budget plan first, then confirm with preview_hash.
  const plan = await request<{ preview_hash: string }>(`${url}/settings/preview`, {
    method: "POST",
    body: payload,
  });
  const result = await request<{ source: ServerSource }>(url, {
    method: "PATCH",
    body: {
      ...payload,
      preview_hash: plan.preview_hash,
      confirm: true,
    },
  });
  return result.source;
}

export async function saveSourceCredential(
  sourceId: string,
  revision: number,
  authMode: SourceAuthMode,
  secret?: string,
): Promise<ServerSource> {
  const body =
    authMode === "ssh_agent"
      ? { revision, auth_mode: authMode }
      : { revision, auth_mode: authMode, secret };
  const result = await request<{ source: ServerSource }>(
    `/api/v1/sources/${encodeURIComponent(sourceId)}/credential`,
    {
      method: "PUT",
      body,
    },
  );
  return result.source;
}

export async function revokeSourceCredential(sourceId: string, revision: number): Promise<ServerSource> {
  const result = await request<{ source: ServerSource }>(
    `/api/v1/sources/${encodeURIComponent(sourceId)}/credential?revision=${encodeURIComponent(String(revision))}`,
    {
      method: "DELETE",
    },
  );
  return result.source;
}

export const useSourcesStore = defineStore("sources", () => {
  const sources = ref<ServerSource[]>([]);
  const capabilities = ref<ServerSourceCapabilities | null>(null);
  const mountedShares = ref<MountedShare[]>([]);
  const selectedId = ref("");
  const loadError = ref("");
  const loading = ref(false);
  const sharesLoading = ref(false);
  // Incremented when any source finishes a scan/summary/download/config update so open workspace tabs reload.
  const revisionTick = ref(0);

  const selected = computed(() => sources.value.find((item) => item.id === selectedId.value) ?? null);

  function byId(id: string): ServerSource | null {
    return sources.value.find((item) => item.id === id) ?? null;
  }

  function upsert(value: ServerSource): void {
    const index = sources.value.findIndex((item) => item.id === value.id);
    if (index < 0) sources.value.push(value);
    else sources.value[index] = value;
  }

  function remove(id: string): void {
    sources.value = sources.value.filter((item) => item.id !== id);
    if (selectedId.value === id) selectedId.value = sources.value[0]?.id ?? "";
    revisionTick.value += 1;
  }

  function notifyUpdated(): void {
    revisionTick.value += 1;
  }

  async function load(): Promise<ServerSource[]> {
    loading.value = true;
    loadError.value = "";
    try {
      const data = await request<{
        sources: ServerSource[];
        capabilities?: ServerSourceCapabilities;
        error?: string;
      }>("/api/v1/sources");
      sources.value = data.sources ?? [];
      if (data.capabilities) capabilities.value = data.capabilities;
      if (data.error) loadError.value = data.error;
      if (selectedId.value && !sources.value.some((item) => item.id === selectedId.value)) {
        selectedId.value = sources.value[0]?.id ?? "";
      } else if (!selectedId.value && sources.value[0]) {
        selectedId.value = sources.value[0].id;
      }
      return sources.value;
    } catch (cause) {
      loadError.value = errorText(cause);
      return sources.value;
    } finally {
      loading.value = false;
    }
  }

  async function loadMountedShares(): Promise<MountedShare[]> {
    sharesLoading.value = true;
    try {
      const data = await request<{ shares?: MountedShare[] }>("/api/v1/sources/mounted-shares");
      mountedShares.value = data.shares ?? [];
      return mountedShares.value;
    } catch {
      mountedShares.value = [];
      return [];
    } finally {
      sharesLoading.value = false;
    }
  }

  return {
    sources,
    capabilities,
    mountedShares,
    selectedId,
    selected,
    loadError,
    loading,
    sharesLoading,
    revisionTick,
    byId,
    upsert,
    remove,
    notifyUpdated,
    load,
    loadMountedShares,
  };
});
