import type { CompareFocus, RecordIds } from "../compareFocus";
// Subsets of /api/v1 payloads consumed by the workspace shell. Field names follow
// AppState.health() and AppState.settings(); extend here before using a new field.
export interface HealthPayload {
  ok: boolean;
  status?: string;
  product_version: string;
  platform: string;
  background_status: string;
  watch_dir: string;
  target_id: string;
}

export interface NotificationItem {
  id: number;
  category: string;
  title: string;
  message: string;
  payload: Record<string, unknown>;
  read: boolean;
  created_at: string;
}

export interface NotificationsPayload {
  ok: boolean;
  items: NotificationItem[];
  unread_count: number;
}

export interface WatchDirValidationPayload {
  ok?: boolean;
  watch_dir?: string;
  exists?: boolean;
  is_dir?: boolean;
  readable?: boolean;
  supported_count?: number;
  archive_count?: number;
  has_supported_files?: boolean;
  can_monitor?: boolean;
  summary?: string;
  message?: string;
}

export interface BridgeStatusPayload {
  ok?: boolean;
  configured?: boolean;
  running?: boolean;
  ready?: boolean;
  observer_active?: boolean;
  pid?: number;
  lock_exists?: boolean;
  lock_path?: string;
  stop_file_exists?: boolean;
  stop_file_path?: string;
  watch_dir?: string;
  workspace_dir?: string;
  state_dir?: string;
  log_path?: string;
  stdout_path?: string;
  stderr_path?: string;
  processed_path?: string;
  manual_overrides_path?: string;
  sync_interval_seconds?: number;
  last_sync_at?: string;
  last_event_at?: string;
  last_heartbeat_at?: string;
  last_trigger?: string;
  reason?: string;
}

export interface PreferencesData {
  cost_row_limit: number;
  long_path_display: "truncate-hover-scroll" | "wrap";
  document_export_existing_strategy: "prompt" | "copy" | "open";
  system_shutdown_behavior: "ask" | "keep_monitor" | "stop_monitor";
  startup_surface: "browser" | "desktop";
  auto_check_updates: boolean;
  allow_print_popups: boolean;
  ocr_candidate_dir: string;
}

export interface PreferencesAllowed {
  cost_row_limit?: number[];
  long_path_display?: string[];
  document_export_existing_strategy?: string[];
  system_shutdown_behavior?: string[];
  startup_surface?: string[];
  desktop_available?: boolean;
  allow_print_popups?: boolean[];
}

export interface PreferencesPayload {
  ok?: boolean;
  preferences?: Partial<PreferencesData>;
  preferences_path?: string;
  allowed?: PreferencesAllowed;
}

export interface SettingsPayload {
  ok: boolean;
  host?: string;
  port?: number;
  config_path?: string;
  mode?: { key?: string; label?: string };
  bridge?: BridgeStatusPayload;
  watch_dir: string;
  outbound_invoice_dir?: string;
  active_target_id: string;
  active_target_paths?: {
    id?: string;
    watch_dir?: string;
    workspace_dir?: string;
    state_dir?: string;
    localappdata_dir?: string;
  };
  active_summary?: {
    source_path?: string;
    summary_path?: string;
    summary_xlsx_path?: string;
    source_exists?: boolean;
    summary_xlsx_exists?: boolean;
  };
  active_cost_analysis?: {
    output_detail_csv_path?: string;
    output_summary_xlsx_path?: string;
    reference_status_path?: string;
    output_detail_csv_exists?: boolean;
    output_summary_xlsx_exists?: boolean;
    reference_status_exists?: boolean;
  };
  recent_watch_dirs?: string[];
  recent_outbound_invoice_dirs?: string[];
  preferences?: Partial<PreferencesData>;
  preferences_path?: string;
  path_validation?: WatchDirValidationPayload;
  release_capabilities?: Record<string, boolean>;
  diagnostics?: {
    runtime_dir?: string;
    db_path?: string;
    server_state_path?: string;
    localappdata_dir?: string;
    preferences_path?: string;
  };
  message?: string;
}

export interface AboutUpdatePayload {
  ok?: boolean;
  status: string;
  latest_version?: string;
  published_at?: string;
  message?: string;
  error_code?: string;
  release_notes_url?: string;
  can_auto_install?: boolean;
  can_direct_download?: boolean;
  artifact?: {
    url?: string;
    size_bytes?: number;
    sha256?: string;
    package_id?: string;
  } | null;
  sparkle_artifact?: Record<string, unknown> | null;
}

export type AboutLinkKey = "github" | "changelog" | "releases" | "download" | "developer" | "website_online" | "sponsor" | "privacy" | "notices";

export interface AboutCompanionPayload {
  days: number;
  first_opened_date?: string;
}

export interface AboutPayload {
  ok: boolean;
  product?: {
    name?: string;
    display_name?: string;
    version?: string;
  };
  package?: {
    id?: string;
    platform?: string;
    architecture?: string;
    type?: string;
    manifest_status?: string;
  };
  build?: {
    id?: string;
    source_commit?: string;
    built_at?: string;
    api_contract_version?: string;
  };
  developer?: {
    name?: string;
    url?: string;
  };
  companion?: AboutCompanionPayload | null;
  links?: {
    website?: string;
    website_online?: string;
    sponsor?: string;
    developer?: string;
    github?: string;
    release_notes?: string;
    privacy?: string;
    notices?: string;
  };
  update?: AboutUpdatePayload;
}

export interface AboutReleaseNotesPayload {
  ok: boolean;
  version: string;
  tag: string;
  title: string;
  subtitle: string;
  highlights: Array<{ category: string; items: string[] }>;
}

export interface AboutPrivacyPayload {
  ok: boolean;
  title: string;
  updated_at: string;
  summary: string;
  sections: Array<{ heading: string; body: string }>;
}

export interface AboutPublicDataSourceItem {
  name: string;
  source: string;
  authority: string;
  role: string;
}

export interface AboutLearningDisclaimer {
  title: string;
  summary: string;
  points: string[];
}

export interface AboutAcknowledgementsPayload {
  ok: boolean;
  product_version: string;
  release_tag: string;
  project_license: string;
  stack_summary: string;
  data_sovereignty_notice: string;
  groups: Array<{
    category: string;
    items: Array<{ name: string; version: string; license: string; role: string }>;
  }>;
  public_data_sources?: AboutPublicDataSourceItem[];
  learning_disclaimer?: AboutLearningDisclaimer;
}

export interface RenameInvoiceFilesPayload {
  ok?: boolean;
  renamed?: number;
  unchanged?: number;
  skipped?: number;
  skipped_by_reason?: Record<string, number>;
  message?: string;
}

