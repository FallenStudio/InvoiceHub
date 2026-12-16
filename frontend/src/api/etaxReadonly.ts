// Same-origin local JSON client for BE-P4-06 / AUTO-04 e-tax readonly staging,
// pre-filing comparison, and confirmed writeback. Never echoes submitted payload
// text in errors and never coerces JS numbers into decimal strings.
import { ApiError, request } from "./client";

export const ETAX_TAX_LABELS = {
  vat: "增值税",
  city: "城市维护建设税",
  education: "教育费附加",
  local_education: "地方教育附加",
  stamp: "印花税",
  income: "企业所得税",
} as const;

export type EtaxTaxType = keyof typeof ETAX_TAX_LABELS;
export const ETAX_TAX_TYPES = Object.keys(ETAX_TAX_LABELS) as EtaxTaxType[];

export const ETAX_SNAPSHOT_LABELS = {
  taxpayer_profile: "纳税人档案与优惠资格",
  issued_overview: "蓝红已开概览与导出",
  abnormal_invoices: "异常凭证红灯清单",
  deduction_overview: "用票勾选与用途确认",
  prefiling_form: "申报表预填栏次",
  postfiling_receipts: "申报回执与社保明细",
  credit_quota: "可用发票授信额度",
} as const;

export type EtaxSnapshotKind = keyof typeof ETAX_SNAPSHOT_LABELS;
export const ETAX_SNAPSHOT_KINDS = Object.keys(ETAX_SNAPSHOT_LABELS) as EtaxSnapshotKind[];

export const ETAX_PREFILING_FIELD_LABELS: Record<string, string> = {
  output_sales: "销项销售额（不含税）",
  output_tax: "销项税额",
  input_amount: "进项金额（不含税）",
  input_tax: "进项税额",
  deductible_tax: "有效抵扣税额",
  transfer_out: "进项税额转出",
  opening_credit: "期初留抵税额",
  closing_credit: "期末留抵税额",
  payable: "应纳税额",
};

export const ETAX_PREFILING_FIELD_ORDER = [
  "output_sales",
  "output_tax",
  "input_amount",
  "input_tax",
  "deductible_tax",
  "transfer_out",
  "opening_credit",
  "closing_credit",
  "payable",
] as const;

export interface EtaxGuardrails {
  matrix: {
    green: Record<string, string>;
    yellow: string[];
    red: string[];
  };
  blacklist: string[];
  forbidden: string[];
}

export interface EtaxTodo {
  item: string;
  period: string | null;
  deadline: string | null;
}

export interface EtaxProfile {
  period: string;
  taxpayer_type: "general" | "small_scale" | null;
  tax_types: string[] | null;
  qualifications: string[] | null;
  credit_grade: string | null;
  filing_window: string | null;
  todos: EtaxTodo[] | null;
}

export interface EtaxExport {
  format: "xlsx" | "xls" | "xml" | "pdf" | "zip";
  sha256: string;
  rows: string | null;
}

export interface EtaxTotals {
  amount?: string | null;
  tax: string | null;
  count: string | null;
}

export interface EtaxIssued {
  period: string;
  blue: EtaxTotals;
  red: EtaxTotals;
  exports: EtaxExport[];
}

export interface EtaxDeduction {
  period: string;
  selectable: EtaxTotals;
  confirmed: EtaxTotals;
  exports: EtaxExport[];
}

export interface EtaxAbnormalFlag {
  period: string;
  invoice_number: string;
  invoice_date: string;
  seller_hash: string;
  amount: string | null;
  tax: string | null;
  reason: string;
  resolved?: boolean;
}

export interface EtaxPrefilingForm {
  period: string;
  tax_type: EtaxTaxType;
  output_tax: string | null;
  input_tax: string | null;
  deductible_tax: string | null;
  transfer_out: string | null;
  opening_credit: string | null;
  closing_credit: string | null;
  payable: string | null;
  output_sales?: string | null;
  input_amount?: string | null;
}

export interface EtaxCreditQuota {
  period: string;
  available: string | null;
  total: string | null;
}

export interface EtaxInsuranceSide {
  due: string | null;
  count?: string | null;
  wage?: string | null;
  base?: string | null;
  rate?: string | null;
}

export interface EtaxInsuranceRow {
  insurance: string;
  unit: EtaxInsuranceSide;
  personal: EtaxInsuranceSide;
  total?: string | null;
}

export interface EtaxTaxReceipt {
  declared?: string | null;
  paid?: string | null;
  refunded?: string | null;
  receipt_id: string;
}

