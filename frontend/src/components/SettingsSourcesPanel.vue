<script setup lang="ts">
import { reactive, ref, watch } from "vue";
import { request } from "../api/client";
import { errorText } from "../format";
import { useCompaniesStore } from "../stores/companies";
import { CONNECTION_LABELS, isSourceRunning, type ServerSource, useSourcesStore } from "../stores/sources";
import { toast } from "../toast";
import WsModal from "./WsModal.vue";

const emit = defineEmits<{
  openConnect: [];
  openSourcePanel: [sourceId: string];
}>();

const sourcesStore = useSourcesStore();
const companiesStore = useCompaniesStore();

interface SourceDraft {
  budgetMb: number;
  companyId: string;
  role: "cost_invoice_dir" | "issued_invoice_dir";
  dirty: boolean;
}

const drafts = reactive<Record<string, SourceDraft>>({});
const busyId = ref("");
const actionError = ref("");
const actionNotice = ref("");
const removeTarget = ref<ServerSource | null>(null);

const BUDGET_PRESETS = [
  { label: "256 MiB", value: 256 },
  { label: "512 MiB", value: 512 },
  { label: "1 GiB", value: 1024 },
  { label: "2 GiB", value: 2048 },
] as const;

function budgetMbOf(source: ServerSource): number {
  return Math.max(64, Math.min(10240, Math.round((source.cache_budget || 512 * 1024 ** 2) / 1024 ** 2)));
}

function syncDrafts(list: readonly ServerSource[]): void {
  const activeIds = new Set(list.map((item) => item.id));
  for (const existingId of Object.keys(drafts)) {
    if (!activeIds.has(existingId)) delete drafts[existingId];
  }
  for (const item of list) {
    const current = drafts[item.id];
    const nextRole = item.binding?.role === "issued_invoice_dir" ? "issued_invoice_dir" : "cost_invoice_dir";
    if (!current || !current.dirty) {
      drafts[item.id] = {
        budgetMb: budgetMbOf(item),
        companyId: item.binding?.company_id ?? "",
        role: nextRole,
        dirty: false,
      };
    }
  }
}

watch(() => sourcesStore.sources, (list) => syncDrafts(list), { immediate: true, deep: true });

function draftOf(source: ServerSource): SourceDraft {
  if (!drafts[source.id]) {
    drafts[source.id] = {
      budgetMb: budgetMbOf(source),
      companyId: source.binding?.company_id ?? "",
      role: source.binding?.role === "issued_invoice_dir" ? "issued_invoice_dir" : "cost_invoice_dir",
      dirty: false,
    };
  }
  return drafts[source.id]!;
}

function setBudget(source: ServerSource, mb: number): void {
  const draft = draftOf(source);
  draft.budgetMb = mb;
  draft.dirty = true;
}

function connectionTone(connection: string): string {
  if (connection === "online") return "pill-ok";
  if (connection === "host_key_changed" || connection === "root_changed" || connection === "auth_required") return "pill-warn";
  return "";
}

async function saveSource(source: ServerSource): Promise<void> {
  if (busyId.value) return;
  const draft = draftOf(source);
  const mb = Math.round(Number(draft.budgetMb));
  if (!Number.isFinite(mb) || mb < 64 || mb > 10240) {
    actionError.value = "单源离线缓存上限须在 64 MiB 到 10240 MiB（10 GiB）之间。";
    return;
  }
  busyId.value = `save:${source.id}`;
  actionError.value = "";
  actionNotice.value = "";
  try {
    const result = await request<{ source: ServerSource }>(`/api/v1/sources/${encodeURIComponent(source.id)}`, {
      method: "PATCH",
      body: {
        revision: source.revision,
        cache_budget: mb * 1024 ** 2,
        binding: draft.companyId ? { company_id: draft.companyId, role: draft.role } : null,
      },
    });
    draft.dirty = false;
    sourcesStore.upsert(result.source);
    sourcesStore.notifyUpdated();
    actionNotice.value = `已保存「${source.name}」的缓存与绑定设置。`;
    toast(`已保存「${source.name}」设置`);
  } catch (cause) {
    actionError.value = errorText(cause) || "保存服务器来源设置失败";
  } finally {
    busyId.value = "";
  }
}

