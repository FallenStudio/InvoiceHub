<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  ETAX_PREFILING_FIELD_LABELS,
  ETAX_PREFILING_FIELD_ORDER,
  ETAX_TAX_LABELS,
  isSha256Hex,
  isValidMonth,
  type EtaxFieldDiff,
} from "../../api/etaxReadonly";
import { useEtax } from "./useEtax";

const emit = defineEmits<{ navigate: [path: string] }>();
const { state, reconcilePrefiling } = useEtax();

const localError = ref("");

const stagedForm = computed(() => state.data?.snapshots.prefiling_form ?? null);
const controlsDisabled = computed(() => state.busy || !!state.locked || state.recoveryRequired);

watch(
  () => stagedForm.value?.period,
  (nextPeriod) => {
    if (nextPeriod && !state.prefilingPeriod) {
      state.prefilingPeriod = nextPeriod;
    }
  },
  { immediate: true },
);

const orderedFields = computed<[string, EtaxFieldDiff][]>(() => {
  const fields = state.prefilingResult?.fields;
  if (!fields) return [];
  const seen = new Set<string>();
  const rows: [string, EtaxFieldDiff][] = [];
  for (const key of ETAX_PREFILING_FIELD_ORDER) {
    if (key in fields) {
      rows.push([key, fields[key]!]);
      seen.add(key);
    }
  }
  for (const [key, value] of Object.entries(fields)) {
    if (!seen.has(key)) rows.push([key, value]);
  }
  return rows;
});

function draftStatusLabel(status: string): string {
  if (status === "generated") return "已生成凭证草稿";
  if (status === "needs_review") return "凭证索引存在异常（待人工复核）";
  return status || "未生成";
}

function fieldStatusLabel(diff: EtaxFieldDiff): string {
  if (diff.status === "matched") return "一致";
  if (diff.status === "different") return "存在分差";
  return "待人工复核";
}

function fieldStatusClass(diff: EtaxFieldDiff): string {
  if (diff.status === "matched") return "pill-ok";
  if (diff.status === "different") return "tag--danger";
  return "pill-warn";
}

function authorityLabel(level: string): string {
  if (level === "A_STATUTE") return "A 级原文";
  if (level === "B_OFFICIAL_QA") return "B 级官方问答";
  if (level === "B_INTERPRETATION") return "B 级官方解读";
  return level || "本地条目";
}

async function runReconcile() {
  localError.value = "";
  const period = state.prefilingPeriod.trim();
  if (!isSha256Hex(state.activeFingerprint.trim())) {
    localError.value = "请先在「主体绑定与快照暂存」绑定有效的 64 位小写十六进制主体指纹。";
    return;
  }
  if (!isValidMonth(period)) {
    localError.value = "核对属期须为 YYYY-MM（例如 2026-06）。";
    return;
  }
  await reconcilePrefiling(period);
}
</script>