export interface EtaxPostfilingReceipts {
  period: string;
  taxes: Partial<Record<EtaxTaxType, EtaxTaxReceipt>>;
  social?: EtaxInsuranceRow[] | null;
  financial_receipts?: string[];
  income_certificates?: string[];
}

export interface EtaxSnapshots {
  taxpayer_profile?: EtaxProfile;
  issued_overview?: EtaxIssued;
  abnormal_invoices?: EtaxAbnormalFlag[];
  deduction_overview?: EtaxDeduction;
  prefiling_form?: EtaxPrefilingForm;
  postfiling_receipts?: EtaxPostfilingReceipts;
  credit_quota?: EtaxCreditQuota;
}

export interface EtaxState {
  version: number;
  revision: number;
  subject_fingerprint: string | null;
  snapshots: EtaxSnapshots;
  applied_previews: string[];
}

export interface EtaxFieldDiff {
  prefiling_value: string | null;
  book_value: string | null;
  diff: string | null;
  matched: boolean | null;
  status: "matched" | "different" | "needs_review";
}

export interface EtaxAbnormalMatch {
  invoice_number: string;
  period: string;
  reason: string;
  cost_match: boolean;
  deduction_match: boolean;
}

export interface EtaxBlocker {
  code: string;
  message: string;
}

export interface EtaxWarning {
  code?: string;
  direction?: string;
  message?: string;
}

export interface EtaxKnowledgeRef {
  doc_key: string;
  title: string;
  authority_level: string;
  effective_status: string;
}

export interface EtaxPrefilingResult {
  period: string;
  tax_type: EtaxTaxType;
  fields: Record<string, EtaxFieldDiff>;
  draft: Record<string, unknown> | null;
  draft_status: string;
  deduction_blocked: boolean;
  risk_level: string;
  flags: EtaxAbnormalMatch[];
  blockers: EtaxBlocker[];
  warnings: EtaxWarning[];
  references: EtaxKnowledgeRef[];
  cache_hint: string;
  notice: string;
}

export interface EtaxWritebackChange {
  path: string[];
  before: unknown;
  after: unknown;
}

export interface EtaxWritebackPreview {
  tax_revision: number;
  declaration_revision: string;
  changes: EtaxWritebackChange[];
  receipt: string;
  preview_hash: string;
}

export interface EtaxWritebackConfirmResult {
  receipt: string;
  tax_revision: number;
  declaration_revision: string;
}

const SHA256_RE = /^[0-9a-f]{64}$/;
const MONTH_RE = /^\d{4}-(0[1-9]|1[0-2])$/;
const SIGNED_RE = /^-?\d{1,16}(\.\d{1,2})?$/;
const MONEY_RE = /^\d{1,16}(\.\d{1,2})?$/;
const MAX_JSON_BYTES = 2 * 1024 * 1024;

export function isSha256Hex(value: string): boolean {
  return SHA256_RE.test(value);
}

export function isValidMonth(value: string): boolean {
  return MONTH_RE.test(value);
}

export function isValidSignedDecimal(value: string): boolean {
  return SIGNED_RE.test(value);
}

export function isValidMoneyDecimal(value: string): boolean {
  return MONEY_RE.test(value);
}

export function shortHash(value: string | null | undefined, head = 12, tail = 8): string {
  if (!value) return "—";
  if (value.length <= head + tail + 1) return value;
  return `${value.slice(0, head)}…${value.slice(-tail)}`;
}

