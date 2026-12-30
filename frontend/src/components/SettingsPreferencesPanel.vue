<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { request } from "../api/client";
import type { PreferencesData, PreferencesPayload, SettingsPayload } from "../api/types";
import { errorText } from "../format";
import {
  DIR_KEY_LABELS,
  INVOICE_COLUMN_LABELS,
  normalizeSettingsPreferences,
  shutdownBehaviorLabel,
} from "../settingsHelpers";
import { SIDEBAR_DEFAULT, useWorkspaceStore } from "../stores/workspace";
import { toast } from "../toast";
import {
  BODY_FONT_PRESETS,
  BODY_FONT_SIZES,
  loadTypographyPreferences,
  saveTypographyPreferences,
  type BodyFontPreset,
  type BodyFontSize,
  type TypographyPreferences,
} from "../typography";
import WsInfoTip from "./WsInfoTip.vue";

const props = defineProps<{
  preferencesPayload: PreferencesPayload | null;
  settings: SettingsPayload | null;
  error?: string;
}>();
const emit = defineEmits<{ updated: [payload: PreferencesPayload] }>();

const workspace = useWorkspaceStore();

const prefs = computed<PreferencesData>(() =>
  normalizeSettingsPreferences(props.preferencesPayload?.preferences ?? props.settings?.preferences),
);
const desktopAvailable = computed(() => Boolean(props.preferencesPayload?.allowed?.desktop_available));

const busy = ref("");
const actionError = ref("");
const typography = ref<TypographyPreferences>(loadTypographyPreferences());
const customFontDraft = ref(typography.value.customFont);

const typographyCustomized = computed(
  () => typography.value.preset !== "default" || typography.value.size !== 14 || Boolean(typography.value.customFont),
);

function setBodyFontPreset(preset: BodyFontPreset): void {
  if (typography.value.preset === preset) return;
  typography.value = saveTypographyPreferences({ ...typography.value, preset });
  const label = BODY_FONT_PRESETS.find((item) => item.id === preset)?.label ?? preset;
  toast(`系统正文字体已切换为：${label}`);
}

function setBodyFontSize(size: BodyFontSize): void {
  if (typography.value.size === size) return;
  typography.value = saveTypographyPreferences({ ...typography.value, size });
  toast(`系统正文字号已设为 ${size}px`);
}

function applyCustomFont(): void {
  const next = saveTypographyPreferences({ ...typography.value, customFont: customFontDraft.value });
  typography.value = next;
  customFontDraft.value = next.customFont;
  toast(next.customFont ? `已优先使用本机字体「${next.customFont}」` : "已清除自定义字体，恢复所选预设");
}

function resetTypography(): void {
  typography.value = saveTypographyPreferences({ preset: "default", customFont: "", size: 14 });
  customFontDraft.value = "";
  toast("已恢复系统默认正文字体与 14px 标准字号");
}

watch(
  () => prefs.value.long_path_display,
  (next) => {
    document.documentElement.dataset.longPathDisplay = next;
  },
  { immediate: true },
);

const hiddenColumnGroups = computed(() =>
  Object.entries(workspace.hiddenInvoiceColumns)
    .filter(([, cols]) => cols.length > 0)
    .map(([dirKey, cols]) => ({
      dirKey,
      dirLabel: DIR_KEY_LABELS[dirKey] || dirKey,
      columns: cols.map((col) => INVOICE_COLUMN_LABELS[col] || col),
    })),
);

const sidebarCustomized = computed(
  () => workspace.sidebarWidth !== SIDEBAR_DEFAULT || workspace.pins.length > 0,
);

function labelDocumentStrategy(value: PreferencesData["document_export_existing_strategy"]): string {
  if (value === "copy") return "直接导出副本";
  if (value === "open") return "打开已有文件";
  return "提示选择";
}

async function savePatch(
  patch: Partial<PreferencesData>,
  busyKey: string,
  successMessage: string,
): Promise<void> {
  if (busy.value) return;
  busy.value = busyKey;
  actionError.value = "";
  try {
    const payload = await request<PreferencesPayload>("/api/v1/preferences", {
      method: "PUT",
      body: patch,
    });
    emit("updated", payload);
    toast(successMessage);
  } catch (cause) {
    actionError.value = errorText(cause) || "偏好保存失败";
  } finally {
    busy.value = "";
  }
}

function toggleStickyHScroll(enabled: boolean): void {
  if (workspace.stickyHScroll === enabled) return;
  workspace.setStickyHScroll(enabled);
  toast(enabled ? "已开启底部常驻横向滚动条" : "已关闭底部常驻横向滚动条");
}

