<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { request } from "../api/client";
import type {
  BookkeepingAccount,
  BookkeepingAuxValue,
  BookkeepingMappingPreview,
  BookkeepingMappingRule,
  BookkeepingMappingRulesPayload,
  BookkeepingSetupPayload,
  BookkeepingStatePayload,
  Company,
} from "../api/types";
import { errorText } from "../format";
import { toast } from "../toast";
import WatchSwitchConfirm from "./WatchSwitchConfirm.vue";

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

const accounts = ref<BookkeepingAccount[]>([]);
const auxValues = ref<BookkeepingAuxValue[]>([]);
const mappings = ref<BookkeepingMappingRulesPayload | null>(null);
const setup = ref<BookkeepingSetupPayload | null>(null);
const bkState = ref<BookkeepingStatePayload | null>(null);

const form = reactive({
  match_source_type: "purchase_invoice",
  match_seller: "",
  match_item: "",
  match_internal_project: "",
  effective_from: "",
  effective_to: "",
  priority: 0,
  business_class: "",
  debit_account_code: "",
  credit_account_code: "",
  tax_account_code: "",
  replaces_rule_id: "",
});
const auxDimensions = reactive<Record<string, string>>({});
const impact = ref<BookkeepingMappingPreview | null>(null);
const impactMessage = ref("尚未预览影响。");
const banner = ref<{ tone: "ok" | "note" | "error"; text: string } | null>(null);
const busy = ref<"" | "load" | "preview" | "save">("");
const switching = ref(false);

const companyMismatch = computed(
  () => Boolean(setup.value?.company_id && setup.value.company_id !== props.company.id) || props.company.monitored !== true,
);
const switchPath = computed(
  () => props.company.subdirs.find((item) => item.key === "cost_invoice_dir")?.path ?? props.company.root_path,
);

const requiredAuxDimensions = computed(() => {
  const codes = [form.debit_account_code, form.credit_account_code, form.tax_account_code].filter(Boolean);
  const dims = new Set<string>();
  for (const code of codes) {
    const account = accounts.value.find((item) => item.code === code);
    for (const dim of account?.required_aux_dimensions || []) {
      dims.add(dim);
    }
  }
  for (const dim of Object.keys(auxDimensions)) {
    if (auxDimensions[dim]) dims.add(dim);
  }
  return Array.from(dims);
});

function invalidateImpact(): void {
  impact.value = null;
}

watch(
  () => [
    form.match_source_type,
    form.match_seller,
    form.match_item,
    form.match_internal_project,
    form.effective_from,
    form.effective_to,
    form.priority,
    form.business_class,
    form.debit_account_code,
    form.credit_account_code,
    form.tax_account_code,
    form.replaces_rule_id,
    JSON.stringify(auxDimensions),
  ],
  () => {
    invalidateImpact();
  },
);

function auxOptionsFor(dimension: string): BookkeepingAuxValue[] {
  return auxValues.value.filter((item) => item.dimension === dimension && item.enabled === true);
}

function buildPayload(): Record<string, unknown> {
  const cleanAux = Object.fromEntries(Object.entries(auxDimensions).filter(([, val]) => Boolean(val)));
  return {
    expected_mapping_revision: mappings.value?.mapping_revision ?? setup.value?.mapping_revision ?? 0,
    match_source_type: form.match_source_type,
    match_seller: form.match_seller.trim(),
    match_item: form.match_item.trim(),
    match_internal_project: form.match_internal_project.trim(),
    effective_from: form.effective_from,
    effective_to: form.effective_to,
    priority: Number(form.priority || 0),
    business_class: form.business_class,
    debit_account_code: form.debit_account_code,
    credit_account_code: form.credit_account_code,
    tax_account_code: form.tax_account_code,
    aux_dimensions: cleanAux,
    replaces_rule_id: form.replaces_rule_id.trim(),
    confirmed_by: localReviewerId(),
  };
}

let loadGeneration = 0;

async function loadAll(): Promise<void> {
  const mine = ++loadGeneration;
  busy.value = "load";
  try {
    const [rulesRes, setupRes, stateRes] = await Promise.all([
      request<BookkeepingMappingRulesPayload>("/api/v1/bookkeeping/mapping-rules"),
      request<BookkeepingSetupPayload>("/api/v1/bookkeeping/setup"),
      request<BookkeepingStatePayload>("/api/v1/bookkeeping/state"),
    ]);
    if (mine !== loadGeneration) return;
    mappings.value = rulesRes;
    setup.value = setupRes;
    bkState.value = stateRes;
    const hasAccounts = !setupRes.account_catalog?.error && (setupRes.account_catalog?.count ?? 0) > 0;
    const hasAux = !setupRes.aux_catalog?.error && (setupRes.aux_catalog?.count ?? 0) > 0;
    const [accountsRes, auxRes] = await Promise.all([
      hasAccounts
        ? request<{ items?: BookkeepingAccount[] }>("/api/v1/bookkeeping/accounts?limit=500").catch(() => ({ items: [] as BookkeepingAccount[] }))
        : Promise.resolve({ items: [] as BookkeepingAccount[] }),
      hasAux
        ? request<{ items?: BookkeepingAuxValue[] }>("/api/v1/bookkeeping/aux-values?limit=500").catch(() => ({ items: [] as BookkeepingAuxValue[] }))
        : Promise.resolve({ items: [] as BookkeepingAuxValue[] }),
    ]);
    if (mine !== loadGeneration) return;
    accounts.value = Array.isArray(accountsRes.items) ? accountsRes.items : [];
    auxValues.value = Array.isArray(auxRes.items) ? auxRes.items : [];
  } catch (cause) {
    if (mine === loadGeneration) {
      banner.value = { tone: "error", text: `读取映射规则失败：${errorText(cause)}` };
    }
  } finally {
    if (mine === loadGeneration) busy.value = "";
  }
}

