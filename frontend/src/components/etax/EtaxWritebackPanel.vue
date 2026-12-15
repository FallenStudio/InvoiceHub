<script setup lang="ts">
import { computed, ref } from "vue";
import {
  describeWritebackPath,
  ETAX_TAX_LABELS,
  isSha256Hex,
  shortHash,
  type EtaxTaxReceipt,
  type EtaxTaxType,
} from "../../api/etaxReadonly";
import WsModal from "../WsModal.vue";
import { useEtax } from "./useEtax";

const emit = defineEmits<{ navigate: [path: string] }>();
const { state, previewWriteback, confirmWriteback } = useEtax();

const localError = ref("");
const confirmOpen = ref(false);
const confirmChecked = ref(false);

const controlsDisabled = computed(() => state.busy || !!state.locked || state.recoveryRequired);
const postfiling = computed(() => state.data?.snapshots.postfiling_receipts ?? null);

const taxEntries = computed<[EtaxTaxType, EtaxTaxReceipt][]>(() => {
  const taxes = postfiling.value?.taxes;
  if (!taxes) return [];
  return Object.entries(taxes).filter(([, v]) => !!v) as [EtaxTaxType, EtaxTaxReceipt][];
});

const hasRefunds = computed(() => taxEntries.value.some(([, r]) => r.refunded !== null && r.refunded !== undefined));
const socialEntries = computed(() => postfiling.value?.social ?? []);

const touchesTaxFile = computed(
  () => state.writebackPreview?.changes.some((c) => c.path[0] === "税费记录.json") ?? false,
);
const touchesDeclFile = computed(
  () => state.writebackPreview?.changes.some((c) => c.path[0] === "申报数据.json") ?? false,
);

function formatChangeValue(value: unknown): string {
  if (value === null || value === undefined) return "未录入（空）";
  if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") return String(value);
  if (typeof value === "object") {
    const obj = value as Record<string, unknown>;
    if ("单位部分" in obj || "个人部分" in obj) {
      const unit = typeof obj["单位部分"] === "string" ? obj["单位部分"] : "—";
      const personal = typeof obj["个人部分"] === "string" ? obj["个人部分"] : "—";
      const rows = Array.isArray(obj["险种明细"]) ? obj["险种明细"].length : 0;
      return `单位合计 ${unit} · 个人合计 ${personal}（${rows} 项险种）`;
    }
    return JSON.stringify(value);
  }
  return String(value);
}

async function runPreview() {
  localError.value = "";
  if (!isSha256Hex(state.activeFingerprint.trim())) {
    localError.value = "请先在「主体绑定与快照暂存」绑定有效的 64 位小写十六进制主体指纹。";
    return;
  }
  await previewWriteback();
}

function openConfirmModal() {
  if (!state.writebackPreview) return;
  confirmChecked.value = false;
  confirmOpen.value = true;
}

async function submitConfirm() {
  if (!state.writebackPreview || !confirmChecked.value) return;
  const targetPreview = state.writebackPreview;
  confirmOpen.value = false;
  await confirmWriteback(targetPreview);
}
</script>

