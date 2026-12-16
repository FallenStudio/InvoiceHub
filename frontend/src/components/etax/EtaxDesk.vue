<script setup lang="ts">
import { computed, provide, ref } from "vue";
import { shortHash } from "../../api/etaxReadonly";
import EtaxPrefilingPanel from "./EtaxPrefilingPanel.vue";
import EtaxSnapshotsPanel from "./EtaxSnapshotsPanel.vue";
import EtaxWritebackPanel from "./EtaxWritebackPanel.vue";
import { createEtaxController, etaxKey } from "./useEtax";

const props = defineProps<{ companyId: string; companyName: string }>();
const emit = defineEmits<{ navigate: [path: string] }>();

const controller = createEtaxController(props.companyId);
provide(etaxKey, controller);
const { state, run, start, loadState, recover, acknowledgeRecovery } = controller;

const activeTab = ref<"snapshots" | "prefiling" | "writeback">("snapshots");

const stagedKindCount = computed(() => Object.keys(state.data?.snapshots ?? {}).length);
const unresolvedAbnormalCount = computed(
  () => (state.data?.snapshots.abnormal_invoices ?? []).filter((row) => !row.resolved).length,
);

const lockedActionLabel = computed(() => {
  if (state.locked === "bind") return "主体指纹绑定";
  if (state.locked === "snapshots") return "快照暂存";
  if (state.locked === "confirm") return "申报回执确认回写";
  return "本地写入";
});

void run(start);
</script>