async function previewMapping(): Promise<void> {
  if (busy.value) return;
  busy.value = "preview";
  banner.value = null;
  try {
    const res = await request<BookkeepingMappingPreview>("/api/v1/bookkeeping/mapping-rules/preview", {
      method: "POST",
      body: buildPayload(),
    });
    impact.value = res;
    const affected = res.affected_posting_keys?.length || 0;
    const locked = res.locked_posting_keys?.length || 0;
    impactMessage.value = `影响草稿 ${affected} 张 · 锁定冲突 ${locked} 张 · impact ${res.impact_hash}`;
  } catch (cause) {
    impact.value = null;
    impactMessage.value = `预览失败：${errorText(cause)}`;
  } finally {
    busy.value = "";
  }
}

async function saveMapping(): Promise<void> {
  if (!impact.value || busy.value) return;
  busy.value = "save";
  banner.value = null;
  try {
    const res = await request<{ recompute?: { changed?: unknown[]; locked_conflicts?: unknown[] } }>("/api/v1/bookkeeping/mapping-rules", {
      method: "POST",
      body: {
        ...buildPayload(),
        impact_hash: impact.value.impact_hash,
        command_id: commandId(),
      },
    });
    impact.value = null;
    impactMessage.value = `规则已保存 · 重算 ${res.recompute?.changed?.length || 0} 张 · 锁定 ${res.recompute?.locked_conflicts?.length || 0} 张`;
    banner.value = { tone: "ok", text: "映射规则已保存，受影响草稿已定向重算。" };
    toast("映射规则已保存");
    await loadAll();
    emit("stateChanged");
  } catch (cause) {
    const text = `保存失败：${errorText(cause)}`;
    impactMessage.value = text;
    banner.value = { tone: "error", text };
  } finally {
    busy.value = "";
  }
}

function editRule(rule: BookkeepingMappingRule): void {
  form.match_source_type = rule.match_source_type || "purchase_invoice";
  form.match_seller = rule.match_seller || "";
  form.match_item = rule.match_item || "";
  form.match_internal_project = rule.match_internal_project || "";
  form.effective_from = rule.effective_from || "";
  form.effective_to = rule.effective_to || "";
  form.priority = Number(rule.priority || 0);
  form.business_class = rule.business_class || "";
  form.debit_account_code = rule.debit_account_code || "";
  form.credit_account_code = rule.credit_account_code || "";
  form.tax_account_code = rule.tax_account_code || "";
  form.replaces_rule_id = rule.rule_id;
  for (const key of Object.keys(auxDimensions)) delete auxDimensions[key];
  Object.assign(auxDimensions, rule.aux_dimensions || {});
  impact.value = null;
  impactMessage.value = "已载入待替换规则，请先预览影响再保存。";
}

onMounted(() => {
  void loadAll();
});
</script>

