<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { ApiError, request } from "../api/client";
import type { BookkeepingMigrationInfo, BookkeepingSetupPayload, BookkeepingStatePayload, Company } from "../api/types";
import { errorText } from "../format";
import { toast } from "../toast";
import WatchSwitchConfirm from "./WatchSwitchConfirm.vue";
import WsModal from "./WsModal.vue";

const props = defineProps<{ company: Company; active: boolean }>();
const emit = defineEmits<{ stateChanged: [] }>();

function localReviewerId(): string {
  const key = "invoicehub.bookkeeping.localReviewerId";
  try {
    const existing = localStorage.getItem(key);
    if (existing) return existing;
    const created = `local-${crypto.randomUUID()}`;
    localStorage.setItem(key, created);
    return created;
  } catch {
    return "local-browser";
  }
}

function commandId(): string {
  return typeof crypto?.randomUUID === "function" ? crypto.randomUUID() : `cmd-${Date.now()}`;
}

const setup = ref<BookkeepingSetupPayload | null>(null);
const bkState = ref<BookkeepingStatePayload | null>(null);
const voucherMigrationPreview = ref<BookkeepingMigrationInfo | null>(null);
const mappingMigrationPreview = ref<BookkeepingMigrationInfo | null>(null);
const migrationConfirm = ref<"voucher" | "mapping" | null>(null);

const profileForm = reactive({
  company_name: "",
  company_tax_id: "",
  ledger_environment: "production",
  ledger_instance_key: "",
  ledger_name: "",
  identity_method: "native_id",
  capture_id: "",
  accounting_standard: "",
  taxpayer_profile: "",
  currency: "CNY",
  open_periods: "",
  closed_through: "",
  default_voucher_type: "记",
  voucher_write_permission_confirmed: false,
});

interface ProfileBaseline {
  profileRevision: number;
  profileSha256: string;
  accountSha256: string;
  auxSha256: string;
}

const baseline = ref<ProfileBaseline | null>(null);
const profileDirty = ref(false);
const profileConflict = ref(false);
const profileStatus = ref("");
const banner = ref<{ tone: "ok" | "note" | "error"; text: string } | null>(null);
const busy = ref<"" | "load" | "v-preview" | "v-apply" | "m-preview" | "m-apply" | "profile">("");
const switching = ref(false);
const hydrating = ref(false);

const companyMismatch = computed(
  () => Boolean(setup.value?.company_id && setup.value.company_id !== props.company.id) || props.company.monitored !== true,
);
const switchPath = computed(
  () => props.company.subdirs.find((item) => item.key === "cost_invoice_dir")?.path ?? props.company.root_path,
);

function baselineFrom(payload: BookkeepingSetupPayload): ProfileBaseline {
  return {
    profileRevision: Number(payload.profile_revision || 0),
    profileSha256: String(payload.profile_sha256 || ""),
    accountSha256: String(payload.account_catalog?.sha256 || ""),
    auxSha256: String(payload.aux_catalog?.sha256 || ""),
  };
}

function baselineChanged(payload: BookkeepingSetupPayload): boolean {
  if (!baseline.value) return false;
  const incoming = baselineFrom(payload);
  return (Object.keys(incoming) as (keyof ProfileBaseline)[]).some((key) => incoming[key] !== baseline.value?.[key]);
}

function hydrateProfile(payload: BookkeepingSetupPayload): void {
  hydrating.value = true;
  const p = payload.profile ?? {};
  profileForm.company_name = p.company_name || "";
  profileForm.company_tax_id = p.company_tax_id || "";
  profileForm.ledger_environment = p.ledger_environment || "production";
  profileForm.ledger_instance_key = p.ledger_instance_key || "";
  profileForm.ledger_name = p.ledger_name || "";
  profileForm.identity_method = p.identity_method || "native_id";
  profileForm.capture_id = p.capture_id || "";
  profileForm.accounting_standard = p.accounting_standard || "";
  profileForm.taxpayer_profile = p.taxpayer_profile || "";
  profileForm.currency = p.currency || "CNY";
  profileForm.open_periods = Array.isArray(p.open_periods) ? p.open_periods.join(", ") : "";
  profileForm.closed_through = p.closed_through || "";
  profileForm.default_voucher_type = p.default_voucher_type || "记";
  profileForm.voucher_write_permission_confirmed = p.voucher_write_permission_confirmed === true;
  baseline.value = baselineFrom(payload);
  profileDirty.value = false;
  profileConflict.value = false;
  hydrating.value = false;
}