export interface DocumentDirValidationPayload {
  ok?: boolean;
  path?: string;
  exists?: boolean;
  is_dir?: boolean;
  readable?: boolean;
  supported_count?: number | null;
  can_use?: boolean;
  summary?: string;
  message?: string;
}

export interface DocumentDefaults {
  inbound: Record<string, string>;
  outbound: Record<string, string>;
}

export interface DocumentIndexStatus {
  job_id?: string;
  running?: boolean;
  state?: "idle" | "starting" | "running" | "ready" | "cancelled" | "interrupted" | "failed" | string;
  phase?: string;
  processed?: number;
  total?: number;
  reused?: number;
  errors?: number;
  revision?: number;
  message?: string;
  error_files?: { file_name: string; message: string }[];
}

export interface DocumentInvoiceChoice {
  invoice_number: string;
  invoice_date?: string;
  seller?: string;
  label?: string;
  blocked?: boolean;
}

export interface DocumentsStatePayload {
  ok?: boolean;
  watch_dir?: string;
  target_id?: string;
  selection_only?: boolean;
  outbound_invoice_dir?: string;
  outbound_dir_validation?: DocumentDirValidationPayload;
  recent_outbound_invoice_dirs?: string[];
  defaults?: Partial<DocumentDefaults>;
  inbound_invoices?: DocumentInvoiceChoice[];
  outbound_invoices?: DocumentInvoiceChoice[];
  index?: DocumentIndexStatus;
  message?: string;
}

export interface AppIconItem {
  id: string;
  name: string;
  description?: string;
  builtin?: boolean;
  preview_url: string;
  favicon_url: string;
}

export interface AppIconsPayload {
  ok?: boolean;
  icon: string;
  default_icon?: string;
  icons: AppIconItem[];
  updated?: boolean;
}

export interface OcrSettingsPayload {
  ok?: boolean;
  provider_mode?: string;
  endpoint_url?: string;
  default_paddle_api_url?: string;
  timeout_seconds?: number;
  token_configured?: boolean;
  cloud_consent_acknowledged?: boolean;
  enabled_companies?: string[];
  ready?: boolean;
  status?: string;
  local_ocr_supported?: boolean;
  message?: string;
}

export interface OcrServiceStatusPayload {
  ok?: boolean;
  running?: boolean;
  status?: string;
  provider_mode?: string;
  token_configured?: boolean;
  message?: string;
}

export interface DiagnosticSummaryPayload {
  ok?: boolean;
  generated_at?: string;
  target_id?: string;
  localhost_url?: string;
  text?: string;
  release_warning?: string;
}

export interface DiagnosticHealthCheck {
  key?: string;
  label?: string;
  ok?: boolean;
  severity?: string;
  summary?: string;
  path?: string;
}

export interface DiagnosticConfigHealthPayload {
  ok?: boolean;
  overall?: string;
  checks?: DiagnosticHealthCheck[];
  counts?: { ok?: number; info?: number; warning?: number; danger?: number };
  release_warning?: string;
}

export interface SupportPackagePayload {
  ok?: boolean;
  package_path?: string;
  package_name?: string;
  package?: { path?: string; size_bytes?: number };
  manifest?: {
    contains_source_invoices?: boolean;
    contains_projection_files?: boolean;
  };
}

// ---- Company registry and per-company read-only views (WS-07, /api/v1/companies*) ----------

export type TaxpayerType = "general" | "small_scale";
export type SubdirStatus = "present" | "missing" | "not_directory" | "outside_root" | "unreadable" | "root_unavailable";
export type FolderRole =
  | "cost_invoice_dir"
  | "issued_invoice_dir"
  | "expense_reimbursement_dir"
  | "bank_flow_dir"
  | "input_deduction_dir"
  | "payroll_social_dir"
  | "general";
export type FolderLocation = "inside_root" | "external";

export interface FolderRoleMeta {
  key: FolderRole;
  label: string;
  short_tag: string;
  description: string;
}

export interface TaxpayerPeriod {
  effective_from: string;
  taxpayer_type: TaxpayerType;
}

export interface CompanySubdir {
  key: string;
  label: string;
  default_label?: string;
  relative_path: string;
  path: string;
  status: SubdirStatus;
  kind?: "standard" | "custom";
  role?: FolderRole;
  role_label?: string;
  location?: FolderLocation;
  hidden?: boolean;
  can_promote_to_role?: boolean;
  source_kind?: "local" | "server_source";
}

export interface Company {
  id: string;
  name: string;
  root_dir: string;
  root_path: string;
  root_status: "present" | "missing" | "not_directory" | "outside_root" | "unreadable";
  subdirs: CompanySubdir[];
  missing_subdir_count: number;
  hidden_subdir_count?: number;
  taxpayer_periods: TaxpayerPeriod[];
  current_taxpayer_type: TaxpayerType | null;
  current_taxpayer_label: string;
  // Optional tax-profile dimensions used by the local "my company" policy match.
  region_code?: string;
  accounting_standard?: string;
  accounting_standard_label?: string;
  industry?: string;
  monitored: boolean;
  monitored_subdir_key: string | null;
  bound_source_roles?: string[];
}

export interface CompanyListPayload {
  ok: boolean;
  standard_subdirs?: { key: string; label: string }[];
  folder_roles?: FolderRoleMeta[];
  revision: number;
  companies: Company[];
  monitored_company_id: string | null;
  target_id: string;
  watch_dir: string;
}

export interface DiscoveredFolderCandidate {
  relative_path: string;
  label: string;
  path: string;
  suggested_role: FolderRole;
  suggested_role_label: string;
}

export interface HiddenStandardSubdir {
  key: string;
  label: string;
  default_label: string;
  relative_path: string;
  path: string;
  status: SubdirStatus;
}

export interface CompanyFolderDiscoverPayload {
  ok: boolean;
  company_id: string;
  revision: number;
  root_status: Company["root_status"];
  candidates: DiscoveredFolderCandidate[];
  hidden_standard_subdirs: HiddenStandardSubdir[];
  roles: FolderRoleMeta[];
}

export interface CompanyFolderCreatePlan {
  ok: boolean;
  company_id: string;
  revision: number;
  label: string;
  relative_path: string;
  path: string;
  role: FolderRole;
  role_label: string;
  action: "create" | "blocked";
  reason: string;
  plan_hash: string;
}

export interface CompanyFolderTrashPlan {
  ok: boolean;
  company_id: string;
  revision: number;
  key: string;
  kind: "standard" | "custom";
  label: string;
  location: FolderLocation;
  is_external: boolean;
  path: string;
  can_trash: boolean;
  blocked_reason: string;
  file_count: number;
  dir_count: number;
  total_bytes: number;
  truncated: boolean;
  plan_hash: string;
}

