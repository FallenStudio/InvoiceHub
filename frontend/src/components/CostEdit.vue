<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import { ApiError, request } from "../api/client";
import { costBase, ruleSummary, type CostSnapshot, type RulesPreview, type StockInvoicingPreview, type StockInvoicingView } from "../api/costV2";
import { invoiceBase, lineRules, stockVersion, type Ledger, type Reference, type Mapping } from "../api/costWorkbench";
import { errorText, money } from "../format";
import { toast } from "../toast";
import WsModal from "./WsModal.vue";

const props = defineProps<{ ledger: Ledger; row: Reference; snapshot: CostSnapshot | null;
  change: { alias: string } | { mapping: Mapping } | { estimate: string } | { markup: string } }>();
const emit = defineEmits<{ close: []; refresh: [] }>();
const { ledger, row, change } = props;
const base = costBase(ledger.company_id);
const busy = ref(false);
const error = ref("");
const result = ref<string[]>([]);
const review = ref(false);
let payload: Record<string, unknown>;
let url = "";
let alive = true;
onBeforeUnmount(() => { alive = false; });
type Profile = { items: Record<string, Partial<Mapping> & { search_alias?: string }> };
function describe(profile: Profile) {
  const item = profile.items[row.key];
  return "alias" in change ? item?.search_alias || "无别名" :
    [item?.tax_code, item?.official_short_cat, item?.tax_rate].filter(Boolean).join(" · ") || "未核准";
}

async function preview() {
  busy.value = true;
  try {
    const key = row.key;
    const version = stockVersion(ledger);
    let body: Record<string, unknown>;
    if ("estimate" in change) {
      url = base + "/stock-invoicing";
      // The API replaces estimates for all visible keys. A filtered page alone
      // would clear estimates on other pages, so merge against the same full revision.
      const stock = await request<StockInvoicingView>(url + "?pricing_date=" + ledger.pricing_date);
      if (!alive) return;
      if (stock.revision !== version.revision || stock.source_revision !== version.source_revision) throw new ApiError("预填版本发生变化", 409);
      const estimates = Object.fromEntries(stock.items.map(r => [r.key, r.key === key ? change.estimate : r.estimated_quantity]));
      body = { ...version, estimates };
      const data = await request<StockInvoicingPreview>(url + "/preview", { method: "POST", body });
      result.value = data.changes.map(c => `预填 ${c.before_estimated ?? "空"} → ${c.after_estimated ?? "空"} · 剩余 ${c.after_remaining_quantity ?? "待核对"} · ${c.after_state_label}`);
      payload = { ...body, preview_hash: data.preview_hash };
    } else if ("markup" in change) {
      const snap = props.snapshot;
      if (!snap || snap.revision !== version.source_revision || snap.pricing_date !== version.pricing_date) throw new ApiError("规则版本发生变化", 409);
      const rules = { ...snap.rules };
      const existing = lineRules(snap).get(key);
      if (existing && existing[1].kind !== "markup") throw new Error("已有其他单行规则，请在定价规则中核对后编辑。");
      const id = existing?.[0] ?? "line-" + crypto.randomUUID();
      rules[id] = { ...(existing?.[1] ?? { scope: "line", item_key: key, customer: "", valid_from: "", valid_to: "",
        price_basis: "net", tax_method: "ordinary" }), kind: "markup", value: change.markup };
      url = base + "/rules";
      body = { revision: snap.revision, rules_revision: snap.rules_revision, pricing_date: snap.pricing_date,
        customer: "", rules, lines: [{ key, quantity: "1" }] };
      const data = await request<RulesPreview>(url + "/preview", { method: "POST", body });
      const after = data.after[0]!;
      result.value = [ruleSummary(after.rule) + " · 单行规则优先于客户和品目规则",
        `含税单价 ${money(data.before[0]?.gross_unit_price)} → ${money(after.gross_unit_price)}`, ...after.warnings];
      payload = { ...body, preview_hash: data.preview_hash };
    } else {
      url = invoiceBase(ledger.company_id) + "/profile";
      body = { pricing_date: version.pricing_date, source_revision: version.source_revision, profile_revision: ledger.profile_revision,
        buyers: {}, items: { [key]: "alias" in change ? { search_alias: change.alias } : change.mapping } };
      const data = await request<{ preview_hash: string; previous: Profile; profile: Profile }>(url + "/preview", { method: "POST", body });
      result.value = [("alias" in change ? "检索别名" : "核准商编、简称与税率") + " · " + describe(data.previous) + " → " + describe(data.profile)];
      payload = { ...body, preview_hash: data.preview_hash };
    }
    if (!result.value.length) error.value = "没有需要保存的变更。";
  } catch (e) { error.value = errorText(e); review.value = e instanceof ApiError && e.status === 409; }
  finally { busy.value = false; }
}
async function save() {
  if (busy.value || !payload?.preview_hash || !alive || ledger.remote) return;
  busy.value = true;
  try {
    const response = await request<{ ok?: boolean; changed?: boolean }>(url, { method: "PUT", body: { ...payload, confirm: true } });
    if (!response) throw new Error("保存结果未知");
    if (alive) { toast("已保存，正在更新台账"); emit("refresh"); }
  } catch (e) {
    review.value = true;
    error.value = errorText(e) + "。请重新读取核对结果，不会重复提交。";
  } finally { busy.value = false; }
}
onMounted(preview);
</script>
<template>
  <WsModal title="核对变更" :subtitle="row.name + ' · ' + row.spec" :closable="!busy" @close="review ? emit('refresh') : emit('close')">
    <p v-for="line in result" :key="line">{{ line }}</p>
    <p v-if="error" class="banner banner--error" role="alert">{{ error }}</p>
    <div class="actions">
      <button v-if="review" @click="emit('refresh')">重新读取</button>
      <button v-else :disabled="busy" @click="emit('close')">取消</button>
      <button v-if="!error" class="primary" :disabled="busy || !result.length" :aria-busy="busy" @click="save">{{ busy ? "处理中…" : "确认保存" }}</button>
    </div>
  </WsModal>
</template>
