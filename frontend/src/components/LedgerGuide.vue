<script setup lang="ts">
import type { LedgerPayload } from "../api/types";
import { FRESHNESS_LABELS, ledgerSourceGap, ledgerSourceHint } from "../format";
import { useGuideTour } from "../composables/useGuideTour";

const props = defineProps<{ ledger: LedgerPayload }>();
const guideTour = useGuideTour();

const directions = [
  { key: "input" as const, role: "进项", defaultLabel: "成本发票" },
  { key: "output" as const, role: "销项", defaultLabel: "开具发票" },
] as const;

function sourceDisplayName(key: "input" | "output", defaultLabel: string): string {
  const src = props.ledger.sources?.[key];
  const raw = src?.source_name || src?.relative_path || "";
  if (!raw) return "路径待确认";
  return raw;
}

function showExtraPath(key: "input" | "output", defaultLabel: string): boolean {
  const name = sourceDisplayName(key, defaultLabel);
  return name !== defaultLabel;
}

function excludedCount(key: "input" | "output"): number | null {
  if (!props.ledger.excluded) return null;
  return props.ledger.excluded.filter((item) => item.direction === key).length;
}

function undatedCount(key: "input" | "output"): number | null {
  const count = props.ledger.undated?.[key]?.count;
  return typeof count === "number" ? count : null;
}

function mergedCount(key: "input" | "output"): number | null {
  const count = props.ledger.merged_copies?.[key];
  return typeof count === "number" ? count : null;
}
</script>

<template>
  <div class="guide-inline-row">
    <details class="ledger-guide">
      <summary>票面差额怎么算？为什么文件数和张数不同？</summary>
      <div class="ledger-guide__body">
        <div class="ledger-guide__formula">
          <strong>票面差额 = 销项不含税金额 − 进项不含税金额</strong>
          <span>负数发票冲减对应方向，仅供核对，非利润或应纳税额；列表「当前筛选合计」含税，对照请看账簿不含税列。</span>
        </div>

        <div class="ledger-guide__sources">
          <div v-for="dir in directions" :key="dir.key" class="ledger-guide__source">
            <div class="ledger-guide__source-head">
              <strong>{{ dir.role }} · {{ dir.defaultLabel }}</strong>
              <span v-if="showExtraPath(dir.key, dir.defaultLabel)" class="ledger-guide__path">
                {{ sourceDisplayName(dir.key, dir.defaultLabel) }}
              </span>
              <span v-if="ledger.sources?.[dir.key]?.freshness" class="ledger-guide__state">
                {{ ledgerSourceHint(ledger.sources[dir.key]) || FRESHNESS_LABELS[ledger.sources[dir.key].freshness.state] }}
              </span>
              <span v-if="ledger.sources?.[dir.key]?.projection?.summary_updated_at" class="ledger-guide__time">
                汇总于 {{ ledger.sources[dir.key].projection.summary_updated_at }}
              </span>
            </div>

            <div v-if="ledgerSourceGap(ledger.sources?.[dir.key]) || ledger.totals[dir.key].count == null" class="ledger-guide__gap">
              {{ ledger.sources?.[dir.key]?.source_kind === "server_source" ? "请在服务器来源中核对绑定与完整汇总。" : "请到资料目录检查路径并读取发票，暂不能确定张数。" }}
            </div>
            <div v-else class="ledger-guide__stats">
              <span>本次合计 {{ ledger.totals[dir.key].count }} 张</span>
              <span v-if="excludedCount(dir.key) !== 0"> · 金额待核 {{ excludedCount(dir.key) ?? "—" }} 张</span>
              <span v-if="undatedCount(dir.key) !== 0"> · 日期未识别 {{ undatedCount(dir.key) ?? "—" }} 张</span>
              <span v-if="mergedCount(dir.key) !== 0"> · 全目录已合并副本 {{ mergedCount(dir.key) ?? "—" }} 份</span>
            </div>
          </div>
        </div>

        <p class="ledger-guide__foot">
          仅计成本与开具两个主来源（不含报销、自定义、抵扣与回单），同票多格式只计一次；异常票请到「资料 → 发票账簿 → 未计入的发票」核对。
        </p>
      </div>
    </details>
    <button
      type="button"
      class="guide-inline-atlas-link"
      @click="guideTour.openAtlas('overview')"
    >全系统图解 →</button>
  </div>
</template>

<style scoped>
.ledger-guide { min-width: 0; font-size: 13px; line-height: 1.55; color: var(--text); overflow-wrap: anywhere; }
.ledger-guide summary { cursor: pointer; font-weight: 550; }
.ledger-guide__body {
  margin-top: 6px;
  padding: 10px 12px;
  background: var(--surface-2);
  border: 1px solid var(--line);
  border-radius: 6px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.ledger-guide__formula {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--line);
}
.ledger-guide__formula span {
  color: var(--muted);
}
.ledger-guide__sources {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}
.ledger-guide__source {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}
.ledger-guide__source-head {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 4px 6px;
}
.ledger-guide__path,
.ledger-guide__state,
.ledger-guide__time {
  color: var(--muted);
}
.ledger-guide__stats {
  font-variant-numeric: tabular-nums;
  color: var(--text);
}
.ledger-guide__gap,
.ledger-guide__foot {
  margin: 0;
  color: var(--muted);
}
@media (max-width: 640px) {
  .ledger-guide__sources {
    grid-template-columns: 1fr;
  }
}
</style>