export interface CompanyTrashPlan {
  ok: boolean;
  company_id: string;
  company_name: string;
  revision: number;
  path: string;
  can_trash: boolean;
  blocked_reason: string;
  file_count: number;
  dir_count: number;
  total_bytes: number;
  truncated: boolean;
  external_folders: { key: string; label: string; path: string }[];
  plan_hash: string;
}

export interface CompanyTrashPayload {
  ok: boolean;
  deleted: string;
  trashed_path: string;
  external_folders_untouched: { key: string; label: string; path: string }[];
  revision: number;
  trash_id?: string;
  restorable?: boolean;
  cost_workbook?: CostWorkbookRefresh;
}

export interface CompanyExtraFolderCandidate {
  relative_path: string;
  path: string;
  label: string;
  suggested_role: FolderRole;
  file_count: number | null;
  formats?: Record<string, number>;
}

export interface CompanySetupCustomFolderInput {
  label: string;
  relative_path: string;
  role: FolderRole;
}

export interface CompanySetupInput {
  name: string;
  parent_dir: string;
  folder_name: string;
  subdirs: Record<string, string>;
  taxpayer_periods: TaxpayerPeriod[];
  selected_standard_keys?: string[];
  custom_folders?: CompanySetupCustomFolderInput[];
}

export interface CompanySetupJob {
  ok: boolean;
  job_id: string;
  state: "prepared" | "unknown" | "completed" | "failed";
  plan_hash: string;
  root_path: string;
  name: string;
  items: { key: string; label: string; relative_path: string; kind?: "standard" | "custom"; role?: FolderRole }[];
  created: string[];
  in_progress: string;
  message: string;
  company: Company | null;
}

export interface CostWorkbookRefresh {
  refreshed: boolean;
  reason: "" | "sync_running" | "no_cost_detail";
}

export interface CompanyPayload {
  ok: boolean;
  revision: number;
  company: Company;
  subdir_sources?: Record<string, "standard" | "detected" | "default" | "user">;
  cost_workbook?: CostWorkbookRefresh;
}

export interface CompanyDeletePayload {
  ok: boolean;
  deleted: string;
  revision: number;
  files_touched: number;
  cost_workbook?: CostWorkbookRefresh;
}

export interface SubdirPlanItem {
  key: string;
  label: string;
  relative_path: string;
  path: string;
  action: "create" | "exists" | "blocked";
  reason: string;
}

export interface SubdirPlan {
  ok: boolean;
  company_id: string;
  revision: number;
  items: SubdirPlanItem[];
  create_count: number;
  blocked_count: number;
  plan_hash: string;
}

export interface SubdirCreateResult extends CompanyPayload {
  created: string[];
  skipped: string[];
  failed: { key: string; message: string }[];
}

export type FreshnessState = "monitored" | "fresh" | "stale" | "never_built" | "unknown" | "missing_dir" | "not_checked";

export interface Freshness {
  state: FreshnessState;
  message: string;
  added?: number;
  updated?: number;
  deleted?: number;
  source_file_count?: number;
  complete?: boolean;
  parser_stale?: boolean;
}

export interface BridgeRebuildPayload {
  ok: boolean;
  task_id?: string;
  exit_code?: number;
  message?: string;
  error?: string;
}

export interface CompanyDirectory extends CompanySubdir {
  target_id: string;
  active: boolean;
  read_only: boolean;
  source_name?: string;
  source_id?: string | null;
  binding_revision?: number;
  generation?: string | null;
  last_verified_at?: string | null;
  projection: {
    summary_exists: boolean;
    summary_updated_at: string;
    cost_detail_exists: boolean;
    cost_detail_updated_at: string;
  };
  freshness: Freshness;
}

export interface DirectoriesPayload {
  ok: boolean;
  revision: number;
  company: Company;
  directories: CompanyDirectory[];
}

export interface InvoiceRow {
  invoice_key: string;
  /** Present for the monitored folder's rows; selection actions send it back with invoice_key. */
  source_path?: string;
  /** WS-06 tag ids in definition order; display data only. */
  tags?: string[];
  /** WS-03 effective project name (manual > alias > remark); display data only. */
  project?: string;
  project_source?: "remark" | "manual" | "conflict" | "none" | "unavailable";
  source_file: string;
  file_format: string;
  invoice_type: string;
  business_type?: string;
  classification_status?: string;
  classification_issue?: string;
  invoice_number: string;
  invoice_date: string;
  seller: string;
  buyer: string;
  amount: string;
  pretax_amount?: string;
  tax_amount?: string;
  tax_rate: string;
  status: string;
  has_manual_override?: boolean;
  review_reasons?: string[];
  ledger_warnings?: string[];
}

export interface InvoiceListStats { total: number; recognized: number; needs_review: number; duplicates: number; total_amount: string | number | null; total_amount_valid_count?: number; total_amount_missing_count?: number; total_amount_conflict_count?: number }

export interface InvoiceFilterOptions {
  projects: string[];
  tax_rates: string[];
  invoice_types: string[];
  business_types: string[];
  has_unassigned_project: boolean;
  has_missing_tax_rate: boolean;
  has_duplicates: boolean;
}

export interface DirectoryInvoicesPayload {
  ok: boolean;
  count: number;
  items: InvoiceRow[];
  page?: number;
  page_size?: number;
  read_only: boolean;
  directory: CompanyDirectory;
  tags_error?: string;
  projects_error?: string;
  filter_options?: InvoiceFilterOptions;
  /** Full-folder and fully filtered statistics, including tags, before pagination. */
  stats?: { all?: InvoiceListStats; filtered?: InvoiceListStats };
  /** A first, still-building result: rows may move, so nothing can be selected (classic homepage rule). */
  snapshot?: { provisional?: boolean; revision?: string };
}

export interface LedgerTotals {
  count: number;
  pretax: string;
  tax: string;
  total: string;
}

// A bound source without a complete snapshot returns null only on its side and the difference.
export type InvoiceLedgerTotals = { [K in keyof LedgerTotals]: LedgerTotals[K] | null };
interface LedgerPair {
  input: InvoiceLedgerTotals;
  output: InvoiceLedgerTotals;
  face_difference_pretax: string | null;
  face_difference_tax: string | null;
}

export interface LedgerPeriod extends LedgerPair {
  period: string;
  taxpayer_types: (TaxpayerType | null)[];
}

export interface LedgerExcluded {
  direction: "input" | "output";
  invoice_number: string;
  invoice_date: string;
  counterpart: string;
  source_files: string[];
  reason: "amount_unrecognized" | "amount_conflict" | "amount_inconsistent";
  message: string;
}