watch(
  () => ({ ...profileForm }),
  () => {
    if (!hydrating.value) profileDirty.value = true;
  },
  { deep: true },
);

const voucherMigrationText = computed(() => {
  const m = setup.value?.migration;
  if (!m?.migration_required) return "schema v2 · 无需迁移";
  if (voucherMigrationPreview.value) {
    const p = voucherMigrationPreview.value;
    return `schema v1 → v2 · ${p.mappings?.length || 0} 项 · 冲突 ${p.conflicts?.length || 0} 项 · SHA ${String(p.source_sha256 || "").slice(0, 12)}`;
  }
  return `schema v1 · 待预览 · SHA ${String(m.source_sha256 || "").slice(0, 12)}`;
});

const mappingMigrationText = computed(() => {
  const m = setup.value?.mapping_migration;
  if (!m?.migration_required) return "schema v2 · 无需迁移";
  if (mappingMigrationPreview.value) {
    const p = mappingMigrationPreview.value;
    return `schema v1 → v2 · ${p.rule_mappings?.length || 0} 条 · 冲突 ${p.conflicts?.length || 0} 项 · SHA ${String(p.source_sha256 || "").slice(0, 12)}`;
  }
  return `schema v1 · 待预览 · SHA ${String(m.source_sha256 || "").slice(0, 12)}`;
});

let loadGeneration = 0;

function applySetup(next: BookkeepingSetupPayload): void {
  if (profileDirty.value && baselineChanged(next)) {
    profileConflict.value = true;
    profileStatus.value = "服务端账套或档案 revision 已变化，请刷新后重新确认。";
    banner.value = { tone: "note", text: "账套设置已发生并发更新，当前未保存内容仍保留，但不能覆盖新 revision。" };
  }
  if (voucherMigrationPreview.value?.source_sha256 !== next.migration?.source_sha256) {
    voucherMigrationPreview.value = null;
  }
  if (mappingMigrationPreview.value?.source_sha256 !== next.mapping_migration?.source_sha256) {
    mappingMigrationPreview.value = null;
  }
  setup.value = next;
  if (!profileDirty.value) hydrateProfile(next);
}

async function loadAll(forceHydrate = false): Promise<void> {
  const mine = ++loadGeneration;
  busy.value = "load";
  try {
    const [setupRes, stateRes] = await Promise.all([
      request<BookkeepingSetupPayload>("/api/v1/bookkeeping/setup"),
      request<BookkeepingStatePayload>("/api/v1/bookkeeping/state"),
    ]);
    if (mine !== loadGeneration) return;
    bkState.value = stateRes;
    if (forceHydrate) profileDirty.value = false;
    applySetup(setupRes);
  } catch (cause) {
    if (mine === loadGeneration) {
      banner.value = { tone: "error", text: `读取账套设置失败：${errorText(cause)}` };
    }
  } finally {
    if (mine === loadGeneration) busy.value = "";
  }
}

async function previewVoucherMigration(): Promise<void> {
  if (busy.value) return;
  busy.value = "v-preview";
  try {
    voucherMigrationPreview.value = await request<BookkeepingMigrationInfo>("/api/v1/bookkeeping/migration/preview", {
      method: "POST",
      body: {},
    });
  } catch (cause) {
    voucherMigrationPreview.value = null;
    banner.value = { tone: "error", text: `凭证迁移预览失败：${errorText(cause)}` };
  } finally {
    busy.value = "";
  }
}

async function previewMappingMigration(): Promise<void> {
  if (busy.value) return;
  busy.value = "m-preview";
  try {
    mappingMigrationPreview.value = await request<BookkeepingMigrationInfo>("/api/v1/bookkeeping/mapping-migration/preview", {
      method: "POST",
      body: {},
    });
  } catch (cause) {
    mappingMigrationPreview.value = null;
    banner.value = { tone: "error", text: `映射迁移预览失败：${errorText(cause)}` };
  } finally {
    busy.value = "";
  }
}