<template>
  <div class="ws-native-stack" aria-label="做账映射规则">
    <p v-if="companyMismatch" class="overview-notice overview-notice--warn" role="status">
      当前映射规则写入活动监控公司的资料夹（{{ bkState?.company_dir || "--" }}），与当前选中公司「{{ company.name }}」不一致。
      <button v-if="switchPath" type="button" class="ghost" @click="switching = true">设为监控目录</button>
    </p>
    <p v-else class="overview-notice" role="status">
      实际作用公司资料夹：{{ bkState?.company_dir || company.root_path }}
    </p>

    <WatchSwitchConfirm v-if="switching" :path="switchPath" @done="switching = false; loadAll()" @cancel="switching = false" />

    <p v-if="banner" class="banner" :class="`banner--${banner.tone}`" :role="banner.tone === 'error' ? 'alert' : 'status'">
      {{ banner.text }}
    </p>

    <form class="panel" novalidate @submit.prevent="saveMapping">
      <div class="panel__head">
        <div>
          <h3>映射规则</h3>
          <p class="muted">mapping revision: {{ mappings?.mapping_revision ?? 0 }} · rules version: {{ mappings?.rules_version || "--" }}</p>
        </div>
        <div class="ws-row-actions">
          <button type="button" :disabled="Boolean(busy)" :aria-busy="busy === 'preview'" @click="previewMapping">
            {{ busy === "preview" ? "预览中…" : "预览影响" }}
          </button>
          <button type="submit" class="primary" :disabled="!impact || Boolean(busy)" :aria-busy="busy === 'save'">
            {{ busy === "save" ? "保存中…" : "保存规则" }}
          </button>
        </div>
      </div>

      <div class="ws-native-stack">
        <div class="ws-form-grid">
          <label class="field">
            来源类型
            <select v-model="form.match_source_type">
              <option value="purchase_invoice">采购发票</option>
            </select>
          </label>
          <label class="field">销售方<input v-model="form.match_seller" type="text" required></label>
          <label class="field">品目<input v-model="form.match_item" type="text"></label>
          <label class="field">项目<input v-model="form.match_internal_project" type="text"></label>
          <label class="field">生效日期<input v-model="form.effective_from" type="date"></label>
          <label class="field">失效日期<input v-model="form.effective_to" type="date"></label>
          <label class="field">优先级<input v-model.number="form.priority" type="number" step="1"></label>
          <label class="field">
            业务类别
            <select v-model="form.business_class">
              <option value="">不沉淀</option>
              <option value="inventory_purchase">库存采购</option>
              <option value="raw_material_purchase">原材料</option>
              <option value="project_cost">项目成本</option>
              <option value="period_expense">期间费用</option>
              <option value="fixed_asset_purchase">固定资产</option>
            </select>
          </label>
        </div>

        <div class="ws-form-grid">
          <label class="field">
            借方科目
            <select v-model="form.debit_account_code" required>
              <option value="">请选择科目</option>
              <option v-for="acc in accounts" :key="`d-${acc.code}`" :value="acc.code">{{ acc.code }} {{ acc.name }}</option>
            </select>
          </label>
          <label class="field">
            贷方科目
            <select v-model="form.credit_account_code" required>
              <option value="">请选择科目</option>
              <option v-for="acc in accounts" :key="`c-${acc.code}`" :value="acc.code">{{ acc.code }} {{ acc.name }}</option>
            </select>
          </label>
          <label class="field">
            税额科目
            <select v-model="form.tax_account_code">
              <option value="">无需税额科目</option>
              <option v-for="acc in accounts" :key="`t-${acc.code}`" :value="acc.code">{{ acc.code }} {{ acc.name }}</option>
            </select>
          </label>
          <label class="field">替换 rule ID<input v-model="form.replaces_rule_id" type="text"></label>
        </div>

        <div v-if="requiredAuxDimensions.length" class="ws-form-grid">
          <label v-for="dimension in requiredAuxDimensions" :key="dimension" class="field">
            {{ dimension }}
            <select v-model="auxDimensions[dimension]" :aria-label="`辅助核算 ${dimension}`">
              <option value="">请选择</option>
              <option
                v-if="auxDimensions[dimension] && !auxOptionsFor(dimension).some((item) => item.value_id === auxDimensions[dimension])"
                :value="auxDimensions[dimension]"
              >{{ auxDimensions[dimension] }}（当前档案不可用）</option>
              <option v-for="val in auxOptionsFor(dimension)" :key="val.value_id" :value="val.value_id">
                {{ val.code || val.value_id }} {{ val.name }}
              </option>
            </select>
          </label>
        </div>
        <p v-else class="muted">当前科目无需辅助核算</p>

        <p class="banner banner--note" role="status" aria-live="polite">{{ impactMessage }}</p>
      </div>
    </form>

    <section class="panel" aria-label="已确认映射规则">
      <div class="panel__head">
        <h3>已确认规则</h3>
        <span class="muted">{{ mappings?.items?.length || 0 }} 条</span>
      </div>
      <div class="ws-table-scroll">
        <table class="grid">
          <thead>
            <tr>
              <th>销售方</th><th>品目</th><th>项目</th><th>借方</th><th>贷方</th><th>税额</th><th>辅助核算</th><th>来源</th><th class="num">优先级</th><th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="rule in mappings?.items || []" :key="rule.rule_id">
              <td>{{ rule.match_seller || "*" }}</td>
              <td>{{ rule.match_item || "*" }}</td>
              <td>{{ rule.match_internal_project || "*" }}</td>
              <td>{{ rule.debit_account_code }} {{ rule.debit_account_name || "" }}</td>
              <td>{{ rule.credit_account_code }} {{ rule.credit_account_name || "" }}</td>
              <td>{{ rule.tax_account_code || "--" }}</td>
              <td>{{ Object.entries(rule.aux_dimensions || {}).map(([k, v]) => `${k}:${v}`).join("；") || "--" }}</td>
              <td>{{ rule.source || "--" }}</td>
              <td class="num">{{ rule.priority ?? 0 }}</td>
              <td><button type="button" class="ghost" @click="editRule(rule)">编辑</button></td>
            </tr>
            <tr v-if="!(mappings?.items || []).length">
              <td colspan="10" class="muted">暂无映射规则</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>