export interface LedgerPayload {
  ok: boolean;
  basis_label: string;
  granularity: "month" | "quarter" | "year";
  start: string;
  end: string;
  periods: LedgerPeriod[];
  totals: LedgerPair;
  undated: Pick<LedgerPair, "input" | "output">;
  excluded: LedgerExcluded[];
  merged_copies: { input: number | null; output: number | null };
  out_of_range: { input: number | null; output: number | null };
  warnings: { code: string; message: string }[];
  checks: { code: string; ok: boolean | null; message: string }[];
  checks_ok: boolean | null;
  sources: { input: CompanyDirectory; output: CompanyDirectory };
  bank: BankLedger | null;
  accounts?: { state: string; source: string; month: string; message: string; items: {
    code: string; name: string; opening: string; debit: string; credit: string; closing: string;
  }[] };
}

export interface LedgerCheck {
  code: string;
  ok: boolean;
  message: string;
}

/** One account (or all accounts) over one period; null balances mean a month had no statement. */
export interface BankBucket {
  opening: string | null;
  inflow: string;
  outflow: string;
  closing: string | null;
  rows: number;
  missing_months: string[];
  ok: boolean;
}

export interface BankAccount {
  account_no: string;
  account_tail: string;
  account_name: string;
  bank_name: string;
  label: string;
  first_month: string;
  last_month: string;
  statement_files: string[];
  periods: (BankBucket & { period: string })[];
  totals: BankBucket;
}

export interface BankLedger {
  path: string;
  status: string;
  state: "ok" | "no_statements" | "missing_dir" | "unreadable";
  message: string;
  file_count?: number;
  cached?: boolean;
  basis_label?: string;
  accounts?: BankAccount[];
  periods?: { period: string; inflow: string; outflow: string; opening: string | null; closing: string | null; rows: number; complete: boolean }[];
  totals?: { inflow: string; outflow: string; rows: number };
  sources?: { statements: number; receipts: number; unrecognized: { file: string; message: string }[] };
  issues?: { level: "错误" | "警告" | "提示"; code: string; message: string }[];
  checks?: LedgerCheck[];
  checks_ok?: boolean;
}

/** One 用途确认信息 row as the backend returns it; amounts are decimal strings. */
export interface DeductionRow {
  invoice_number: string;
  invoice_code: string;
  status: string;
  invoice_date: string;
  seller: string;
  period: string;
  file: string;
  金额: string | null;
  税额: string | null;
  有效抵扣税额: string | null;
}

export interface DeductionMatched extends DeductionRow {
  record_ids?: RecordIds;
  timing: "current" | "carried" | "after_period" | "unknown";
  invoice_month: string | null;
  invoice_tax: string | null;
  tax_ok: boolean;
  source_files: string[];
}

export interface DeductionUnlisted {
  invoice_number: string;
  invoice_date: string;
  seller: string;
  invoice_type: string;
  tax: string | null;
  later_list_periods: string[];
  source_files: string[];
}

export interface InventoryMonth {
  month: string;
  open_qty: string; open_amount: string; in_qty: string; in_amount: string;
  out_qty: string; cost: string; end_qty: string; end_amount: string;
  unit_price: string | null;
  note: string;
  steps?: string[];
}

// One spec under a category: purchases and sales only; opening stock and cost stay on the category.
export interface InventorySpec {
  key: string;
  name: string; spec: string; unit: string;
  in_qty: string; in_amount: string; out_qty: string; net_qty: string;
  record_ids?: RecordIds;
}

export interface InventoryItem {
  key: string;
  name: string; unit: string;
  account_code: string;
  open_qty: string; open_amount: string; in_qty: string; in_amount: string;
  out_qty: string; cost: string; end_qty: string; end_amount: string;
  oversold: boolean;
  sold_never_bought: boolean;
  months: InventoryMonth[];
  specs: InventorySpec[];
  record_ids?: RecordIds;
}

export interface InventoryOpeningEntry {
  code: string; account: string; family: string; unit: string; qty: string; amount: string; reason?: string;
}

export interface InventoryOpening {
  source: "ledger" | "zero";
  month: string;
  read_months: string[];
  files: string[];
  items: InventoryOpeningEntry[];
  unassigned: InventoryOpeningEntry[];
  error: string;
}

export interface SettlementInvoice {
  remaining?: string;
  invoice_number: string;
  invoice_date: string;
  total: string;
  source_files: string[];
}

export interface SettlementFlow {
  remaining?: string;
  row_id: string;
  date: string;
  month: string;
  counterparty: string;
  details: string;
  amount: string;
  file: string;
  reason?: string;
  name_match?: string;
}

export interface SettlementParty {
  name: string;
  opening: string; invoiced: string; settled: string; closing: string;
  invoice_count: number; flow_count: number;
  unpaid: SettlementInvoice[];
  unallocated: SettlementFlow[];
  record_ids?: RecordIds;
  steps?: string[];
}

/** One row of a side-by-side source list (WS-04): an invoice, a statement row or a list row. */
// Monitored folder only (WS-04): the homepage identities preview-jobs re-validates.
export interface InvoicePreviewRef {
  target_id: string;
  items: { invoice_key: string; source_path: string }[];
}

export interface ReceiptPreviewRef {
  kind: "receipt"; company_id: string; receipt_id: string; token: string; page: number;
}
export interface BankStatementPreviewRef {
  kind: "bank_statement";
  company_id: string;
  dir_key: string;
  source_ref: string;
  snapshot_id: string;
  token: string;
  page: number;
}
export interface DirectoryPreviewRef {
  kind: "directory";
  company_id: string;
  dir_key: string;
  target_id: string;
  items: { invoice_key: string; source_path: string }[];
}
export type PreviewRef = InvoicePreviewRef | ReceiptPreviewRef | BankStatementPreviewRef | DirectoryPreviewRef;

export interface BankAccountView {
  account_ref: string;
  label: string;
  account_name: string;
  bank_name: string;
  account_tail: string;
  currency: string;
  first_month: string;
  last_month: string;
  missing_months: string[];
  statement_count: number;
  row_count: number;
  balance_chain_ok: boolean;
  period_coverage_ok: boolean;
  month_controls_verified: boolean;
  source_conflict: boolean;
  ok: boolean;
}

export interface BankMonthView {
  account_ref: string;
  account_label: string;
  currency: string;
  month: string;
  opening: string | null;
  inflow: string | null;
  outflow: string | null;
  closing: string | null;
  rows: number;
  missing: boolean;
  balance_chain_ok: boolean;
  period_coverage_ok: boolean;
  month_controls_verified: boolean;
  source_conflict: boolean;
  ok: boolean;
  matched_rows: number;
  unmatched_rows: number;
  ambiguous_rows: number;
}