async function confirmMigration(): Promise<void> {
  const kind = migrationConfirm.value;
  if (!kind || busy.value) return;
  migrationConfirm.value = null;
  if (kind === "voucher") {
    const preview = voucherMigrationPreview.value;
    if (!preview || preview.ok !== true || preview.migration_required !== true) return;
    busy.value = "v-apply";
    try {
      const res = await request<{ store_revision?: number }>("/api/v1/bookkeeping/migration/apply", {
        method: "POST",
        body: {
          confirm: true,
          source_sha256: preview.source_sha256,
          preview_hash: preview.preview_hash,
          expected_store_revision: preview.source_revision,
          expected_mapping_revision: setup.value?.mapping_revision ?? 0,
          expected_rules_version: setup.value?.rules_version || "",
          expected_profile_revision: setup.value?.profile_revision ?? 0,
          expected_profile_sha256: setup.value?.profile_sha256 || "",
          expected_account_table_sha256: setup.value?.account_catalog?.sha256 || "",
          expected_aux_catalog_sha256: setup.value?.aux_catalog?.sha256 || "",
          confirmed_by: localReviewerId(),
          command_id: commandId(),
        },
      });
      voucherMigrationPreview.value = null;
      banner.value = { tone: "ok", text: `凭证状态已迁移 · revision ${res.store_revision ?? "--"}` };
      toast("凭证状态已迁移");
      await loadAll();
      emit("stateChanged");
    } catch (cause) {
      banner.value = { tone: "error", text: `迁移失败：${errorText(cause)}` };
    } finally {
      busy.value = "";
    }
    return;
  }

  const preview = mappingMigrationPreview.value;
  if (!preview || preview.ok !== true || preview.migration_required !== true) return;
  busy.value = "m-apply";
  try {
    const res = await request<{ mapping_revision?: number }>("/api/v1/bookkeeping/mapping-migration/apply", {
      method: "POST",
      body: {
        confirm: true,
        source_sha256: preview.source_sha256,
        preview_hash: preview.preview_hash,
        expected_mapping_revision: preview.source_revision,
        expected_profile_sha256: setup.value?.profile_sha256 || "",
        expected_account_table_sha256: setup.value?.account_catalog?.sha256 || "",
        expected_aux_catalog_sha256: setup.value?.aux_catalog?.sha256 || "",
        confirmed_by: localReviewerId(),
        command_id: commandId(),
      },
    });
    mappingMigrationPreview.value = null;
    banner.value = { tone: "ok", text: `科目映射已迁移 · revision ${res.mapping_revision ?? "--"}` };
    toast("科目映射已迁移");
    await loadAll();
    emit("stateChanged");
  } catch (cause) {
    banner.value = { tone: "error", text: `迁移失败：${errorText(cause)}` };
  } finally {
    busy.value = "";
  }
}

async function saveProfile(): Promise<void> {
  if (profileConflict.value) {
    banner.value = { tone: "note", text: "账套设置基线已变化，请刷新后重新确认。" };
    return;
  }
  if (busy.value) return;
  busy.value = "profile";
  profileStatus.value = "";
  const periods = profileForm.open_periods
    .split(/[，,\s]+/)
    .map((v) => v.trim())
    .filter(Boolean)
    .sort();
  try {
    const res = await request<{ profile: { revision: number }; setup: BookkeepingSetupPayload }>("/api/v1/bookkeeping/profile", {
      method: "PUT",
      body: {
        expected_profile_revision: baseline.value?.profileRevision ?? 0,
        expected_account_table_sha256: baseline.value?.accountSha256 || "",
        expected_aux_catalog_sha256: baseline.value?.auxSha256 || "",
        company_name: profileForm.company_name.trim(),
        company_tax_id: profileForm.company_tax_id.trim(),
        ledger_environment: profileForm.ledger_environment,
        ledger_instance_key: profileForm.ledger_instance_key.trim(),
        ledger_name: profileForm.ledger_name.trim(),
        identity_method: profileForm.identity_method,
        capture_id: profileForm.capture_id.trim(),
        accounting_standard: profileForm.accounting_standard.trim(),
        taxpayer_profile: profileForm.taxpayer_profile.trim(),
        currency: profileForm.currency.trim(),
        open_periods: periods,
        closed_through: profileForm.closed_through,
        default_voucher_type: profileForm.default_voucher_type.trim(),
        voucher_write_permission_confirmed: profileForm.voucher_write_permission_confirmed,
        confirmed_by: localReviewerId(),
        command_id: commandId(),
      },
    });
    profileDirty.value = false;
    profileConflict.value = false;
    profileStatus.value = `profile revision ${res.profile?.revision ?? 0} 已确认。`;
    banner.value = { tone: "ok", text: profileStatus.value };
    toast("账套配置已确认");
    applySetup(res.setup);
    emit("stateChanged");
  } catch (cause) {
    const payload = cause instanceof ApiError ? (cause.data as { error?: { code?: string; resource?: string } } | null) : null;
    if (cause instanceof ApiError && (cause.code === "REVISION_CONFLICT" || payload?.error?.code === "REVISION_CONFLICT" || payload?.error?.resource === "profile")) {
      profileConflict.value = true;
    }
    const text = `确认失败：${errorText(cause)}`;
    profileStatus.value = text;
    banner.value = { tone: "error", text };
  } finally {
    busy.value = "";
  }
}