// Map backend error codes without ever echoing submitted evidence or payload values.
const ETAX_ERROR_MESSAGES: Record<string, string> = {
  ETAX_IDENTITY_SWITCHED: "检测到电税主体身份已切换，已立即熔断当前操作。请重新核对主体指纹后再继续。",
  ETAX_SUBJECT_FINGERPRINT_MISMATCH: "提交的主体指纹与本公司已绑定指纹不一致（或尚未绑定），已拒绝写入与核对以防跨公司串数。",
  ETAX_RECOVERY_REQUIRED: "检测到上次电税回写中断残留（做账草稿/.电税回写中.json 或 .电税原税费记录.bak），已锁定全部写入。请先人工核对前后哈希、税费记录与申报数据后再处理残留文件。",
  ETAX_FORBIDDEN: "请求命中电税只读安全护栏（凭据禁读区、红区模块或动作黑名单词），已被后端拒绝且未记录载荷。",
  ETAX_ALREADY_APPLIED: "当前申报回执已成功回写本地记录，拒绝重复应用。",
  ETAX_FORM_MISSING: "当前暂存快照中缺少所选属期的申报表预填栏次（prefiling_form），请先暂存该月份预填快照。",
  ETAX_RECEIPTS_MISSING: "当前暂存快照中缺少申报后回执（postfiling_receipts），请先暂存后再预演回写。",
  ETAX_NO_CHANGES: "当前暂存回执与本地税费记录、申报数据相比无新增变更，无需回写。",
  ETAX_INCOMPLETE_SOCIAL: "社保明细中存在缺少单位或个人应缴费额的行，已阻止回写，请补齐完整金额后再预演。",
  ETAX_SOURCE_TOO_LONG: "合并后的税费来源说明超过 200 字长度限制，请先核对既有税费记录。",
  ETAX_SOURCE_UNAVAILABLE: "当前公司绑定了只读服务器来源或本地目录不可用，仅本地公司支持电税只读暂存与回写。",
  ETAX_STATE_UNREADABLE: "本地电税暂存或目标状态文件不可读或已损坏（原文件已保留，未被覆盖），请人工核对文件完整性。",
  ETAX_SIZE_LIMIT: "提交或落盘状态文件超过 2 MiB 安全上限，已拒绝写入。",
  ETAX_CONFLICT: "本地版本、目录内容或预览哈希已变化（409 冲突），旧预演已失效，请重新读取最新状态后核对。",
  ETAX_INVALID: "请求参数或快照格式不符合严格契约（须为十进制文本、合法月份与允许字段），请核对输入。",
  ETAX_INVALID_BODY: "JSON 请求体格式无效、含重复键或超过 2 MiB 上限，已被拒绝。",
  ETAX_JSON_REQUIRED: "写接口仅接受 application/json 请求体。",
  ETAX_ORIGIN: "跨源请求已被同源保护拒绝。",
};

export function etaxErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code && ETAX_ERROR_MESSAGES[error.code]) return ETAX_ERROR_MESSAGES[error.code]!;
    if (error.status === 0) return "请求超时或无法连接本机服务，写入结果未知。请通过只读查询确认本地状态，切勿盲目重试。";
    return `电税请求未完成（HTTP ${error.status}${error.code ? ` · ${error.code}` : ""}），请核对本地状态。`;
  }
  if (error instanceof Error && error.message) return error.message;
  return "电税请求未完成，请核对本地状态。";
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

// Detect duplicate object keys in raw JSON text before JSON.parse silently drops earlier keys.
export function hasDuplicateJsonKeys(source: string): boolean {
  let i = 0;
  const n = source.length;
  const skipWs = () => {
    while (i < n && /\s/.test(source[i]!)) i++;
  };
  const readString = (): string => {
    const start = i;
    i++; // opening quote
    while (i < n) {
      const ch = source[i]!;
      if (ch === "\\") { i += 2; continue; }
      if (ch === '"') {
        i++;
        return JSON.parse(source.slice(start, i)) as string;
      }
      i++;
    }
    throw new Error("invalid string");
  };
  const parseValue = (): boolean => {
    skipWs();
    if (i >= n) return false;
    const ch = source[i]!;
    if (ch === "{") {
      i++;
      const keys = new Set<string>();
      skipWs();
      if (source[i] === "}") { i++; return false; }
      while (i < n) {
        skipWs();
        if (source[i] !== '"') throw new Error("expected key");
        const key = readString();
        if (keys.has(key)) return true;
        keys.add(key);
        skipWs();
        if (source[i] !== ":") throw new Error("expected colon");
        i++;
        if (parseValue()) return true;
        skipWs();
        if (source[i] === ",") { i++; continue; }
        if (source[i] === "}") { i++; return false; }
        throw new Error("expected comma or }");
      }
    } else if (ch === "[") {
      i++;
      skipWs();
      if (source[i] === "]") { i++; return false; }
      while (i < n) {
        if (parseValue()) return true;
        skipWs();
        if (source[i] === ",") { i++; continue; }
        if (source[i] === "]") { i++; return false; }
        throw new Error("expected comma or ]");
      }
    } else if (ch === '"') {
      readString();
      return false;
    } else {
      while (i < n && !/[,}\]\s]/.test(source[i]!)) i++;
      return false;
    }
    return false;
  };
  try {
    return parseValue();
  } catch {
    return false;
  }
}

function containsRawNumber(value: unknown, depth = 0): boolean {
  if (depth > 16) return false;
  if (typeof value === "number") return true;
  if (Array.isArray(value)) return value.some((item) => containsRawNumber(item, depth + 1));
  if (isRecord(value)) return Object.values(value).some((item) => containsRawNumber(item, depth + 1));
  return false;
}

export interface ParsedOfflineSnapshots {
  snapshots: EtaxSnapshots;
  kinds: EtaxSnapshotKind[];
}