<template>
  <section class="etax-desk" :aria-busy="state.busy" aria-label="本公司电税只读核对工作台">
    <p v-if="state.remote" class="overview-notice">
      服务器来源只读，电税只读暂存与确认回写仅支持本地公司。
    </p>

    <template v-else>
      <div class="etax-kpis">
        <div class="overview-kpi" :class="state.data?.subject_fingerprint ? 'overview-kpi--key' : ''">
          <span class="overview-kpi__label">主体绑定与版本</span>
          <strong class="overview-kpi__value">
            {{ state.data?.subject_fingerprint ? `版本 ${state.data.revision}` : "未绑定" }}
          </strong>
          <small class="overview-kpi__note etax-mono etax-kpi-hash">
            {{ state.data?.subject_fingerprint ? shortHash(state.data.subject_fingerprint, 8, 4) : "需先绑定 64 位主体指纹" }}
          </small>
        </div>

        <div class="overview-kpi">
          <span class="overview-kpi__label">已暂存只读快照</span>
          <strong class="overview-kpi__value">{{ stagedKindCount }} / 7</strong>
          <small class="overview-kpi__note">按种类增量保存，本公司隔离</small>
        </div>

        <div class="overview-kpi">
          <span class="overview-kpi__label">异常凭证红灯</span>
          <strong class="overview-kpi__value" :class="unresolvedAbnormalCount ? 'blocked' : ''">
            {{ unresolvedAbnormalCount }}
          </strong>
          <small class="overview-kpi__note">
            {{ unresolvedAbnormalCount ? "未解除红灯，阻断抵扣" : "无未解除异常凭证" }}
          </small>
        </div>

        <div class="overview-kpi">
          <span class="overview-kpi__label">已应用回写回执</span>
          <strong class="overview-kpi__value">{{ state.data?.applied_previews.length ?? 0 }}</strong>
          <small class="overview-kpi__note">重复应用将被后端 409 拒绝</small>
        </div>
      </div>

      <div v-if="state.busy" role="status" class="muted">正在与本地电税服务通信…</div>

      <div v-if="state.error" role="alert" class="overview-notice overview-notice--warn">
        {{ state.error }}
      </div>

      <article v-if="state.recoveryRequired" class="settings-card etax-card--danger" role="alert">
        <div class="settings-card__head settings-card__head--split">
          <div>
            <h4>检测到上次电税回写中断残留（已锁定全部写入）</h4>
            <p>后端发现未清理的回写中断标志，已自动阻止一切写操作，防止盲目重放造成数据错乱。</p>
          </div>
          <span class="tag tag--danger">需人工核对恢复</span>
        </div>
        <ul class="auto-bullet-list">
          <li>请先人工检查本公司 <strong>做账草稿/.电税回写中.json</strong> 记录的前后哈希。</li>
          <li>核对 <strong>税费记录.json</strong>、<strong>做账草稿/申报数据.json</strong> 与公司根目录可能留存的 <strong>.电税原税费记录.bak</strong> 原字节备份是否一致。</li>
          <li>确认文件一致并人工清理残留标志后，点击下方只读按钮重新检查状态。</li>
        </ul>
        <div class="etax-actions">
          <button type="button" class="primary" :disabled="state.busy" @click="run(() => loadState(false))">
            重新检查本地状态
          </button>
        </div>
      </article>

      <article v-if="state.locked && !state.recoveryRequired" class="settings-card etax-card--warn" role="alert">
        <div class="settings-card__head settings-card__head--split">
          <div>
            <h4>{{ lockedActionLabel }}发生冲突或结果未知，已锁定写入</h4>
            <p>系统绝不自动重发写请求；请通过只读查询确认本地最新状态并人工核对后再解除锁定。</p>
          </div>
          <span class="tag pill-warn">只读恢复模式</span>
        </div>

        <div v-if="state.checked" class="etax-recovery-result">
          <p v-if="state.locked === 'confirm' && state.pendingPreviewHash">
            <strong v-if="state.appliedOnReadback === true">
              只读核查结论：该预览哈希（{{ shortHash(state.pendingPreviewHash, 12, 8) }}）已出现在本地已应用回执中，说明回写已落盘，切勿重放。
            </strong>
            <strong v-else>
              只读核查结论：本地已应用回执中未查到预览哈希（{{ shortHash(state.pendingPreviewHash, 12, 8) }}），请核对本地税费记录与申报数据后再决定是否重新预演。
            </strong>
          </p>
          <p v-else>
            当前本地只读状态：暂存版本 <strong>{{ state.data?.revision ?? 0 }}</strong>，
            绑定指纹 <span class="etax-mono">{{ shortHash(state.data?.subject_fingerprint, 12, 8) }}</span>，
            已暂存 {{ stagedKindCount }} / 7 类快照。
          </p>
        </div>
        <p v-else class="muted">尚未读回最新本地状态，请点击「只读重查状态」。</p>

        <div class="etax-actions">
          <button type="button" class="ghost" :disabled="state.busy" @click="run(recover)">
            只读重查状态
          </button>
          <button v-if="state.checked" type="button" class="primary" :disabled="state.busy" @click="acknowledgeRecovery">
            已核对，解除写入锁定
          </button>
        </div>
      </article>

      <div class="etax-tabs-bar">
        <div class="tabs" role="tablist" aria-label="电税只读核对步骤">
          <button
            type="button"
            role="tab"
            :aria-selected="activeTab === 'snapshots'"
            @click="activeTab = 'snapshots'"
          >
            1 · 主体绑定与快照暂存
          </button>
          <button
            type="button"
            role="tab"
            :aria-selected="activeTab === 'prefiling'"
            @click="activeTab = 'prefiling'"
          >
            2 · 申报前逐栏分差
          </button>
          <button
            type="button"
            role="tab"
            :aria-selected="activeTab === 'writeback'"
            @click="activeTab = 'writeback'"
          >
            3 · 申报后回执回写
          </button>
        </div>
        <button type="button" class="ghost" :disabled="state.busy" @click="run(() => loadState(false))">
          刷新本地状态
        </button>
      </div>

      <!-- Preserve unsaved offline JSON/form drafts across step tabs via v-show. -->
      <div v-show="activeTab === 'snapshots'">
        <EtaxSnapshotsPanel :company-name="companyName" />
      </div>
      <div v-show="activeTab === 'prefiling'">
        <EtaxPrefilingPanel @navigate="emit('navigate', $event)" />
      </div>
      <div v-show="activeTab === 'writeback'">
        <EtaxWritebackPanel @navigate="emit('navigate', $event)" />
      </div>
    </template>
  </section>
</template>

<style>
.etax-desk,
.etax-section,
.etax-form-stack,
.etax-modal-body {
  display: grid;
  gap: 14px;
  min-width: 0;
  grid-template-columns: minmax(0, 1fr);
  overflow-wrap: anywhere;
}

.etax-kpis {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(180px, 100%), 1fr));
  gap: 12px;
}

.etax-tabs-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

/* Override later prototype.css .tabs margin-bottom and enable narrow-screen horizontal scroll. */
.etax-desk .etax-tabs-bar .tabs {
  margin-bottom: 0;
  flex: 1 1 auto;
  overflow-x: auto;
  max-width: 100%;
  flex-wrap: nowrap;
}

.etax-desk .etax-tabs-bar .tabs [role="tab"] {
  flex: 0 0 auto;
  white-space: nowrap;
}

.etax-desk .settings-card__head--split > div:not(.period-segment),
.auto-subview .settings-card__head--split > div:not(.period-segment) {
  flex: 1 1 240px;
  min-width: 0;
}

.etax-desk .settings-card__head--split > .period-segment {
  flex: 0 1 auto;
  max-width: 100%;
  overflow-x: auto;
}