export interface BankTransactionRow {
  id: string;
  account_ref: string;
  source_ref: string;
  source_display_name: string;
  month: string;
  booking_date: string;
  value_date: string | null;
  direction: "in" | "out";
  inflow: string;
  outflow: string;
  balance: string | null;
  currency: string;
  counterparty: string;
  counterparty_tail: string | null;
  counterparty_bank: string;
  txn_type: string;
  details: string;
  reference: string;
  flow_no: string;
  page: number | null;
  source_row: number | null;
  match: {
    status: "matched" | "unmatched" | "ambiguous" | "unavailable";
    method: string | null;
    receipt_ref: string | null;
  };
  preview: BankStatementPreviewRef | null;
  issue_codes: string[];
}

export interface BankReceiptView {
  id: string;
  receipt_id: string;
  source_ref: string;
  source_display_name: string;
  txn_date: string | null;
  month: string | null;
  amount: string | null;
  direction: "in" | "out" | "unknown";
  payer_name: string;
  payer_tail: string | null;
  payee_name: string;
  payee_tail: string | null;
  title: string;
  purpose: string;
  flow_no: string;
  receipt_no: string;
  page: number | null;
  matched_flow_ids: string[];
  match_status: "matched" | "standalone";
  account_refs: string[];
  preview: ReceiptPreviewRef | BankStatementPreviewRef | null;
}

export interface BankSourceView {
  source_ref: string;
  display_name: string;
  file_name: string;
  kind: "statement" | "receipt" | "unrecognized";
  kind_label: string;
  status: string;
  adapter: string;
  period_start: string | null;
  period_end: string | null;
  row_count: number;
  receipt_count: number;
  previewable: boolean;
  preview: BankStatementPreviewRef | null;
  note: string;
}

export interface BankIssueView {
  level: string;
  code: string;
  message: string;
  account_ref: string | null;
  source_ref: string | null;
  row_id: string | null;
  action: string;
}

export interface BankSummaryView {
  scope_totals: {
    opening: string | null;
    inflow: string | null;
    outflow: string | null;
    closing: string | null;
    row_count: number;
    currencies: string[];
    multi_currency: boolean;
    complete: boolean;
    trusted: boolean;
  };
  filtered_totals: {
    inflow: string | null;
    outflow: string | null;
    row_count: number;
    currencies: string[];
    multi_currency: boolean;
  };
}

export interface BankReceiptCoverage {
  total_flows: number;
  matched: number;
  unmatched: number;
  ambiguous: number;
  standalone_receipts: number;
  undated_receipts: number;
  complete: boolean;
}

export interface BankReceiptCounts {
  all: number;
  matched: number;
  standalone: number;
  undated: number;
}

export interface BankTransactionsPayload {
  ok: true;
  company_id: string;
  dir_key: string;
  snapshot_id: string;
  state: "ok" | "empty" | "partial" | "unrecognized";
  scope: {
    start: string | null;
    end: string | null;
    latest_month: string | null;
    complete: boolean;
    balance_chain_ok: boolean;
    period_coverage_ok: boolean;
    month_controls_verified: boolean;
    receipt_read_complete: boolean;
    source_conflict: boolean;
  };
  accounts: BankAccountView[];
  periods: BankMonthView[];
  summary: BankSummaryView;
  coverage: BankReceiptCoverage;
  receipt_counts?: BankReceiptCounts;
  standalone_receipts_by_month?: Record<string, number>;
  rows: BankTransactionRow[];
  receipts: BankReceiptView[];
  sources: BankSourceView[];
  issues: BankIssueView[];
  pagination: {
    page: number;
    page_size: number;
    total: number;
    has_next: boolean;
  };
}

export interface CompareRecord {
  flow_match?: "matched" | "partial" | "unmatched" | null;
  allocation?: {key:string; date:string; party:string; allocated:string; remaining:string} | null;
  voucher?: {month:string; number:string; approval:string; summary:string; source:string; amount:string};
  voucher_issue?: string;
  project?: string | null;
  project_source?: "remark" | "manual" | null;
  id: string;
  preview?: PreviewRef;
  invoice_number: string;
  invoice_date: string;
  counterpart: string;
  amount: string;
  source_file: string;
  details?: string;
  detail?: CompareFocus;
}

// WS-04 same-number check: two invoice folders without a relation, possibly of two companies.
export interface SameNumberFamily {
  number: string; invoice_date: string; seller: string; buyer: string; counterpart: string;
  total: string | null; amount_issue: "" | "conflict" | "unrecognized"; formats: string[]; source_files: string[];
}
export interface SameNumberMatch {
  number: string; kind: "duplicate" | "pair"; amount_differs: boolean; party_differs: boolean;
  a: SameNumberFamily; b: SameNumberFamily; record_ids: RecordIds; steps: string[];
}
export interface SameNumberSide { company_id: string; company_name: string; key: string; label: string; source: { status: string } }
export interface SameNumberResult {
  ok: boolean; relation: "same_number"; state: "ok" | "no_details" | "missing_dir"; message: string;
  sides: { a: SameNumberSide; b: SameNumberSide };
  basis_label?: string; matches?: SameNumberMatch[];
  counts?: { a_invoices: number; b_invoices: number; a_unnumbered: number; b_unnumbered: number; matched: number; duplicate: number; pair: number; amount_differs: number };
  records?: { a: CompareRecord[]; b: CompareRecord[] };
  checks?: LedgerCheck[]; checks_ok?: boolean; warnings?: { code: string; message: string }[];
}