function restoreColumnsFor(dirKey: string, label: string): void {
  workspace.resetInvoiceColumns(dirKey);
  toast(`已恢复「${label}」的全部列表列`);
}

function restoreAllColumns(): void {
  workspace.resetAllInvoiceColumns();
  toast("已恢复全部目录的隐藏列表列");
}

function resetSidebar(): void {
  workspace.resetSidebarLayout();
  toast("已恢复默认侧栏宽度并清空置顶项");
}
</script>

<template>
  <section class="settings-panel" aria-label="界面与偏好">
    <div class="settings-panel__head">
      <h3>界面与偏好 <WsInfoTip text="调整界面展示、工作区布局和默认交互行为，不影响发票汇总或财务数据。" label="界面与偏好说明" /></h3>
    </div>

    <p v-if="error" class="banner banner--error" role="alert">读取偏好失败：{{ error }}</p>
    <p v-if="actionError" class="banner banner--error" role="alert">{{ actionError }}</p>

    <article class="settings-card" aria-label="系统正文字体与字号">
      <div class="settings-card__head settings-card__head--split">
        <div>
          <h4>系统正文字体与字号 <WsInfoTip text="仅调整当前浏览器的正文阅读字体与基准字号，不影响原始票据预览、导出报表或皮肤装饰标题。" label="系统正文字体说明" /></h4>
          <p>支持在所有皮肤下实时生效，数字列始终保持等宽对齐。</p>
        </div>
        <button type="button" class="ghost" :disabled="!typographyCustomized" @click="resetTypography">恢复默认字体</button>
      </div>

      <div class="settings-inline-pref">
        <div>
          <strong>正文字体预设</strong>
          <small class="muted">{{ BODY_FONT_PRESETS.find((item) => item.id === typography.preset)?.description }}</small>
        </div>
        <div class="period-segment" role="group" aria-label="系统正文字体预设">
          <button
            v-for="item in BODY_FONT_PRESETS"
            :key="item.id"
            type="button"
            :aria-pressed="typography.preset === item.id"
            @click="setBodyFontPreset(item.id)"
          >{{ item.label }}</button>
        </div>
      </div>

      <div class="settings-inline-pref">
        <div>
          <strong>正文字号</strong>
          <small class="muted">同步调节正文、侧栏与工作区主要内容阅读大小。</small>
        </div>
        <div class="period-segment" role="group" aria-label="系统正文字号">
          <button
            v-for="item in BODY_FONT_SIZES"
            :key="item.value"
            type="button"
            :aria-pressed="typography.size === item.value"
            @click="setBodyFontSize(item.value)"
          >{{ item.label }}</button>
        </div>
      </div>

      <div class="settings-inline-pref settings-inline-pref--stack">
        <div class="settings-inline-pref__row">
          <div>
            <strong>自定义本机字体（可选）</strong>
            <small class="muted">填写本机已安装的字体名（如 MiSans、HarmonyOS Sans SC、霞鹜文楷），留空则使用上方预设。</small>
          </div>
          <div class="settings-font-custom">
            <input
              v-model="customFontDraft"
              type="text"
              aria-label="自定义本机字体名称"
              placeholder="例如：PingFang SC 或 MiSans"
              @keydown.enter.prevent="applyCustomFont"
            >
            <button type="button" @click="applyCustomFont">应用</button>
          </div>
        </div>
        <div class="settings-font-preview" aria-label="字体实时预览">
          <span>预览示例：示例贸易有限公司 · 销项票面不含税金额</span>
          <strong>¥128,450.00</strong>
        </div>
      </div>
    </article>

    <article class="settings-card">
      <div class="settings-card__head">
        <div>
          <h4>底部常驻横向滚动条 <WsInfoTip text="宽表格底部超出屏幕时，在窗口底部停靠一条快捷横向滚动条；表格滚动到底部后自动隐藏。" label="横向滚动条说明" /></h4>
        </div>
      </div>
      <div class="period-segment" role="group" aria-label="底部常驻横向滚动条开关">
        <button
          type="button"
          :aria-pressed="workspace.stickyHScroll === true"
          @click="toggleStickyHScroll(true)"
        >开启</button>
        <button
          type="button"
          :aria-pressed="workspace.stickyHScroll === false"
          @click="toggleStickyHScroll(false)"
        >关闭</button>
      </div>
    </article>

    <article class="settings-card">
      <div class="settings-card__head">
        <div>
          <h4>长路径显示与表格窗口 <WsInfoTip text="控制长文件路径展示方式与成本页默认显示行数（不裁剪真实数据或复制结果）。" label="长路径与表格窗口说明" /></h4>
        </div>
      </div>
      <div class="settings-inline-pref">
        <div>
          <strong>长路径显示 <WsInfoTip text="默认单行裁切，悬停查看完整路径。" label="长路径说明" /></strong>
        </div>
        <div class="period-segment" role="group" aria-label="长路径显示偏好">
          <button
            type="button"
            :aria-pressed="prefs.long_path_display === 'truncate-hover-scroll'"
            :disabled="Boolean(busy)"
            :aria-busy="busy === 'longPath:truncate-hover-scroll'"
            @click="prefs.long_path_display !== 'truncate-hover-scroll' && savePatch({ long_path_display: 'truncate-hover-scroll' }, 'longPath:truncate-hover-scroll', '长路径显示已设为：裁切并悬停滚动')"
          >裁切并悬停滚动</button>
          <button
            type="button"
            :aria-pressed="prefs.long_path_display === 'wrap'"
            :disabled="Boolean(busy)"
            :aria-busy="busy === 'longPath:wrap'"
            @click="prefs.long_path_display !== 'wrap' && savePatch({ long_path_display: 'wrap' }, 'longPath:wrap', '长路径显示已设为：自动换行')"
          >自动换行</button>
        </div>
      </div>

      <div class="settings-inline-pref">
        <div>
          <strong>成本页默认显示行数 <WsInfoTip text="控制表格默认可视高度。" label="成本页显示行数说明" /></strong>
        </div>
        <div class="period-segment" role="group" aria-label="成本页默认显示行数">
          <button
            v-for="limit in [30, 60, 100]"
            :key="limit"
            type="button"
            :aria-pressed="prefs.cost_row_limit === limit"
            :disabled="Boolean(busy)"
            :aria-busy="busy === `row:${limit}`"
            @click="prefs.cost_row_limit !== limit && savePatch({ cost_row_limit: limit }, `row:${limit}`, `成本页默认显示行数已设为 ${limit}`)"
          >{{ limit }} 行</button>
        </div>
      </div>
    </article>

    <article class="settings-card">
      <div class="settings-card__head">
        <div>
          <h4>工作区布局与列表列恢复 <WsInfoTip text="管理本浏览器保存的发票隐藏列、左侧栏宽度与置顶项，一键恢复默认状态。" label="工作区布局说明" /></h4>
        </div>
      </div>

      <div class="settings-inline-pref">
        <div>
          <strong>左侧栏布局</strong>
          <small class="muted">当前宽度 {{ workspace.sidebarWidth }} px · 已置顶 {{ workspace.pins.length }} 项</small>
        </div>
        <button type="button" :disabled="!sidebarCustomized" @click="resetSidebar">恢复默认侧栏布局</button>
      </div>

      <div class="settings-inline-pref settings-inline-pref--stack">
        <div class="settings-inline-pref__row">
          <div>
            <strong>发票列表已隐藏的列</strong>
            <small class="muted">
              {{ hiddenColumnGroups.length ? `共有 ${hiddenColumnGroups.length} 类目录隐藏了部分列` : "当前所有目录均显示全部默认列" }}
            </small>
          </div>
          <button v-if="hiddenColumnGroups.length" type="button" @click="restoreAllColumns">恢复全部隐藏列</button>
        </div>
        <ul v-if="hiddenColumnGroups.length" class="settings-compact-list" aria-label="已隐藏列清单">
          <li v-for="group in hiddenColumnGroups" :key="group.dirKey" class="settings-compact-list__item">
            <div>
              <strong>{{ group.dirLabel }}</strong>
              <span class="muted">已隐藏：{{ group.columns.join("、") }}</span>
            </div>
            <button type="button" class="ghost" @click="restoreColumnsFor(group.dirKey, group.dirLabel)">恢复</button>
          </li>
        </ul>
      </div>
    </article>

    <article class="settings-card">
      <div class="settings-card__head">
        <div>
          <h4>单据导出、启动与关闭行为 <WsInfoTip text="配置重复导出单据时的默认动作、下次启动入口以及系统关闭方式。" label="单据与启停说明" /></h4>
        </div>
      </div>

      <div class="settings-inline-pref">
        <div>
          <strong>已导出单据处理 <WsInfoTip text="重复导出同一张发票的出入库单时的默认处理。" label="已导出单据处理说明" /></strong>
        </div>
        <div class="period-segment" role="group" aria-label="已导出单据处理偏好">
          <button
            v-for="item in ([['prompt', '提示选择'], ['copy', '导出副本'], ['open', '打开已有文件']] as const)"
            :key="item[0]"
            type="button"
            :aria-pressed="prefs.document_export_existing_strategy === item[0]"
            :disabled="Boolean(busy)"
            :aria-busy="busy === `doc:${item[0]}`"
            @click="prefs.document_export_existing_strategy !== item[0] && savePatch({ document_export_existing_strategy: item[0] }, `doc:${item[0]}`, `已导出单据处理已设为：${labelDocumentStrategy(item[0])}`)"
          >{{ item[1] }}</button>
        </div>
      </div>

      <div class="settings-inline-pref">
        <div>
          <strong>系统关闭方式</strong>
          <small class="muted">在关闭弹窗勾选“记住本次选择”后，可在此随时改回每次询问。</small>
        </div>
        <div class="period-segment" role="group" aria-label="系统关闭方式偏好">
          <button
            v-for="item in ([['ask', '每次询问'], ['keep_monitor', '保留监控'], ['stop_monitor', '同时停止监控']] as const)"
            :key="item[0]"
            type="button"
            :aria-pressed="prefs.system_shutdown_behavior === item[0]"
            :disabled="Boolean(busy)"
            :aria-busy="busy === `shutdown:${item[0]}`"
            @click="prefs.system_shutdown_behavior !== item[0] && savePatch({ system_shutdown_behavior: item[0] }, `shutdown:${item[0]}`, `系统关闭方式已设为：${shutdownBehaviorLabel(item[0])}`)"
          >{{ item[1] }}</button>
        </div>
      </div>

      <div class="settings-inline-pref">
        <div>
          <strong>下次启动方式</strong>
          <small class="muted">{{ desktopAvailable ? "保存后将在下次启动时生效。" : "当前运行入口仅支持系统默认浏览器。" }}</small>
        </div>
        <div class="period-segment" role="group" aria-label="启动方式偏好">
          <button
            type="button"
            :aria-pressed="prefs.startup_surface === 'browser'"
            :disabled="Boolean(busy)"
            :aria-busy="busy === 'surface:browser'"
            @click="prefs.startup_surface !== 'browser' && savePatch({ startup_surface: 'browser' }, 'surface:browser', '启动方式已保存，将在下次启动时生效')"
          >系统默认浏览器</button>
          <button
            type="button"
            :aria-pressed="prefs.startup_surface === 'desktop'"
            :disabled="Boolean(busy) || !desktopAvailable"
            :aria-busy="busy === 'surface:desktop'"
            :title="desktopAvailable ? '' : '当前运行入口不提供桌面窗口'"
            @click="desktopAvailable && prefs.startup_surface !== 'desktop' && savePatch({ startup_surface: 'desktop' }, 'surface:desktop', '启动方式已保存，将在下次启动时生效')"
          >桌面窗口</button>
        </div>
      </div>

      <div class="settings-inline-pref">
        <div>
          <strong>自动检查更新</strong>
          <small class="muted">仅读取公开版本信息，绝不静默下载或安装。</small>
        </div>
        <div class="period-segment" role="group" aria-label="自动检查更新偏好">
          <button
            type="button"
            :aria-pressed="prefs.auto_check_updates === true"
            :disabled="Boolean(busy)"
            :aria-busy="busy === 'autoUpdate:true'"
            @click="!prefs.auto_check_updates && savePatch({ auto_check_updates: true }, 'autoUpdate:true', '已开启自动检查更新')"
          >自动检查</button>
          <button
            type="button"
            :aria-pressed="prefs.auto_check_updates === false"
            :disabled="Boolean(busy)"
            :aria-busy="busy === 'autoUpdate:false'"
            @click="prefs.auto_check_updates && savePatch({ auto_check_updates: false }, 'autoUpdate:false', '已改为仅手工检查更新')"
          >仅手工检查</button>
        </div>
      </div>

      <label class="settings-checkbox">
        <input
          type="checkbox"
          :checked="prefs.allow_print_popups"
          :disabled="Boolean(busy)"
          @change="savePatch({ allow_print_popups: ($event.target as HTMLInputElement).checked }, 'printPopup', ($event.target as HTMLInputElement).checked ? '已允许发票打印弹窗，将在下次启动 InvoiceHub 后生效' : '已关闭发票打印弹窗，将在下次启动 InvoiceHub 后生效')"
        >
        <span>
          允许桌面端打开本地发票打印弹窗
          <small class="muted settings-checkbox__hint">仅允许受限的本地打印窗口，下次启动桌面端后生效。</small>
        </span>
      </label>
    </article>
  </section>
</template>