onMounted(() => {
  void loadAll();
});
</script>

<template>
  <div class="ws-native-stack" aria-label="做账账套设置">
    <p v-if="companyMismatch" class="overview-notice overview-notice--warn" role="status">
      当前账套设置读写活动监控公司的资料夹（{{ bkState?.company_dir || "--" }}），与当前选中公司「{{ company.name }}」不一致。
      <button v-if="switchPath" type="button" class="ghost" @click="switching = true">设为监控目录</button>
    </p>
    <p v-else class="overview-notice" role="status">
      实际作用公司资料夹：{{ bkState?.company_dir || company.root_path }}
    </p>

    <WatchSwitchConfirm v-if="switching" :path="switchPath" @done="switching = false; loadAll(true)" @cancel="switching = false" />

    <p v-if="banner" class="banner" :class="`banner--${banner.tone}`" :role="banner.tone === 'error' ? 'alert' : 'status'">
      {{ banner.text }}
    </p>

    <section class="ws-native-kpis ws-native-kpis--six" aria-label="账套执行状态">
      <div class="overview-kpi">
        <span>账套</span>
        <strong>{{ setup?.profile ? `${setup.profile.ledger_environment === "production" ? "正式" : "测试"} · ${setup.profile.ledger_name}` : "未确认" }}</strong>
      </div>
      <div class="overview-kpi">
        <span>科目</span>
        <strong>{{ setup?.account_catalog?.error ? "无效" : `${setup?.account_catalog?.count || 0} 科目` }}</strong>
      </div>
      <div class="overview-kpi">
        <span>辅助核算</span>
        <strong>{{ setup?.aux_catalog?.error ? "无效" : `${setup?.aux_catalog?.count || 0} 档案` }}</strong>
      </div>
      <div class="overview-kpi"><span>人审</span><strong>{{ setup?.ready_for_review ? "就绪" : "阻断" }}</strong></div>
      <div class="overview-kpi"><span>审核</span><strong>{{ setup?.ready_for_approval ? "就绪" : "阻断" }}</strong></div>
      <div class="overview-kpi"><span>导出</span><strong>{{ setup?.ready_for_export ? "就绪" : "阻断" }}</strong></div>
    </section>

    <details class="ws-details-tech">
      <summary>账套档案与版本指纹（profile revision: {{ setup?.profile_revision ?? 0 }}）</summary>
      <dl class="ws-kv-list">
        <div><dt>公司 ID</dt><dd>{{ setup?.company_id || setup?.profile?.company_id || "--" }}</dd></div>
        <div><dt>账套身份</dt><dd>{{ setup?.profile?.ledger_identity_sha256 || "--" }}</dd></div>
        <div><dt>科目 SHA256</dt><dd>{{ setup?.account_catalog?.sha256 || "--" }}</dd></div>
        <div><dt>辅助 SHA256</dt><dd>{{ setup?.aux_catalog?.sha256 || "--" }}</dd></div>
        <div><dt>映射 revision</dt><dd>{{ setup?.mapping_revision ?? 0 }}</dd></div>
        <div><dt>映射待确认</dt><dd>{{ setup?.mapping_pending_reconfirmation_count ?? 0 }}</dd></div>
        <div><dt>状态 revision</dt><dd>{{ setup?.store_revision ?? 0 }}</dd></div>
      </dl>
    </details>

    <section class="panel" aria-label="数据迁移">
      <div class="panel__head">
        <div><h3>数据迁移</h3><p class="muted">仅当检测到旧版 schema v1 状态时才需显式预览并执行迁移。</p></div>
      </div>
      <div class="ws-native-stack">
        <div class="ws-row-actions" style="justify-content:space-between">
          <div>
            <strong>凭证状态</strong>
            <p class="muted" role="status">{{ voucherMigrationText }}</p>
          </div>
          <div class="ws-row-actions">
            <button type="button" class="ghost" :disabled="Boolean(busy) || !setup?.migration?.migration_required" @click="previewVoucherMigration">预览</button>
            <button
              type="button"
              :disabled="Boolean(busy) || !voucherMigrationPreview?.ok || !voucherMigrationPreview?.migration_required"
              @click="migrationConfirm = 'voucher'"
            >执行迁移</button>
          </div>
        </div>
        <div class="ws-row-actions" style="justify-content:space-between">
          <div>
            <strong>科目映射</strong>
            <p class="muted" role="status">{{ mappingMigrationText }}</p>
          </div>
          <div class="ws-row-actions">
            <button type="button" class="ghost" :disabled="Boolean(busy) || !setup?.mapping_migration?.migration_required" @click="previewMappingMigration">预览</button>
            <button
              type="button"
              :disabled="Boolean(busy) || !mappingMigrationPreview?.ok || !mappingMigrationPreview?.migration_required"
              @click="migrationConfirm = 'mapping'"
            >执行迁移</button>
          </div>
        </div>
      </div>
    </section>

    <form class="panel" novalidate @submit.prevent="saveProfile">
      <div class="panel__head">
        <div>
          <h3>账套配置</h3>
          <p v-if="profileConflict" class="muted">检测到并发版本变化，请刷新后再确认。</p>
        </div>
        <div class="ws-row-actions">
          <button v-if="profileConflict" type="button" class="ghost" :disabled="Boolean(busy)" @click="loadAll(true)">刷新基线</button>
          <button type="submit" class="primary" :disabled="Boolean(busy)" :aria-busy="busy === 'profile'">
            {{ busy === "profile" ? "确认中…" : "确认配置" }}
          </button>
        </div>
      </div>
      <div class="ws-form-grid">
        <label class="field">公司法定名称<input v-model="profileForm.company_name" type="text" required></label>
        <label class="field">统一社会信用代码<input v-model="profileForm.company_tax_id" type="text" required></label>
        <label class="field">
          账套环境
          <select v-model="profileForm.ledger_environment">
            <option value="production">正式</option>
            <option value="test">测试</option>
          </select>
        </label>
        <label class="field">账套实例标识<input v-model="profileForm.ledger_instance_key" type="text" required></label>
        <label class="field">账套精确名称<input v-model="profileForm.ledger_name" type="text" required></label>
        <label class="field">
          身份方式
          <select v-model="profileForm.identity_method">
            <option value="native_id">平台原生 ID</option>
            <option value="confirmed_composite">人工确认组合</option>
          </select>
        </label>
        <label class="field">采集批次 ID<input v-model="profileForm.capture_id" type="text" required></label>
        <label class="field">会计制度<input v-model="profileForm.accounting_standard" type="text" required></label>
        <label class="field">纳税人类型<input v-model="profileForm.taxpayer_profile" type="text" required></label>
        <label class="field">币种<input v-model="profileForm.currency" type="text" required></label>
        <label class="field">开放期间<input v-model="profileForm.open_periods" type="text" placeholder="2026-07"></label>
        <label class="field">已结账至<input v-model="profileForm.closed_through" type="month"></label>
        <label class="field">默认凭证类别<input v-model="profileForm.default_voucher_type" type="text" required></label>
        <label class="checkbox-inline" style="align-self:end">
          <input v-model="profileForm.voucher_write_permission_confirmed" type="checkbox">
          凭证写权限已确认
        </label>
      </div>
      <p v-if="profileStatus" class="muted" role="status" style="margin-top:10px">{{ profileStatus }}</p>
    </form>

    <WsModal
      v-if="migrationConfirm"
      :title="migrationConfirm === 'voucher' ? '确认执行凭证状态迁移' : '确认执行科目映射迁移'"
      subtitle="按已预览的 SHA256 与 revision 指纹将 schema v1 数据升级至 v2，并保留冲突保护。"
      @close="migrationConfirm = null"
    >
      <div class="ws-native-stack">
        <p>{{ migrationConfirm === "voucher" ? voucherMigrationText : mappingMigrationText }}</p>
        <div class="actions">
          <button type="button" class="primary" @click="confirmMigration">确认迁移</button>
          <button type="button" class="ghost" @click="migrationConfirm = null">取消</button>
        </div>
      </div>
    </WsModal>
  </div>
</template>