export interface CompareResult {
  ok: boolean;
  relation: "deduction" | "inventory" | "settlement";
  state: "ok" | "no_lists" | "no_details" | "no_statements" | "missing_dir" | "unreadable";
  message: string;
  basis_label?: string;
  periods?: {
    period: string; list_rows: number; matched_current: number; matched_carried: number; matched_other: number;
    list_only: number; not_selected: number; deductible_tax: string;
    record_ids?: RecordIds; steps?: string[];
  }[];
  lists?: { file: string; period: string; rows: number; selected: number; in_range: boolean }[];
  matched?: DeductionMatched[];
  list_only?: DeductionRow[];
  not_selected?: DeductionRow[];
  duplicates?: { invoice_number: string; periods: string[]; files: string[] }[];
  not_listed?: { special: DeductionUnlisted[]; ordinary: number; unknown_type: DeductionUnlisted[] };
  unrecognized?: { file: string; message: string }[];
  warnings?: { code: string; message: string }[];
  checks?: LedgerCheck[];
  checks_ok?: boolean;
  // inventory
  first_month?: string | null;
  cost_label?: string;
  items?: InventoryItem[];
  opening?: InventoryOpening;
  excluded?: { direction: "input" | "output"; invoice_number: string; invoice_date: string; name: string; spec: string; unit: string; quantity: string; amount: string; source_file: string; reason: string }[];
  totals?: { open_amount?: string; in_amount?: string; cost?: string; end_amount?: string; opening?: string; invoiced?: string; settled?: string; closing?: string };
  // settlement
  draft?: string;
  allocation_token?: string;
  allocations?: {flow:string; invoice:string; number:string; date:string; invoice_date:string; project?:string|null; party:string; amount:string; record_ids:RecordIds}[];
  stale_allocations?: {key:string; date:string; amount:string}[];
  summary_details?: (CompareFocus & { value: string })[];
  receipts?: CompareRecord[];
  side?: "payable" | "receivable";
  side_label?: string;
  parties?: SettlementParty[];
  matches?: { kind: "one_to_one" | "combination"; basis: string; flow: SettlementFlow; invoices: SettlementInvoice[]; record_ids?: RecordIds }[];
  records?: { a: CompareRecord[]; b: CompareRecord[] };
  red_offsets?: { red: SettlementInvoice; blue: SettlementInvoice }[];
  red_unmatched?: SettlementInvoice[];
  non_invoice_flows?: SettlementFlow[];
  ambiguous_flows?: SettlementFlow[];
  excluded_invoices?: { invoice_number: string; invoice_date: string; party: string; reason: string; source_files: string[] }[];
}

export interface ProjectInvoice {
  direction: "input" | "output";
  invoice_number: string;
  invoice_date: string;
  counterpart: string;
  total: string;
  project: string;
  source: "remark" | "manual" | "conflict" | "none";
  remark_projects: string[];
  assignable: boolean;
  source_files: string[];
}

export interface ProjectRenamePreview {
  ok: boolean;
  company_id: string;
  revision: number;
  from_name: string;
  to_name: string;
  manual_count: number;
  remark_count: number;
  stored_manual_count: number;
  total_invoices: number;
  merges_into_existing: boolean;
  sync_service_costs: boolean;
  service_cost_count: number;
  service_costs_revision: number | null;
  preview_hash: string;
}

export interface ProjectRenameHistoryItem {
  id: string;
  action: "rename" | "remove_alias" | string;
  from_name: string;
  to_name: string;
  renamed_at: string;
  manual_updated: number;
  remark_count: number;
  service_costs_updated: number;
}

export interface ProjectRenameResult {
  ok: boolean;
  from_name: string;
  to_name: string;
  assignments_revision: number;
  manual_updated: number;
  remark_count: number;
  merges_into_existing: boolean;
  service_costs_updated: number;
  aliases?: Record<string, string>;
  rename_history?: ProjectRenameHistoryItem[];
}

export interface ProjectSummary {
  ok: boolean;
  basis_label: string;
  assignments_revision: number;
  projects: {
    project: string;
    unassigned: boolean;
    input: LedgerTotals;
    output: LedgerTotals;
    face_difference_pretax: string;
    periods: { period: string; input_pretax: string; output_pretax: string }[];
  }[];
  project_names: string[];
  aliases?: Record<string, string>;
  rename_history?: ProjectRenameHistoryItem[];
  invoices?: ProjectInvoice[];
  unassigned_invoices: ProjectInvoice[];
  manual_invoices: ProjectInvoice[];
  warnings: { code: string; message: string }[];
  checks: LedgerCheck[];
  checks_ok: boolean;
}

export interface InvoiceTag {
  id: string;
  name: string;
  color: string;
  meaning: string;
}

export interface InvoiceTagDefinitions {
  usage?: Record<string, number>;
  usage_unavailable?: { id: string; name: string }[];
  usage_complete?: boolean;
  ok: boolean;
  revision: number;
  tags: InvoiceTag[];
  purged_companies?: number;
  purge_failed?: string[];
}

export interface InvoiceTagMarks {
  ok: boolean;
  revision: number;
  invoices: Record<string, string[]>;
}

// Appearance is shared with the classic pages; the workspace stores no separate preference.
export interface Skin {
  id: string;
  name?: string;
  description?: string;
  summary?: string;
  version?: string;
  stylesheet_url: string;
  builtin?: boolean;
  imported?: boolean;
  read_only?: boolean;
  enabled?: boolean;
}

export interface SkinsPayload {
  ok: boolean;
  enabled_skin_id: string | null;
  default_skin_id?: string | null;
  active_skin: Skin | null;
  skins: Skin[];
  skin?: Skin;
  item?: Skin;
  imported_skin?: Skin;
  replaced_skin?: Skin;
  skin_id?: string;
  id?: string;
  message?: string;
}

export interface CompanyDetection {
  root_status: SubdirStatus;
  subdirs: {
    key: string; label: string; relative_path: string; status: SubdirStatus; path: string;
    file_count: number | null; formats?: Record<string, number>; suggested_action: string;
    candidates?: string[]; selection_required?: boolean;
  }[];
  registered_company?: { name: string; subdirs: Record<string, string> };
  internal_folders?: string[];
  extra_folders?: CompanyExtraFolderCandidate[];
  plan_hash: string;
}

export interface CompanyRefreshDirStatus {
  status: "pending" | "running" | "done" | "skipped_missing" | "skipped_active" | "failed" | "cancelled";
  label: string;
  count: number;
  error: string;
}

export interface CompanyRefreshState {
  ok?: boolean;
  company_id: string;
  job_id: string;
  status: "idle" | "running" | "completed" | "failed";
  keys: string[];
  current_key: string;
  current_label: string;
  message: string;
  directories: Record<string, CompanyRefreshDirStatus>;
  updated_at: string;
}

export interface WorkspaceSearchInvoiceHit extends InvoiceRow {
  company_id: string;
  company_name: string;
  dir_key: string;
  dir_label: string;
  dir_role: string;
  dir_role_label: string;
  dir_kind: "standard" | "custom";
  dir_location: "inside_root" | "external";
  monitored: boolean;
  read_only: boolean;
}

export interface WorkspaceSearchDirectoryHit {
  company_id: string;
  company_name: string;
  dir_key: string;
  dir_label: string;
  role: string;
  role_label: string;
  kind: "standard" | "custom";
  location: "inside_root" | "external";
  status: SubdirStatus;
  monitored: boolean;
}

export interface WorkspaceSearchProjectHit {
  company_id: string;
  company_name: string;
  project: string;
}

