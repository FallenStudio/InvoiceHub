<script setup lang="ts">
import { computed, ref } from "vue";
import type { CompanySubdir, FolderRole } from "../api/types";
import { SUBDIR_STATUS_LABELS } from "../format";
import { effectiveFolderRole } from "../relations";
import { FOLDER_ROLE_GUIDES, STANDARD_FOLDER_ROLES } from "../guides/guideRegistry";
import { useGuideTour } from "../composables/useGuideTour";

type Folder = Pick<CompanySubdir, "key" | "relative_path" | "status" | "hidden" | "source_kind"> & { selection_required?: boolean };
const props = defineProps<{
  folder?: CompanySubdir;
  folders?: Folder[];
  paths?: Record<string, string>;
  bound?: string[];
  draft?: boolean;
  selected?: string[];
  allowOpen?: boolean;
}>();
const emit = defineEmits<{ open: [key: string] }>();
const guideTour = useGuideTour();
const expanded = ref(false);
const choice = ref<FolderRole>("cost_invoice_dir");

const options = STANDARD_FOLDER_ROLES;
const role = computed(() => (props.folder ? effectiveFolderRole(props.folder) : choice.value));
const info = computed(() => FOLDER_ROLE_GUIDES[role.value as FolderRole] ?? FOLDER_ROLE_GUIDES.general);
const slot = computed(() => props.folders?.find((item) => item.key === role.value));
// 查找时按标准用途键定位。自定义同用途目录不替代主目录，草稿路径也不能用于打开文件。
const remote = computed(
  () => props.folder?.source_kind === "server_source" || slot.value?.source_kind === "server_source" || props.bound?.includes(role.value),
);
const location = computed(() => {
  if (slot.value?.selection_required) return "有多个候选，请先选主目录";
  if (props.selected && !props.selected.includes(role.value)) return "本次未勾选，可在登记后补建";
  if (props.paths) return props.paths[role.value]?.trim() || "请填写相对路径";
  return slot.value?.relative_path || info.value.label;
});
const resultText = computed(() => (props.folder?.kind === "custom" ? info.value.customResult : info.value.result));
</script>

<template>
  <div class="guide-inline-row">
    <!-- Note: keep details.folder-guide button list strictly limited to the local open action
         so permission assertions in company-setup.spec.ts stay exact across all modes. -->
    <details class="folder-guide" @toggle="expanded = ($event.target as HTMLDetailsElement).open">
      <summary>{{ folder ? info.file + ' · 怎么放、去哪看？' : '手里的文件放哪里？读取后去哪看？' }}</summary>
      <div v-if="expanded" class="folder-guide__body">
        <div v-if="!folder" class="folder-guide__bar">
          <label>
            <span>手里的资料</span>
            <select v-model="choice" aria-label="选择手里的资料">
              <option v-for="item in options" :key="item.key" :value="item.key">{{ item.file }}</option>
            </select>
          </label>
          <span v-if="!remote" class="folder-guide__target">
            <strong>{{ info.label }}</strong> · {{ draft ? "设置草稿" : paths ? "已保存的本地路径" : slot ? "公司资料夹内" : "标准目录示例" }}
            <span class="mono">「{{ location }}」</span>
            <span v-if="slot?.hidden">（已隐藏，可在目录页恢复显示）</span>
            <span v-else-if="slot && !paths && !slot.selection_required && slot.status !== 'present'">
              （{{ SUBDIR_STATUS_LABELS[slot.status] }}，{{ slot.status === "missing" ? "请先补建或调整对应路径" : "请核对路径" }}）
            </span>
            <button
              v-else-if="allowOpen && slot?.status === 'present' && !draft && !slot.selection_required"
              type="button"
              class="ghost"
              @click="emit('open', role)"
            >查看此目录</button>
          </span>
        </div>

        <div aria-live="polite">
          <p v-if="remote" class="folder-guide__remote">
            「{{ info.label }}」已绑定只读服务器来源。请在服务器来源中检查绑定及最近一次完整汇总。
          </p>
          <template v-else>
            <p v-if="paths && !draft" class="folder-guide__hint">如已绑定服务器，请先在该公司的「资料」核对实际来源。</p>
            <div class="folder-guide__steps">
              <div class="folder-guide__step">
                <span class="folder-guide__step-k">放入与读取</span>
                <span>{{ info.how }}</span>
              </div>
              <div class="folder-guide__step">
                <span class="folder-guide__step-k">核对与去向</span>
                <span>{{ resultText }}</span>
              </div>
            </div>
            <p v-if="folder?.kind !== 'custom' && (role === 'cost_invoice_dir' || role === 'issued_invoice_dir')" class="folder-guide__hint">
              「当前筛选合计」显示含税金额。和总览对照时，请先对齐月份与筛选条件，再看账簿的「不含税」列。
            </p>
          </template>
        </div>
      </div>
    </details>
    <button
      type="button"
      class="guide-inline-atlas-link"
      @click="guideTour.openAtlas('data')"
    >全系统图解 →</button>
  </div>
</template>

<style scoped>
.folder-guide { min-width: 0; font-size: 13px; line-height: 1.55; color: var(--text); overflow-wrap: anywhere; }
.folder-guide summary { cursor: pointer; font-weight: 550; }
.folder-guide__body {
  padding: 10px 12px;
  margin-top: 6px;
  background: var(--surface-2);
  border: 1px solid var(--line);
  border-radius: 6px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.folder-guide__bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 12px;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--line);
}
.folder-guide label { display: inline-flex; align-items: center; flex-wrap: wrap; gap: 6px; }
.folder-guide select { max-width: 100%; min-width: 0; font-size: inherit; }
.folder-guide__target { display: inline-flex; align-items: center; flex-wrap: wrap; gap: 4px; }
.folder-guide__target button { margin-inline-start: 6px; }
.folder-guide__steps {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}
.folder-guide__step {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}
.folder-guide__step-k {
  font-weight: 600;
  color: var(--text);
}
.folder-guide__remote,
.folder-guide__hint {
  margin: 0;
  color: var(--muted);
}
@media (max-width: 640px) {
  .folder-guide__steps {
    grid-template-columns: 1fr;
  }
}
</style>