async function confirmFingerprint(source: ServerSource, fingerprint: string): Promise<void> {
  if (busyId.value) return;
  busyId.value = `fp:${source.id}`;
  actionError.value = "";
  actionNotice.value = "";
  try {
    const result = await request<{ source: ServerSource }>(
      `/api/v1/sources/${encodeURIComponent(source.id)}/fingerprint`,
      {
        method: "POST",
        body: { revision: source.revision, fingerprint },
      },
    );
    sourcesStore.upsert(result.source);
    sourcesStore.notifyUpdated();
    actionNotice.value = `已信任「${source.name}」的主机指纹。`;
    toast("已确认主机指纹");
  } catch (cause) {
    actionError.value = errorText(cause) || "确认主机指纹失败";
  } finally {
    busyId.value = "";
  }
}

async function clearCache(source: ServerSource): Promise<void> {
  if (busyId.value) return;
  busyId.value = `cache:${source.id}`;
  actionError.value = "";
  actionNotice.value = "";
  try {
    await request(`/api/v1/sources/${encodeURIComponent(source.id)}/cache`, { method: "DELETE" });
    await sourcesStore.load();
    sourcesStore.notifyUpdated();
    actionNotice.value = `已清空「${source.name}」的本机离线缓存（服务器原文件不受影响）。`;
    toast("已清空离线缓存");
  } catch (cause) {
    actionError.value = errorText(cause) || "清空离线缓存失败";
  } finally {
    busyId.value = "";
  }
}

async function confirmRemoveSource(): Promise<void> {
  const target = removeTarget.value;
  if (!target || busyId.value) return;
  busyId.value = `remove:${target.id}`;
  actionError.value = "";
  actionNotice.value = "";
  try {
    await request(`/api/v1/sources/${encodeURIComponent(target.id)}?revision=${target.revision}`, {
      method: "DELETE",
    });
    sourcesStore.remove(target.id);
    void companiesStore.load();
    removeTarget.value = null;
    actionNotice.value = `已移除来源「${target.name}」及其本机缓存（服务器原文件不受影响）。`;
    toast(`已移除来源「${target.name}」`);
  } catch (cause) {
    actionError.value = errorText(cause) || "移除服务器来源失败";
  } finally {
    busyId.value = "";
  }
}
</script>