export interface WorkspaceSearchPayload {
  ok: boolean;
  query: Record<string, unknown>;
  total_matches: number;
  truncated: boolean;
  stats: {
    companies_scanned: number;
    directories_scanned: number;
    unbuilt_directories: number;
    invoices_scanned: number;
  };
  items: WorkspaceSearchInvoiceHit[];
  directories: WorkspaceSearchDirectoryHit[];
  projects: WorkspaceSearchProjectHit[];
}

export interface WorkspaceProjectIndexPayload {
  ok: boolean;
  revision: number;
  projects: Record<string, string[]>;
  truncated: boolean;
}

export interface DirectoryFileFolder {
  name: string;
  relative_path: string;
  mtime: string;
  mtime_ns: number;
  is_symlink: boolean;
}

export interface DirectoryFileEntry {
  name: string;
  relative_path: string;
  ext: string;
  size_bytes: number;
  mtime: string;
  mtime_ns: number;
  is_invoice_ext: boolean;
  is_symlink: boolean;
}

export interface DirectoryFilesPayload {
  ok: boolean;
  company_id: string;
  company_name: string;
  dir_key: string;
  dir_label: string;
  dir_role: string;
  monitored: boolean;
  can_upload: boolean;
  can_mutate_existing: boolean;
  subpath: string;
  breadcrumbs: { name: string; subpath: string }[];
  folders: DirectoryFileFolder[];
  files: DirectoryFileEntry[];
  extensions: string[];
  total_folders: number;
  total_files: number;
  truncated: boolean;
}

export interface FileImportPreviewPayload {
  ok: boolean;
  company_id: string;
  dir_key: string;
  subpath: string;
  conflict_policy: "rename" | "skip";
  monitored: boolean;
  items: { original_name: string; target_name: string; action: "write" | "rename" | "skip" | "blocked"; conflict: boolean; reason: string }[];
  summary: { write: number; rename: number; skip: number; blocked: number };
}

export interface FileUploadResult {
  ok: boolean;
  status: "imported" | "renamed" | "skipped";
  original_name: string;
  saved_name: string;
  relative_path: string;
  size_bytes: number;
  monitored: boolean;
  message: string;
}

export interface FileRenameResult {
  ok: boolean;
  renamed: boolean;
  old_relative_path: string;
  new_relative_path: string;
  old_name?: string;
  new_name: string;
  manual_override_migrated: boolean;
  monitored: boolean;
}

export interface FileMovePreviewItem {
  relative_path: string;
  source_name: string;
  target_company_id: string;
  target_company_name: string;
  target_dir_key: string;
  target_dir_label: string;
  target_subpath: string;
  target_name: string;
  action: "move" | "rename" | "conflict" | "blocked";
  reason: string;
}

export interface FileMovePlanPayload {
  ok: boolean;
  job_id: string;
  company_id: string;
  company_name: string;
  dir_key: string;
  dir_label: string;
  conflict_policy: "reject" | "rename";
  plan_hash: string;
  status: string;
  can_confirm: boolean;
  summary: { move: number; rename: number; conflict: number; blocked: number };
  items: FileMovePreviewItem[];
  results: {
    relative_path: string;
    target_company_id: string;
    target_dir_key: string;
    target_name: string;
    status: "moved" | "failed" | "moving" | "unknown" | "pending";
    message: string;
  }[];
  moved?: number;
  failed?: number;
  unknown?: number;
  pending?: number;
  overrides_migrated?: number;
}

export interface FileTrashItemStatus {
  relative_path: string;
  name: string;
  size_bytes: number;
  status: "pending" | "moving" | "trashed" | "restored" | "failed" | "unknown";
  message: string;
}

export interface FileTrashJobPayload {
  ok: boolean;
  job_id: string;
  company_id: string;
  company_name?: string;
  dir_key: string;
  dir_label: string;
  monitored: boolean;
  status: "prepared" | "running" | "completed" | "partial" | "restored";
  file_count: number;
  total_bytes: number;
  plan_hash: string;
  trashed: number;
  restored?: number;
  restorable?: boolean;
  failed: number;
  unknown: number;
  pending: number;
  items: FileTrashItemStatus[];
  results: FileTrashItemStatus[];
}

export type FileTrashPreviewPayload = FileTrashJobPayload;
export type FileTrashConfirmPayload = FileTrashJobPayload;

export interface DocumentPreviewRow {
  index?: number | string;
  item_name?: string;
  spec?: string;
  unit?: string;
  quantity?: string;
  unit_price?: string;
  amount?: string;
  tax_amount?: string;
  tax_rate?: string;
}

export interface DocumentPreviewPayload {
  ok?: boolean;
  invoice_number: string;
  invoice_date?: string;
  supplier?: string;
  source_file?: string;
  total_with_tax?: string;
  total_with_tax_upper?: string;
  provisional?: boolean;
  defaults?: Record<string, string>;
  layout: { column_widths: number[]; minimum_rows: number };
  rows: DocumentPreviewRow[];
}

export interface DocumentExportStatusPayload {
  ok?: boolean;
  exists?: boolean;
  occupied?: boolean;
  path?: string;
  folder_path?: string;
  message?: string;
}

export interface DocumentExportResult {
  ok?: boolean;
  exported?: boolean;
  skipped?: boolean;
  copy?: boolean;
  occupied?: boolean;
  path?: string;
  folder_path?: string;
  message?: string;
}

export interface DocumentBatchSelectionItem {
  invoice_number: string;
  seller?: string;
  row_count?: number;
  total_with_tax?: string;
  ready: boolean;
  message?: string;
  export_status?: { exists?: boolean; path?: string };
  selection?: Record<string, unknown>;
}

export interface DocumentBatchSelectionPayload {
  ok?: boolean;
  record_count: number;
  invoice_count: number;
  items: DocumentBatchSelectionItem[];
}

export interface ConsistencyItem {
  invoice_key?: string;
  source_path?: string;
  file_type?: string;
  file_name?: string;
  detail_url?: string;
  invoice_number?: string;
  invoice_date?: string;
  invoice_type?: string;
  business_type?: string;
  classification_status?: string;
  classification_issue?: string;
  amount?: string;
  pretax_amount?: string;
  tax_amount?: string;
  tax_rate?: string;
  seller?: string;
  buyer?: string;
  status?: string;
  review_reasons?: string[];
  has_manual_override?: boolean;
}

export interface ConsistencyGroup {
  invoice_number?: string;
  pair_key?: string;
  dir_key?: string;
  dir_label?: string;
  target_id?: string;
  remote?: boolean;
  editable?: boolean;
  formats?: string[];
  file_count?: number;
  consistent?: boolean;
  mismatch_fields?: { field: string; values?: string[] }[];
  items?: ConsistencyItem[];
}

export interface ConsistencyReportPayload {
  ok?: boolean;
  stats?: { total_groups?: number; consistent_groups?: number; inconsistent_groups?: number };
  groups?: ConsistencyGroup[];
}