.etax-kpi-hash {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.etax-fields {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(185px, 100%), 1fr));
  gap: 10px;
  align-items: end;
}

.etax-fields label,
.etax-field-block,
.etax-inline-field {
  display: grid;
  gap: 4px;
  font-size: 13px;
  color: var(--muted);
  min-width: 0;
}

.etax-desk :is(input:not([type="checkbox"]):not([type="file"]), select, textarea) {
  width: 100%;
  min-width: 0;
  min-height: 36px;
  padding: 6px 8px;
  color: var(--text);
  background: var(--surface);
  border: 1px solid var(--line-strong);
  border-radius: 4px;
}

.etax-desk textarea {
  min-height: 84px;
  resize: vertical;
  font-family: Consolas, "SFMono-Regular", monospace;
  font-size: 12.5px;
}

.etax-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}

.etax-actions--end {
  align-items: end;
}

.etax-bind-summary {
  padding: 10px 12px;
  border: 1px solid var(--line);
  border-radius: 4px;
  background: var(--surface-2);
}

.etax-divider {
  border-top: 1px solid var(--line);
}

.etax-subsection {
  display: grid;
  gap: 10px;
  padding-top: 12px;
  border-top: 1px solid var(--line);
  min-width: 0;
}

.etax-subsection h5 {
  margin: 0;
  font-size: 14px;
  font-weight: 700;
}

.etax-row-card {
  padding: 12px;
  border: 1px solid var(--line);
  border-radius: 4px;
  background: var(--surface-2);
  display: grid;
  gap: 10px;
  min-width: 0;
}

.etax-inline-check {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  font-size: 13px;
  color: var(--text);
  cursor: pointer;
}

.etax-inline-check input[type="checkbox"] {
  flex: none;
  margin-top: 3px;
}

.etax-file-btn {
  position: relative;
  display: inline-flex;
  align-items: center;
  min-height: 36px;
  padding: 0 12px;
  border: 1px solid var(--line-strong);
  border-radius: 4px;
  background: var(--surface);
  color: var(--text);
  font-size: 13px;
  cursor: pointer;
}

.etax-file-btn:focus-within {
  outline: 3px solid #e96c51;
  outline-offset: 1px;
}

.etax-file-btn:has(input:disabled) {
  opacity: 0.45;
  cursor: default;
  pointer-events: none;
}

.etax-file-btn input[type="file"] {
  position: absolute;
  width: 1px;
  height: 1px;
  opacity: 0;
  pointer-events: none;
}

.etax-mono {
  font-family: Consolas, "SFMono-Regular", monospace;
  font-size: 12.5px;
  overflow-wrap: anywhere;
}

.etax-desk .num {
  text-align: right;
  font-variant-numeric: tabular-nums;
}

.etax-desk .overview-table-wrap {
  overflow: auto;
  position: relative;
}

.etax-desk .grid {
  width: 100%;
  white-space: nowrap;
}

.etax-desk .grid .num + :not(.num) {
  padding-left: 20px;
}

.etax-wrap-cell {
  white-space: normal;
  min-width: 180px;
}

.etax-desk .blocked {
  color: var(--red);
  font-weight: 700;
}

.etax-inline-tag {
  margin-left: 6px;
}

.etax-desk .settings-card.etax-card--danger {
  border-color: var(--red);
}

.etax-desk .settings-card.etax-card--warn {
  border-color: var(--amber);
}

.etax-desk .auto-bullet-list.etax-danger-list {
  color: var(--red);
}

/* Explicit token-based disabled primary state avoids washed-out opacity over dark/light surfaces.
 * #app prefix beats prototype.css #app button.primary (1,1,1) specificity. */
#app .etax-desk button.primary:disabled,
.ws-modal .etax-modal-body button.primary:disabled {
  opacity: 1;
  background: var(--surface-2);
  color: var(--muted);
  border-color: var(--line);
}

.etax-digest-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(220px, 100%), 1fr));
  gap: 10px;
  align-items: start;
  padding: 10px 12px;
  border: 1px solid var(--line);
  border-radius: 4px;
  background: var(--surface-2);
}

.etax-kv-pair {
  display: grid;
  gap: 2px;
  align-content: start;
  min-width: 0;
  font-size: 12.5px;
}

.etax-kv-row {
  display: grid;
  gap: 4px;
  font-size: 12.5px;
}

.etax-recovery-result p {
  margin: 0;
  font-size: 13px;
}

.etax-hash-list {
  margin: 8px 0 0;
  padding-left: 18px;
  display: grid;
  gap: 4px;
}

@media (max-width: 640px) {
  .etax-kpis {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .etax-desk .etax-tabs-bar .tabs [role="tab"] {
    padding: 8px 10px;
  }
}
</style>