// Parse local offline read-only JSON snapshots strictly: accept either a plain snapshots
// object or { snapshots: {...} }, reject duplicate keys, JS numbers, unknown kinds, or >2 MiB.
export function parseOfflineSnapshotsJson(rawText: string): ParsedOfflineSnapshots {
  const trimmed = rawText.trim();
  if (!trimmed) throw new Error("请先粘贴离线只读快照 JSON 或选择本地 JSON 文件。");
  if (new TextEncoder().encode(trimmed).byteLength > MAX_JSON_BYTES) {
    throw new Error("离线 JSON 体积超过 2 MiB 上限，请拆分后导入。");
  }
  if (hasDuplicateJsonKeys(trimmed)) {
    throw new Error("离线 JSON 存在重复键，已拒绝解析。");
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(trimmed);
  } catch {
    throw new Error("离线 JSON 语法无效，请检查括号与引号。");
  }
  if (!isRecord(parsed)) throw new Error("离线 JSON 顶层必须是对象。");
  let source = parsed;
  if ("snapshots" in parsed) {
    const extraKeys = Object.keys(parsed).filter((k) => k !== "snapshots");
    if (extraKeys.length > 0) {
      throw new Error("包装对象仅允许包含 snapshots 键，不允许附带其他控制或凭据字段。");
    }
    if (!isRecord(parsed.snapshots)) throw new Error("snapshots 必须是对象。");
    source = parsed.snapshots;
  }
  const keys = Object.keys(source);
  if (!keys.length) throw new Error("快照对象为空，请至少包含一类只读快照。");
  const allowed = new Set<string>(ETAX_SNAPSHOT_KINDS);
  const unknown = keys.filter((k) => !allowed.has(k));
  if (unknown.length > 0) {
    throw new Error(`包含不受支持的快照类别（允许的 7 类之外），已拒绝提交。`);
  }
  for (const key of keys) {
    if (source[key] === null || source[key] === undefined) {
      throw new Error("不允许以 null 覆盖快照类别；仅传入需更新的非空快照。");
    }
  }
  if (containsRawNumber(source)) {
    throw new Error("快照中的所有金额、税额、数量与费率字段均须使用十进制文本字符串，不得传 JSON 数字。");
  }
  return {
    snapshots: source as EtaxSnapshots,
    kinds: keys as EtaxSnapshotKind[],
  };
}

export function describeWritebackPath(path: string[]): string {
  if (!path.length) return "未知字段";
  const [file, ...rest] = path;
  if (file === "税费记录.json" && rest.length >= 3) {
    const [period, kind, field] = rest;
    const taxLabel = ETAX_TAX_LABELS[kind as EtaxTaxType] ?? kind;
    const fieldLabel = field === "declared" ? "已申报税额" : field === "paid" ? "已缴税额" : field === "source" ? "来源依据" : field;
    return `税费记录 · ${period} · ${taxLabel} · ${fieldLabel}`;
  }
  if (file === "申报数据.json" && rest[0] === "社保明细" && rest[1]) {
    return `申报数据 · 社保明细 · ${rest[1]}`;
  }
  return path.join(" / ");
}

function validateState(value: unknown, requireApplied = false): EtaxState {
  if (!isRecord(value)) throw new Error("电税状态响应不完整，请只读重查本地状态。");
  const version = value.version;
  const revision = value.revision;
  const fp = value.subject_fingerprint;
  const snapshots = value.snapshots;
  const applied = value.applied_previews;
  if (
    version !== 1 ||
    typeof revision !== "number" ||
    !Number.isInteger(revision) ||
    revision < 0 ||
    (fp !== null && (typeof fp !== "string" || !isSha256Hex(fp))) ||
    !isRecord(snapshots) ||
    (requireApplied && !Array.isArray(applied))
  ) {
    throw new Error("电税状态响应不完整，请只读重查本地状态。");
  }
  return {
    version,
    revision,
    subject_fingerprint: fp,
    snapshots: snapshots as EtaxSnapshots,
    applied_previews: Array.isArray(applied) ? applied.filter((v): v is string => typeof v === "string") : [],
  };
}

function validatePrefiling(value: unknown): EtaxPrefilingResult {
  if (!isRecord(value) || typeof value.period !== "string" || !isRecord(value.fields) || !Array.isArray(value.flags) || !Array.isArray(value.blockers)) {
    throw new Error("申报前分差响应不完整，请重新执行核对。");
  }
  return value as unknown as EtaxPrefilingResult;
}