export interface CompanyPendingInvoice {
  dir_key: string;
  dir_label: string;
  target_id: string;
  remote: boolean;
  editable: boolean;
  severity: "error" | "warning";
  invoice_key: string;
  source_file: string;
  source_path: string;
  file_type: string;
  invoice_number: string;
  invoice_date: string;
  seller: string;
  buyer: string;
  amount: string;
  pretax_amount: string;
  tax_amount: string;
  tax_rate: string;
  invoice_type: string;
  business_type: string;
  classification_status: string;
  classification_issue: string;
  status: string;
  has_manual_override: boolean;
  review_reasons: string[];
  ledger_warnings: string[];
  detail_url: string;
}

export interface CompanyBankConsistencyIssue {
  level: string;
  code: string;
  category: string;
  message: string;
  dir_key: string;
  file_name: string;
}

export interface CompanyBankConsistency {
  dir_key: string;
  dir_label: string;
  remote: boolean;
  state: string;
  message: string;
  checks_ok: boolean;
  checks: { code: string; ok: boolean; message: string }[];
  accounts: NonNullable<BankLedger["accounts"]>;
  sources: NonNullable<BankLedger["sources"]>;
  file_count: number;
  recognition_complete: boolean;
  layout_error: string;
  unrecognized_files: { name: string; file_ref: string; message: string }[];
  unavailable_files: { name: string; file_ref: string; message: string }[];
  broken_chain_files: { name: string; file_ref: string; break_count: number; message: string }[];
  issues: CompanyBankConsistencyIssue[];
  stats: {
    issue_count: number;
    error_count: number;
    warning_count: number;
    notice_count: number;
    unrecognized_count: number;
    account_count: number;
  };
}

export interface CompanyConsistencyDirectoryHealth {
  dir_key: string;
  dir_label: string;
  role: string;
  remote: boolean;
  status: string;
  freshness: { state?: string; message?: string; added?: number; updated?: number; deleted?: number };
  summary_exists: boolean;
  total: number;
  needs_review: number;
  duplicates: number;
}

export interface CompanyConsistencyPeriodCheck {
  dir_key: string;
  dir_label: string;
  mismatched: number;
  outside: number;
  items: { file: string; name: string; folder: string; folder_period: string; content_period: string; status: string; target: string }[];
  error: string;
}

export interface CompanyConsistencyPayload {
  ok: boolean;
  company_id: string;
  company_name: string;
  only_issues: boolean;
  summary: {
    pending_invoice_count: number;
    needs_review_invoice_count: number;
    ledger_incomplete_count: number;
    format_group_total: number;
    format_consistent_count: number;
    format_mismatch_count: number;
    bank_state: string;
    bank_checks_ok: boolean;
    bank_issue_count: number;
    bank_error_count: number;
    bank_warning_count: number;
    bank_unrecognized_count: number;
    misfiled_period_count: number;
    stale_directory_count: number;
    total_attention_count: number;
  };
  pending_invoices: CompanyPendingInvoice[];
  format_groups: ConsistencyGroup[];
  directory_health: CompanyConsistencyDirectoryHealth[];
  bank_consistency: CompanyBankConsistency;
  period_checks: CompanyConsistencyPeriodCheck[];
}

export interface OcrFileItem {
  name: string;
  path: string;
  suffix: string;
  size: string;
}

export interface OcrListFilesPayload {
  ok?: boolean;
  message?: string;
  items?: OcrFileItem[];
}

export interface OcrExtractResult {
  ok?: boolean;
  text?: string;
  message?: string;
  confidence?: number | null;
  validation_issues?: string[];
  invoice_fields?: {
    invoice_number?: string;
    seller?: string;
    buyer?: string;
    amount?: string;
    pretax_amount?: string;
    tax_amount?: string;
  };
}

export interface BookkeepingAccount {
  code: string;
  name: string;
  required_aux_dimensions?: string[];
}

export interface BookkeepingAuxValue {
  value_id: string;
  code?: string;
  name: string;
  dimension: string;
  enabled?: boolean;
}

export interface BookkeepingMappingRule {
  rule_id: string;
  match_source_type?: string;
  match_seller?: string;
  match_item?: string;
  match_internal_project?: string;
  effective_from?: string;
  effective_to?: string;
  priority?: number;
  business_class?: string;
  debit_account_code: string;
  debit_account_name?: string;
  credit_account_code: string;
  credit_account_name?: string;
  tax_account_code?: string;
  aux_dimensions?: Record<string, string>;
  source?: string;
}

export interface BookkeepingMappingRulesPayload {
  ok?: boolean;
  mapping_revision?: number;
  rules_version?: string;
  items?: BookkeepingMappingRule[];
}

export interface BookkeepingMappingPreview {
  ok?: boolean;
  impact_hash: string;
  affected_posting_keys?: string[];
  locked_posting_keys?: string[];
}

export interface BookkeepingLedgerProfile {
  company_id?: string;
  company_name?: string;
  company_tax_id?: string;
  ledger_environment?: string;
  ledger_instance_key?: string;
  ledger_name?: string;
  identity_method?: string;
  capture_id?: string;
  accounting_standard?: string;
  taxpayer_profile?: string;
  currency?: string;
  open_periods?: string[];
  closed_through?: string;
  default_voucher_type?: string;
  voucher_write_permission_confirmed?: boolean;
  ledger_identity_sha256?: string;
}

export interface BookkeepingMigrationInfo {
  migration_required?: boolean;
  source_sha256?: string;
  source_revision?: number;
  preview_hash?: string;
  ok?: boolean;
  mappings?: unknown[];
  rule_mappings?: unknown[];
  conflicts?: unknown[];
}

export interface BookkeepingSetupPayload {
  ok?: boolean;
  company_id?: string;
  profile_revision?: number;
  profile_sha256?: string;
  mapping_revision?: number;
  mapping_pending_reconfirmation_count?: number;
  store_revision?: number;
  rules_version?: string;
  ready_for_review?: boolean;
  ready_for_approval?: boolean;
  ready_for_export?: boolean;
  profile?: BookkeepingLedgerProfile | null;
  account_catalog?: { count?: number; sha256?: string; error?: string };
  aux_catalog?: { count?: number; sha256?: string; error?: string };
  migration?: BookkeepingMigrationInfo;
  mapping_migration?: BookkeepingMigrationInfo;
}

export interface BookkeepingStatePayload {
  ok?: boolean;
  available?: boolean;
  company_dir?: string;
  watch_dir?: string;
  reason?: string;
  mapping_rule_count?: number;
  voucher_status_counts?: Record<string, number>;
}