<template>
  <div class="etax-section">
    <p v-if="localError" role="alert" class="overview-notice overview-notice--warn">{{ localError }}</p>

    <article class="settings-card">
      <div class="settings-card__head settings-card__head--split">
        <div>
          <h4>申报前逐栏分差对照（只读）</h4>
          <p>将暂存的申报表预填栏次与本公司进销项账簿、抵扣清单及凭证草稿按分比对；缺清单、缺金额或无证据栏次一律保持「未知 / 待核对」，绝不冒零。</p>
        </div>
        <span class="tag" :class="stagedForm ? 'pill-ok' : 'pill-warn'">
          {{ stagedForm ? `已暂存预填表 · ${stagedForm.period} · ${ETAX_TAX_LABELS[stagedForm.tax_type] ?? stagedForm.tax_type}` : "尚未暂存预填表" }}
        </span>
      </div>

      <div class="etax-actions etax-actions--end">
        <label class="etax-inline-field">
          <span>核对属期（YYYY-MM）</span>
          <input
            v-model="state.prefilingPeriod"
            type="month"
            aria-label="申报前核对属期"
            :disabled="controlsDisabled"
          />
        </label>
        <button
          type="button"
          class="primary"
          :disabled="controlsDisabled || !state.prefilingPeriod.trim()"
          @click="runReconcile"
        >
          执行申报前逐栏分差
        </button>
      </div>

      <p v-if="stagedForm && state.prefilingPeriod && stagedForm.period !== state.prefilingPeriod" class="overview-notice overview-notice--warn">
        当前暂存预填表属期为 {{ stagedForm.period }}，与所选属期 {{ state.prefilingPeriod }} 不同；若核对该月请先暂存对应月份的预填快照。
      </p>
    </article>

    <template v-if="state.prefilingResult">
      <div class="banner banner--note auto-redline" role="status">
        <strong>{{ state.prefilingResult.notice }}</strong>
        <span>
          属期 {{ state.prefilingResult.period }} ·
          {{ ETAX_TAX_LABELS[state.prefilingResult.tax_type] ?? state.prefilingResult.tax_type }} ·
          {{ draftStatusLabel(state.prefilingResult.draft_status) }}
        </span>
        <span class="tag" :class="state.prefilingResult.deduction_blocked ? 'tag--danger' : 'pill-warn'">
          {{ state.prefilingResult.deduction_blocked ? "红灯阻断抵扣" : "待人工复核" }}
        </span>
      </div>

      <article
        v-if="state.prefilingResult.deduction_blocked || state.prefilingResult.blockers.length || state.prefilingResult.flags.length"
        class="settings-card etax-card--danger"
        role="alert"
      >
        <div class="settings-card__head settings-card__head--split">
          <div>
            <h4>异常凭证红灯阻断（不可绕过）</h4>
            <p>存在未解除的异常凭证，系统强制阻断进项抵扣核对通过结论；请先人工核实进项税额转出并留存证据。</p>
          </div>
          <span class="tag tag--danger">红灯阻断 · {{ state.prefilingResult.flags.length }} 张</span>
        </div>

        <ul v-if="state.prefilingResult.blockers.length" class="auto-bullet-list etax-danger-list">
          <li v-for="blocker in state.prefilingResult.blockers" :key="blocker.code">
            <strong>{{ blocker.message }}</strong>
          </li>
        </ul>

        <div v-if="state.prefilingResult.flags.length" class="overview-table-wrap">
          <table class="grid" aria-label="异常凭证命中对照表">
            <thead>
              <tr>
                <th>发票号码</th>
                <th>属期</th>
                <th>风险原因</th>
                <th>成本发票目录</th>
                <th>进项抵扣清单</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="flag in state.prefilingResult.flags" :key="flag.invoice_number">
                <td class="etax-mono">{{ flag.invoice_number }}</td>
                <td>{{ flag.period }}</td>
                <td class="etax-wrap-cell">{{ flag.reason }}</td>
                <td>
                  <span class="tag" :class="flag.cost_match ? 'tag--danger' : ''">
                    {{ flag.cost_match ? "已命中成本目录" : "未命中" }}
                  </span>
                </td>
                <td>
                  <span class="tag" :class="flag.deduction_match ? 'tag--danger' : ''">
                    {{ flag.deduction_match ? "已命中抵扣清单" : "未命中" }}
                  </span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <div class="etax-subsection">
          <div class="settings-card__head settings-card__head--split">
            <h5>关联政策参考（{{ state.prefilingResult.cache_hint }}）</h5>
            <button type="button" class="ghost" @click="emit('navigate', '/tax-kb')">打开公开税务知识库</button>
          </div>
          <ul v-if="state.prefilingResult.references.length" class="auto-bullet-list">
            <li v-for="item in state.prefilingResult.references" :key="item.doc_key">
              <strong>{{ item.title }}</strong>
              <span class="muted">（{{ authorityLabel(item.authority_level) }} · {{ item.effective_status || "状态未知" }}）</span>
            </li>
          </ul>
          <p v-else class="muted">本地缓存中暂无「异常凭证」关联条目（本核对严格离线，不自动联网抓取）。</p>
        </div>
      </article>

      <article v-if="state.prefilingResult.warnings.length" class="settings-card">
        <div class="settings-card__head settings-card__head--split">
          <div>
            <h4>数据新鲜度与口径提醒</h4>
            <p>以下目录过期、未建投影或日期未识别问题已合并透出，请勿将过期缓存当作最新账面一致。</p>
          </div>
          <span class="tag pill-warn">{{ state.prefilingResult.warnings.length }} 条提醒</span>
        </div>
        <ul class="auto-bullet-list">
          <li v-for="(warn, idx) in state.prefilingResult.warnings" :key="idx">
            <span>{{ warn.message || warn.code || "存在待核对口径警告" }}</span>
          </li>
        </ul>
      </article>

      <article class="settings-card">
        <div class="settings-card__head">
          <div>
            <h4>逐栏分差明细（电税预填 vs 本地账面）</h4>
            <p>金额均取后端精确 Decimal 文本；任一侧为空时显示「未知 / 待核对」，绝不折算为 0。</p>
          </div>
        </div>

        <div class="overview-table-wrap">
          <table class="grid" aria-label="申报前逐栏分差表">
            <thead>
              <tr>
                <th>申报栏次</th>
                <th class="num">电税预填数</th>
                <th class="num">本地账面数</th>
                <th class="num">差异（预填 − 账面）</th>
                <th>核对结论</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="[fieldKey, row] in orderedFields" :key="fieldKey">
                <td><strong>{{ ETAX_PREFILING_FIELD_LABELS[fieldKey] ?? fieldKey }}</strong></td>
                <td class="num">{{ row.prefiling_value ?? "未知 / 待核对" }}</td>
                <td class="num">{{ row.book_value ?? "未知 / 待核对" }}</td>
                <td class="num" :class="row.status === 'different' ? 'blocked' : ''">
                  {{ row.diff ?? "—" }}
                </td>
                <td>
                  <span class="tag" :class="fieldStatusClass(row)">{{ fieldStatusLabel(row) }}</span>
                  <span
                    v-if="fieldKey === 'deductible_tax' && state.prefilingResult.deduction_blocked"
                    class="tag tag--danger etax-inline-tag"
                  >
                    红灯阻断抵扣
                  </span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </article>
    </template>
  </div>
</template>