function validatePreview(value: unknown): EtaxWritebackPreview {
  if (
    !isRecord(value) ||
    typeof value.preview_hash !== "string" ||
    !isSha256Hex(value.preview_hash) ||
    typeof value.receipt !== "string" ||
    !isSha256Hex(value.receipt) ||
    typeof value.tax_revision !== "number" ||
    !Number.isInteger(value.tax_revision) ||
    typeof value.declaration_revision !== "string" ||
    !isSha256Hex(value.declaration_revision) ||
    !Array.isArray(value.changes)
  ) {
    throw new Error("回写预演响应不完整，禁止据此确认，请重新预演。");
  }
  return value as unknown as EtaxWritebackPreview;
}

function validateConfirm(value: unknown): EtaxWritebackConfirmResult {
  if (
    !isRecord(value) ||
    typeof value.receipt !== "string" ||
    !isSha256Hex(value.receipt) ||
    typeof value.tax_revision !== "number" ||
    !Number.isInteger(value.tax_revision) ||
    typeof value.declaration_revision !== "string" ||
    !isSha256Hex(value.declaration_revision)
  ) {
    throw new Error("回写确认响应不完整，写入结果未知，请通过只读查询确认本地状态。");
  }
  return value as unknown as EtaxWritebackConfirmResult;
}

export async function fetchEtaxGuardrails(): Promise<EtaxGuardrails | null> {
  try {
    const payload = await request<{ ok?: boolean } & Partial<EtaxGuardrails>>("/api/v1/etax/guardrails");
    if (
      payload &&
      isRecord(payload.matrix) &&
      isRecord(payload.matrix.green) &&
      Array.isArray(payload.matrix.yellow) &&
      Array.isArray(payload.matrix.red) &&
      Array.isArray(payload.blacklist) &&
      Array.isArray(payload.forbidden)
    ) {
      return {
        matrix: payload.matrix,
        blacklist: payload.blacklist,
        forbidden: payload.forbidden,
      };
    }
    return null;
  } catch {
    return null;
  }
}

export function etaxApi(companyId: string) {
  const base = `/api/v1/companies/${encodeURIComponent(companyId)}/etax`;
  return {
    async state(): Promise<EtaxState> {
      return validateState(await request<unknown>(`${base}/state`), true);
    },
    async bindSubject(body: {
      subject_fingerprint: string;
      revision: number;
      confirm: true;
      identity_switched?: boolean;
    }): Promise<EtaxState> {
      const payload = body.identity_switched ? body : {
        subject_fingerprint: body.subject_fingerprint,
        revision: body.revision,
        confirm: body.confirm,
      };
      return validateState(await request<unknown>(`${base}/subject/bind`, { method: "POST", body: payload }), false);
    },
    async stageSnapshots(body: {
      subject_fingerprint: string;
      revision: number;
      snapshots: EtaxSnapshots;
      identity_switched?: boolean;
    }): Promise<EtaxState> {
      const payload = body.identity_switched ? body : {
        subject_fingerprint: body.subject_fingerprint,
        revision: body.revision,
        snapshots: body.snapshots,
      };
      return validateState(await request<unknown>(`${base}/snapshots`, { method: "POST", body: payload }), false);
    },
    async reconcilePrefiling(body: {
      subject_fingerprint: string;
      period: string;
      identity_switched?: boolean;
    }): Promise<EtaxPrefilingResult> {
      const payload = body.identity_switched ? body : {
        subject_fingerprint: body.subject_fingerprint,
        period: body.period,
      };
      return validatePrefiling(await request<unknown>(`${base}/reconcile/prefiling`, { method: "POST", body: payload }));
    },
    async previewWriteback(body: {
      subject_fingerprint: string;
      identity_switched?: boolean;
    }): Promise<EtaxWritebackPreview> {
      const payload = body.identity_switched ? body : {
        subject_fingerprint: body.subject_fingerprint,
      };
      return validatePreview(await request<unknown>(`${base}/writeback/preview`, { method: "POST", body: payload }));
    },
    async confirmWriteback(body: {
      subject_fingerprint: string;
      preview_hash: string;
      tax_revision: number;
      declaration_revision: string;
      confirm: true;
      identity_switched?: boolean;
    }): Promise<EtaxWritebackConfirmResult> {
      const payload = body.identity_switched ? body : {
        subject_fingerprint: body.subject_fingerprint,
        preview_hash: body.preview_hash,
        tax_revision: body.tax_revision,
        declaration_revision: body.declaration_revision,
        confirm: body.confirm,
      };
      return validateConfirm(await request<unknown>(`${base}/writeback/confirm`, { method: "POST", body: payload }));
    },
  };
}

export type EtaxApi = ReturnType<typeof etaxApi>;