<template>
  <div class="etax-section">
    <p v-if="localError" role="alert" class="overview-notice overview-notice--warn">{{ localError }}</p>

    <article class="settings-card">
      <div class="settings-card__head settings-card__head--split">
        <div>
          <h4>暂存的申报后回执与社保明细</h4>
          <p>仅消费本公司已暂存的申报后回执快照生成零写预演；确认回写将保留既有手工测算、工资明细与其他月份数据。</p>
        </div>
        <span class="tag" :class="postfiling ? 'pill-ok' : 'pill-warn'">
          {{ postfiling ? `已暂存回执 · 属期 ${postfiling.period}` : "尚未暂存回执" }}
        </span>
      </div>

      <template v-if="postfiling">
        <p v-if="hasRefunds" class="overview-notice overview-notice--warn">
          提示：本次回执包含退款金额，退款仅保留在暂存快照中备查，不会自动冲减本地 B8 已缴税额。
        </p>

        <div v-if="taxEntries.length" class="overview-table-wrap">
          <table class="grid" aria-label="暂存税种申报回执">
            <thead>
              <tr>
                <th>税种</th>
                <th class="num">已申报税额</th>
                <th class="num">已缴税额</th>
                <th class="num">退款（仅备查）</th>
                <th>回执编号</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="[kind, receipt] in taxEntries" :key="kind">
                <td><strong>{{ ETAX_TAX_LABELS[kind] ?? kind }}</strong></td>
                <td class="num">{{ receipt.declared ?? "未知" }}</td>
                <td class="num">{{ receipt.paid ?? "未知" }}</td>
                <td class="num">{{ receipt.refunded ?? "—" }}</td>
                <td class="etax-mono">{{ receipt.receipt_id }}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <div v-if="socialEntries.length" class="etax-subsection">
          <h5>社保应缴明细</h5>
          <div class="overview-table-wrap">
            <table class="grid" aria-label="暂存社保应缴明细">
              <thead>
                <tr>
                  <th>险种</th>
                  <th class="num">单位应缴</th>
                  <th class="num">个人应缴</th>
                  <th class="num">合计</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(row, idx) in socialEntries" :key="`${row.insurance}-${idx}`">
                  <td><strong>{{ row.insurance }}</strong></td>
                  <td class="num">{{ row.unit.due ?? "未知" }}</td>
                  <td class="num">{{ row.personal.due ?? "未知" }}</td>
                  <td class="num">{{ row.total ?? "—" }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <div v-if="postfiling.financial_receipts?.length || postfiling.income_certificates?.length" class="etax-kv-row">
          <span v-if="postfiling.financial_receipts?.length" class="muted">
            财务报表回执（仅备查）：{{ postfiling.financial_receipts.join("、") }}
          </span>
          <span v-if="postfiling.income_certificates?.length" class="muted">
            企税计税凭证（仅备查）：{{ postfiling.income_certificates.join("、") }}
          </span>
        </div>
      </template>

      <p v-else class="muted">请先在「1 · 主体绑定与快照暂存」导入或录入申报后回执快照，再执行零写预演。</p>

      <div class="etax-actions">
        <button
          type="button"
          class="primary"
          :disabled="controlsDisabled || !postfiling"
          @click="runPreview"
        >
          零写预演回写计划
        </button>
      </div>
    </article>

    <article v-if="state.writebackPreview" class="settings-card">
      <div class="settings-card__head settings-card__head--split">
        <div>
          <h4>回写预演结果（尚未落盘）</h4>
          <p>预览已绑定当前税费记录与申报数据的精确版本及目录身份；若确认前任一本地文件发生变化，后端将按 409 拒绝写入。</p>
        </div>
        <span class="tag pill-warn">{{ state.writebackPreview.changes.length }} 项拟变更</span>
      </div>

      <p v-if="!touchesTaxFile && touchesDeclFile" class="overview-notice">
        本次仅回写社保明细（做账草稿/申报数据.json），不会创建或改写税费记录.json，税费版本保持为 {{ state.writebackPreview.tax_revision }}。
      </p>

      <div class="etax-digest-grid">
        <div class="etax-kv-pair">
          <span class="muted">预览哈希（preview_hash）</span>
          <span class="etax-mono">{{ state.writebackPreview.preview_hash }}</span>
        </div>
        <div class="etax-kv-pair">
          <span class="muted">回执键（receipt）</span>
          <span class="etax-mono">{{ state.writebackPreview.receipt }}</span>
        </div>
        <div class="etax-kv-pair">
          <span class="muted">当前税费记录版本</span>
          <span class="etax-mono">{{ state.writebackPreview.tax_revision }}</span>
        </div>
        <div class="etax-kv-pair">
          <span class="muted">申报数据原字节摘要</span>
          <span class="etax-mono">{{ shortHash(state.writebackPreview.declaration_revision, 16, 12) }}</span>
        </div>
      </div>

      <div class="overview-table-wrap">
        <table class="grid" aria-label="电税回写变更预演表">
          <thead>
            <tr>
              <th>目标位置</th>
              <th>回写前</th>
              <th>回写后</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(change, idx) in state.writebackPreview.changes" :key="idx">
              <td><strong>{{ describeWritebackPath(change.path) }}</strong></td>
              <td class="etax-wrap-cell muted">{{ formatChangeValue(change.before) }}</td>
              <td class="etax-wrap-cell">{{ formatChangeValue(change.after) }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <div class="etax-actions">
        <button type="button" class="primary" :disabled="controlsDisabled" @click="openConfirmModal">
          核对并确认回写…
        </button>
      </div>
    </article>

    <article v-if="state.lastConfirm" class="settings-card">
      <div class="settings-card__head settings-card__head--split">
        <div>
          <h4>已确认回写本地记录</h4>
          <p>回写回执已原子登记，防止同一批回执被重复应用。</p>
        </div>
        <span class="tag pill-ok">已回写</span>
      </div>
      <div class="etax-digest-grid">
        <div class="etax-kv-pair">
          <span class="muted">已登记回执键</span>
          <span class="etax-mono">{{ state.lastConfirm.receipt }}</span>
        </div>
        <div class="etax-kv-pair">
          <span class="muted">最新税费记录版本</span>
          <span class="etax-mono">{{ state.lastConfirm.tax_revision }}</span>
        </div>
        <div class="etax-kv-pair">
          <span class="muted">最新申报数据摘要</span>
          <span class="etax-mono">{{ shortHash(state.lastConfirm.declaration_revision, 16, 12) }}</span>
        </div>
      </div>
      <div class="etax-actions">
        <button type="button" class="ghost" @click="emit('navigate', '/bookkeeping?workflow=tax')">
          前往税费记录（B8）核对
        </button>
        <button type="button" class="ghost" @click="emit('navigate', '/bookkeeping')">
          前往凭证与工资社保核对
        </button>
      </div>
    </article>

    <details class="ws-details-tech">
      <summary>已应用的回写预览哈希（{{ state.data?.applied_previews.length ?? 0 }} 条）</summary>
      <p class="muted">用于超时或断线后只读核查某次预览哈希是否已实际落盘，避免重复提交。</p>
      <ul v-if="state.data?.applied_previews.length" class="etax-hash-list">
        <li v-for="hash in state.data.applied_previews" :key="hash" class="etax-mono">{{ hash }}</li>
      </ul>
      <p v-else class="muted">当前公司尚无已应用的电税回写记录。</p>
    </details>

    <WsModal
      v-if="confirmOpen && state.writebackPreview"
      title="确认将申报回执回写至本地公司记录"
      @close="confirmOpen = false"
    >
      <div class="etax-modal-body">
        <p>本次操作将按锁顺序把已核对的 {{ state.writebackPreview.changes.length }} 项变更写入以下本地文件：</p>
        <ul class="auto-bullet-list">
          <li v-if="touchesTaxFile"><strong>税费记录.json</strong>（写入前以普通文件原子备份原字节，保留既有手工测算与无关月份）</li>
          <li v-if="touchesDeclFile"><strong>做账草稿/申报数据.json</strong>（更新社保明细与防重放回执键，保留既有工资明细）</li>
          <li v-if="!touchesDeclFile"><strong>做账草稿/申报数据.json</strong>（仅登记防重放回执键，不改写社保与工资明细）</li>
        </ul>
        <div class="etax-kv-pair">
          <span class="muted">预览哈希</span>
          <span class="etax-mono">{{ state.writebackPreview.preview_hash }}</span>
        </div>
        <div class="etax-kv-pair">
          <span class="muted">税费版本 / 申报数据摘要</span>
          <span class="etax-mono">rev {{ state.writebackPreview.tax_revision }} · {{ shortHash(state.writebackPreview.declaration_revision, 12, 8) }}</span>
        </div>
        <label class="etax-inline-check">
          <input v-model="confirmChecked" type="checkbox" />
          <span>我已逐项核对变更内容，确认正式申报与缴款均由人工完成，仅同意回写本地记录</span>
        </label>
        <div class="etax-actions">
          <button type="button" class="ghost" @click="confirmOpen = false">取消</button>
          <button
            type="button"
            class="primary"
            :disabled="controlsDisabled || !confirmChecked"
            @click="submitConfirm"
          >
            确认回写本地记录
          </button>
        </div>
      </div>
    </WsModal>
  </div>
</template>
