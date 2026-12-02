<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { request } from "../api/client";
import type { AppIconItem, AppIconsPayload, Skin, SkinsPayload } from "../api/types";
import { prepareSkinStylesheet, workspaceSkinIsolated } from "../appearance";
import { errorText } from "../format";
import { formatBytes, skinSwatches } from "../settingsHelpers";
import { toast } from "../toast";
import WsModal from "./WsModal.vue";

const props = defineProps<{
  skins: SkinsPayload | null;
  appIcons: AppIconsPayload | null;
  recovery: boolean;
  skinsError?: string;
  iconsError?: string;
}>();
const emit = defineEmits<{ reload: []; appearance: [] }>();

const selectedSkinId = ref("");
const skinBusy = ref<"" | "enable" | "reset" | "import" | "replace">("");
const iconBusy = ref(false);
const pendingIconId = ref("");
const actionError = ref("");
const actionNotice = ref("");

const importModalOpen = ref(false);
const zipFile = ref<File | null>(null);
const zipInput = ref<HTMLInputElement>();

let preloadController: AbortController | undefined;

const skinItems = computed<Skin[]>(() => (Array.isArray(props.skins?.skins) ? props.skins!.skins : []));
const activeSkin = computed<Skin | null>(() => {
  if (props.skins?.active_skin?.id) return props.skins.active_skin;
  const enabledId = props.skins?.enabled_skin_id;
  if (!enabledId) return null;
  return skinItems.value.find((item) => item.id === enabledId) ?? null;
});
const selectedSkin = computed<Skin | null>(() => skinItems.value.find((item) => item.id === selectedSkinId.value) ?? null);
const selectedIsActive = computed(() => Boolean(selectedSkin.value && activeSkin.value?.id === selectedSkin.value.id));

watch(
  () => props.skins,
  (next) => {
    const items = Array.isArray(next?.skins) ? next!.skins : [];
    const activeId = next?.active_skin?.id || next?.enabled_skin_id || "";
    if (!selectedSkinId.value || !items.some((item) => item.id === selectedSkinId.value)) {
      selectedSkinId.value = activeId || items[0]?.id || "";
    }
  },
  { immediate: true },
);

const iconItems = computed<AppIconItem[]>(() => (Array.isArray(props.appIcons?.icons) ? props.appIcons!.icons : []));
const currentIconId = computed(() => String(props.appIcons?.icon || "").trim());
const currentIcon = computed(() => iconItems.value.find((item) => item.id === currentIconId.value) ?? null);
const iconStatusText = computed(() => {
  if (props.iconsError || (!iconItems.value.length && props.appIcons !== null)) return "应用图标：读取失败";
  if (!iconItems.value.length) return "正在读取当前应用图标…";
  if (iconBusy.value) {
    const pending = iconItems.value.find((item) => item.id === pendingIconId.value);
    return `正在应用：${pending?.name || pendingIconId.value}`;
  }
  return `当前应用图标：${currentIcon.value?.name || currentIconId.value}`;
});

function updateFavicon(icon?: AppIconItem | null): void {
  const href = String(icon?.favicon_url || "").trim();
  if (!href) return;
  let link = document.getElementById("appIconLink") as HTMLLinkElement | null;
  if (!link) {
    link = document.createElement("link");
    link.id = "appIconLink";
    link.rel = "icon";
    link.type = "image/png";
    document.head.appendChild(link);
  }
  link.href = href;
}

async function selectAppIcon(iconId: string): Promise<void> {
  if (iconBusy.value || !iconId || iconId === currentIconId.value) return;
  iconBusy.value = true;
  pendingIconId.value = iconId;
  actionError.value = "";
  actionNotice.value = "";
  try {
    const payload = await request<AppIconsPayload>("/api/v1/app-icon", {
      method: "PUT",
      body: { icon: iconId },
    });
    const applied = payload.icons?.find((item) => item.id === payload.icon) ?? null;
    updateFavicon(applied);
    toast(`应用图标已切换为：${applied?.name || payload.icon}`);
    emit("reload");
  } catch (cause) {
    actionError.value = errorText(cause) || "应用图标更新失败";
  } finally {
    iconBusy.value = false;
    pendingIconId.value = "";
  }
}