<template>
  <section class="settings-panel" aria-label="服务器与缓存">
    <div class="settings-panel__head settings-panel__head--split">
      <div>
        <h3>服务器与缓存</h3>
        <p>集中管理已连接的只读服务器目录（挂载共享 / SFTP）、离线缓存配额与公司归属绑定。</p>
      </div>
      <button type="button" class="primary" @click="emit('openConnect')">添加服务器来源</button>
    </div>

    <p v-if="sourcesStore.loadError" class="banner banner--error" role="alert">读取服务器来源失败：{{ sourcesStore.loadError }}</p>
    <p v-if="actionError" class="banner banner--error" role="alert">{{ actionError }}</p>
    <p v-else-if="actionNotice" class="banner banner--ok" role="status">{{ actionNotice }}</p>

    <div v-if="!sourcesStore.sources.length" class="settings-card">
      <div class="empty-state">
        <b>尚未添加服务器来源</b>
        <span>可连接本机已挂载的局域网 SMB 共享或 SSH/SFTP 目录进行只读浏览、汇总与离线预览，不会改动服务器文件。</span>
      </div>
    </div>

    <article v-for="source in sourcesStore.sources" :key="source.id" class="settings-card">
      <div class="settings-card__head settings-card__head--split">
        <div>
          <div class="settings-title-line">
            <h4>{{ source.name }}</h4>
            <span class="tag">{{ source.protocol === "sftp" ? "SSH / SFTP" : "已挂载共享" }}</span>
            <span class="tag" :class="connectionTone(source.connection)">
              {{ CONNECTION_LABELS[source.connection] || source.connection }}
            </span>
          </div>
          <p class="settings-path" :title="source.root">{{ source.root }}</p>
          <p class="muted">
            已索引 {{ source.entry_count }} 项 · 本机已缓存 {{ source.cached_count }} 项
            <template v-if="source.last_complete_at"> · 最近完成：{{ source.last_complete_at }}</template>
          </p>
        </div>
        <button type="button" class="ghost" @click="emit('openSourcePanel', source.id)">浏览文件</button>
      </div>

      <p v-if="source.error" class="banner banner--error" role="alert">{{ source.error }}</p>

      <div v-if="source.fingerprints.length" class="overview-notice overview-notice--warn" role="status">
        <div class="settings-fp-list">
          <strong>需要核对 SSH 主机指纹</strong>
          <small class="muted">请通过管理员独立渠道核对指纹后再点击信任。</small>
          <div v-for="fp in source.fingerprints" :key="fp" class="settings-fp-row">
            <span class="settings-path">{{ fp }}</span>
            <button
              type="button"
              :disabled="source.fingerprint === fp || isSourceRunning(source) || Boolean(busyId)"
              @click="confirmFingerprint(source, fp)"
            >{{ source.fingerprint === fp ? "已信任" : "核对并信任" }}</button>
          </div>
        </div>
      </div>

      <div class="settings-form-grid">
        <label class="field">
          <span>离线缓存上限（MiB）</span>
          <div class="settings-budget-row">
            <input
              v-model.number="draftOf(source).budgetMb"
              type="number"
              min="64"
              max="10240"
              :disabled="Boolean(busyId) || isSourceRunning(source)"
              @input="draftOf(source).dirty = true"
            >
            <div class="period-segment" role="group" :aria-label="`${source.name} 缓存上限快捷档位`">
              <button
                v-for="preset in BUDGET_PRESETS"
                :key="preset.value"
                type="button"
                :aria-pressed="draftOf(source).budgetMb === preset.value"
                :disabled="Boolean(busyId) || isSourceRunning(source)"
                @click="setBudget(source, preset.value)"
              >{{ preset.label }}</button>
            </div>
          </div>
        </label>
      </div>

      <div class="settings-form-grid">
        <label class="field">
          <span>关联公司（可选）</span>
          <select
            v-model="draftOf(source).companyId"
            :disabled="Boolean(busyId) || isSourceRunning(source)"
            @change="draftOf(source).dirty = true"
          >
            <option value="">暂不绑定公司</option>
            <option v-for="company in companiesStore.companies" :key="company.id" :value="company.id">
              {{ company.name }}
            </option>
          </select>
        </label>
        <label v-if="draftOf(source).companyId" class="field">
          <span>资料角色</span>
          <select
            v-model="draftOf(source).role"
            :disabled="Boolean(busyId) || isSourceRunning(source)"
            @change="draftOf(source).dirty = true"
          >
            <option value="cost_invoice_dir">成本发票</option>
            <option value="issued_invoice_dir">开具发票</option>
          </select>
        </label>
      </div>

      <div class="actions">
        <button
          type="button"
          class="primary"
          :disabled="Boolean(busyId) || isSourceRunning(source) || !draftOf(source).dirty"
          :aria-busy="busyId === `save:${source.id}`"
          @click="saveSource(source)"
        >{{ busyId === `save:${source.id}` ? "保存中…" : "保存来源设置" }}</button>
        <button
          type="button"
          :disabled="Boolean(busyId) || isSourceRunning(source)"
          :aria-busy="busyId === `cache:${source.id}`"
          @click="clearCache(source)"
        >{{ busyId === `cache:${source.id}` ? "清空中…" : "清空离线缓存" }}</button>
        <button
          type="button"
          class="ghost danger"
          :disabled="Boolean(busyId) || isSourceRunning(source)"
          @click="removeTarget = source"
        >移除来源</button>
      </div>
    </article>

    <article class="settings-card">
      <div class="settings-card__head">
        <div>
          <h4>本机解析缓存说明</h4>
          <p>本机发票解析缓存与历史汇总代际由系统按容量边界自动清理回收，不改动源发票文件或手工修订记录。</p>
        </div>
      </div>
    </article>

    <WsModal
      :open="Boolean(removeTarget)"
      title="移除服务器来源"
      :subtitle="removeTarget ? `确定移除「${removeTarget.name}」的来源收藏与本机离线缓存？服务器上的原始文件不会被修改。` : ''"
      :closable="!busyId"
      @close="removeTarget = null"
    >
      <div class="actions">
        <button
          type="button"
          class="danger-fill"
          :disabled="Boolean(busyId)"
          :aria-busy="Boolean(removeTarget && busyId === `remove:${removeTarget.id}`)"
          @click="confirmRemoveSource"
        >{{ busyId ? "移除中…" : "确认移除" }}</button>
        <button type="button" class="ghost" :disabled="Boolean(busyId)" @click="removeTarget = null">取消</button>
      </div>
    </WsModal>
  </section>
</template>