async function enableSelectedSkin(): Promise<void> {
  const skin = selectedSkin.value;
  if (!skin || skinBusy.value || selectedIsActive.value) return;
  skinBusy.value = "enable";
  actionError.value = "";
  actionNotice.value = "";
  let preloaded: HTMLLinkElement | undefined;
  try {
    // Load inactive stylesheet before persisting non-isolated workspace skins so a broken
    // stylesheet cannot overwrite a healthy appearance (WEB_UI.md).
    if (!props.recovery && !workspaceSkinIsolated(skin.id) && skin.stylesheet_url) {
      preloadController?.abort();
      preloadController = new AbortController();
      preloaded = await prepareSkinStylesheet(skin.stylesheet_url, preloadController.signal);
    }
    const payload = await request<SkinsPayload>(`/api/v1/skins/${encodeURIComponent(skin.id)}/enable`, {
      method: "POST",
      body: {},
    });
    const isolated = workspaceSkinIsolated(skin.id);
    if (isolated) {
      actionNotice.value = `已保存「${skin.name || skin.id}」。工作区当前暂停应用该皮肤，独立经典页面会使用此设置。`;
      toast(`已保存皮肤偏好：${skin.name || skin.id}`);
    } else if (props.recovery) {
      actionNotice.value = `已保存「${skin.name || skin.id}」。当前处于无皮肤恢复模式（?no_skin=1），退出恢复模式后生效。`;
      toast("已保存皮肤设置");
    } else {
      toast(payload.message || `已启用皮肤：${skin.name || skin.id}`);
    }
    emit("reload");
    emit("appearance");
  } catch (cause) {
    actionError.value = errorText(cause) || "启用皮肤失败";
  } finally {
    preloaded?.remove();
    skinBusy.value = "";
  }
}

async function resetSkin(): Promise<void> {
  if (skinBusy.value || !activeSkin.value) return;
  skinBusy.value = "reset";
  actionError.value = "";
  actionNotice.value = "";
  try {
    const payload = await request<SkinsPayload>("/api/v1/skins/reset", { method: "POST", body: {} });
    selectedSkinId.value = "";
    toast(payload.message || "已恢复默认外观");
    emit("reload");
    emit("appearance");
  } catch (cause) {
    actionError.value = errorText(cause) || "恢复默认外观失败";
  } finally {
    skinBusy.value = "";
  }
}

function onZipSelected(event: Event): void {
  const input = event.target as HTMLInputElement;
  zipFile.value = input.files?.[0] ?? null;
}

async function uploadSkinZip(mode: "import" | "replace"): Promise<void> {
  if (!zipFile.value || skinBusy.value) return;
  const file = zipFile.value;
  skinBusy.value = mode;
  actionError.value = "";
  actionNotice.value = "";
  try {
    const response = await fetch(mode === "import" ? "/api/v1/skins/import" : "/api/v1/skins/replace", {
      method: "POST",
      credentials: "same-origin",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/zip",
        "X-Skin-Filename": encodeURIComponent(file.name || "skin.zip"),
      },
      body: file,
    });
    const payload = (await response.json().catch(() => null)) as SkinsPayload & { detail?: string } | null;
    if (!response.ok) {
      throw new Error(payload?.detail || payload?.message || `请求失败（HTTP ${response.status}）`);
    }
    const returnedId =
      payload?.skin?.id ||
      payload?.item?.id ||
      payload?.imported_skin?.id ||
      payload?.replaced_skin?.id ||
      payload?.active_skin?.id ||
      payload?.skin_id ||
      payload?.id ||
      "";
    if (returnedId) selectedSkinId.value = returnedId;
    zipFile.value = null;
    if (zipInput.value) zipInput.value.value = "";
    importModalOpen.value = false;
    toast(payload?.message || (mode === "import" ? "皮肤已导入" : "皮肤已替换并启用"));
    emit("reload");
    emit("appearance");
  } catch (cause) {
    actionError.value = errorText(cause) || (mode === "import" ? "导入皮肤失败" : "替换皮肤失败");
  } finally {
    skinBusy.value = "";
  }
}

onBeforeUnmount(() => {
  preloadController?.abort();
});
</script>

<template>
  <section class="settings-panel" aria-label="外观与图标">
    <div class="settings-panel__head">
      <h3>外观与图标</h3>
      <p>自定义应用图标、深浅色主题与导入皮肤包。</p>
    </div>

    <p v-if="recovery" class="overview-notice overview-notice--warn" role="status">
      <span>当前处于无皮肤恢复模式，工作区固定显示默认浅色外观，不会改动你已保存的皮肤偏好。</span>
    </p>
    <p v-if="skinsError" class="banner banner--error" role="alert">读取皮肤列表失败：{{ skinsError }}</p>
    <p v-if="actionError" class="banner banner--error" role="alert">{{ actionError }}</p>
    <p v-else-if="actionNotice" class="banner banner--note" role="status">{{ actionNotice }}</p>

    <article class="settings-card">
      <div class="settings-card__head">
        <div>
          <h4>应用图标</h4>
          <p>窗口、任务栏、托盘和浏览器标签共用所选图标。安装包图标为 hi.。</p>
        </div>
      </div>
      <p class="muted" role="status" aria-live="polite">{{ iconStatusText }}</p>
      <div v-if="iconItems.length" class="settings-icon-grid" role="radiogroup" aria-label="应用图标" :aria-busy="iconBusy">
        <label
          v-for="item in iconItems"
          :key="item.id"
          class="settings-choice-card"
          :class="{ 'is-active': item.id === currentIconId, 'is-selected': item.id === (pendingIconId || currentIconId) }"
        >
          <input
            type="radio"
            name="workspaceAppIconChoice"
            :value="item.id"
            :checked="item.id === (pendingIconId || currentIconId)"
            :disabled="iconBusy"
            @change="selectAppIcon(item.id)"
          >
          <img class="settings-icon-card__img" :src="item.preview_url" alt="" aria-hidden="true">
          <span class="settings-choice-card__body">
            <span class="settings-choice-card__title">
              <strong>{{ item.name }}</strong>
              <span v-if="item.id === currentIconId" class="tag pill-ok">当前使用</span>
            </span>
            <small class="muted">{{ item.description }}</small>
          </span>
        </label>
      </div>
      <div v-else class="empty-state"><b>暂无可用应用图标</b><span>{{ iconsError || "正在读取图标列表…" }}</span></div>
    </article>

    <article class="settings-card">
      <div class="settings-card__head">
        <div>
          <h4>界面皮肤</h4>
          <p>支持默认浅色、官网深色（Dark）与自定义导入皮肤包。</p>
        </div>
      </div>
      <div v-if="skinItems.length" class="settings-skin-grid" role="radiogroup" aria-label="可用皮肤">
        <label
          v-for="skin in skinItems"
          :key="skin.id"
          class="settings-choice-card"
          :class="{ 'is-active': activeSkin?.id === skin.id, 'is-selected': selectedSkinId === skin.id }"
        >
          <input
            v-model="selectedSkinId"
            type="radio"
            name="workspaceSkinChoice"
            :value="skin.id"
          >
          <span class="settings-swatches" aria-hidden="true">
            <span v-for="(color, idx) in skinSwatches(skin)" :key="idx" :style="{ background: color }" />
          </span>
          <span class="settings-choice-card__body">
            <span class="settings-choice-card__title">
              <strong>{{ skin.name || skin.id }}</strong>
              <span v-if="activeSkin?.id === skin.id" class="tag pill-ok">已启用</span>
              <span v-if="workspaceSkinIsolated(skin.id)" class="tag pill-warn">仅独立经典页</span>
            </span>
            <small class="muted">{{ skin.read_only || skin.builtin ? "内置 · 只读" : "导入" }}</small>
            <small class="muted">{{ skin.description || skin.summary || skin.version || skin.id }}</small>
          </span>
        </label>
      </div>
      <div v-else class="empty-state"><b>暂无可用皮肤</b><span>可点击下方按钮导入 ZIP 皮肤包。</span></div>

      <div class="actions">
        <button
          type="button"
          class="primary"
          :disabled="Boolean(skinBusy) || !selectedSkin || selectedIsActive"
          :aria-busy="skinBusy === 'enable'"
          @click="enableSelectedSkin"
        >{{ skinBusy === "enable" ? "启用中…" : "启用选中皮肤" }}</button>
        <button
          type="button"
          :disabled="Boolean(skinBusy) || !activeSkin"
          :aria-busy="skinBusy === 'reset'"
          @click="resetSkin"
        >{{ skinBusy === "reset" ? "恢复中…" : "恢复默认外观" }}</button>
        <button type="button" :disabled="Boolean(skinBusy)" @click="importModalOpen = true">皮肤管理与导入…</button>
        <a v-if="!recovery" class="settings-link-btn" href="/workspace/settings?no_skin=1#appearance">无皮肤恢复入口</a>
        <a v-else class="settings-link-btn" href="/workspace/settings#appearance">退出恢复模式</a>
      </div>
    </article>

    <WsModal
      :open="importModalOpen"
      title="皮肤管理与导入"
      subtitle="导入或替换 ZIP 皮肤包（仅允许 skin.json、CSS 与本地静态资源，写入运行态目录且不覆盖内置皮肤）。"
      :closable="!skinBusy"
      @close="importModalOpen = false"
    >
      <div class="settings-skin-modal">
        <label class="field">
          <span>选择皮肤 ZIP 文件</span>
          <input ref="zipInput" type="file" accept=".zip,application/zip,application/x-zip-compressed" :disabled="Boolean(skinBusy)" @change="onZipSelected">
        </label>
        <p class="banner banner--note">
          {{ zipFile ? `${zipFile.name} · ${formatBytes(zipFile.size)}` : "未选择 ZIP 文件" }}
        </p>
        <p v-if="actionError" class="banner banner--error" role="alert">{{ actionError }}</p>
        <div class="actions">
          <button
            type="button"
            class="primary"
            :disabled="Boolean(skinBusy) || !zipFile"
            :aria-busy="skinBusy === 'import'"
            @click="uploadSkinZip('import')"
          >{{ skinBusy === "import" ? "导入中…" : "导入皮肤包" }}</button>
          <button
            type="button"
            :disabled="Boolean(skinBusy) || !zipFile"
            :aria-busy="skinBusy === 'replace'"
            @click="uploadSkinZip('replace')"
          >{{ skinBusy === "replace" ? "替换中…" : "替换并启用" }}</button>
          <button type="button" class="ghost" :disabled="Boolean(skinBusy)" @click="importModalOpen = false">取消</button>
        </div>
      </div>
    </WsModal>
  </section>
</template>
