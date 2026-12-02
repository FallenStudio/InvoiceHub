<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { request } from "../api/client";
import type { AboutPayload, AboutUpdatePayload } from "../api/types";
import { errorText } from "../format";
import { formatBytes, macBridge } from "../settingsHelpers";
import { useSystemStore } from "../stores/system";
import { toast } from "../toast";
import WorkspaceIcon from "./WorkspaceIcon.vue";

const props = defineProps<{
  about: AboutPayload | null;
  error?: string;
}>();
const emit = defineEmits<{
  openFeedback: [];
  updated: [payload: AboutPayload];
}>();

const system = useSystemStore();

const STATUS_LABELS: Record<string, string> = {
  idle: "尚未检查更新。",
  checking: "正在检查更新…",
  up_to_date: "当前已是最新版。",
  available: "发现可用新版本，是否升级由你决定。",
  offline: "当前无法连接更新源；系统本地功能不受影响。",
  invalid: "更新源返回了无法验证的元数据。",
  unsupported: "当前平台或包类型暂不支持更新。",
};

const busy = ref<"" | "website" | "github" | "changelog" | "releases" | "check" | "install">("");
const checking = ref(false);
const localUpdateOverride = ref<AboutUpdatePayload | null>(null);
const actionError = ref("");

watch(() => props.about, () => { localUpdateOverride.value = null; });

const product = computed(() => props.about?.product ?? {});
const pkg = computed(() => props.about?.package ?? {});
const build = computed(() => props.about?.build ?? {});
const update = computed<AboutUpdatePayload>(() => {
  if (checking.value) return { status: "checking", message: STATUS_LABELS.checking };
  return localUpdateOverride.value ?? props.about?.update ?? { status: "idle" };
});
const updateAvailable = computed(() => update.value.status === "available");
const hasSafeReleasePage = computed(() => String(update.value.release_notes_url || "").trim().startsWith("https://"));
const canInstallMac = computed(() => updateAvailable.value && pkg.value.platform === "macos");
const updateStatusText = computed(
  () => update.value.message || STATUS_LABELS[update.value.status] || "更新状态未知。",
);

async function openLocalWebsite(): Promise<void> {
  if (busy.value) return;
  busy.value = "website";
  actionError.value = "";
  try {
    await request("/api/v1/settings/open-local-page", { method: "POST", body: { page: "website" } });
    toast("官方网站已交由系统默认浏览器打开");
  } catch (cause) {
    actionError.value = errorText(cause) || "无法打开系统默认浏览器";
  } finally {
    busy.value = "";
  }
}

async function openAboutLink(linkKey: "github" | "changelog" | "releases"): Promise<void> {
  if (busy.value) return;
  busy.value = linkKey;
  actionError.value = "";
  try {
    await request(`/api/v1/about/links/${encodeURIComponent(linkKey)}`, { method: "POST", body: {} });
    toast("已交由系统默认浏览器打开");
  } catch (cause) {
    actionError.value = errorText(cause) || "无法打开系统默认浏览器";
  } finally {
    busy.value = "";
  }
}

async function checkForUpdates(): Promise<void> {
  if (busy.value) return;
  busy.value = "check";
  checking.value = true;
  actionError.value = "";
  try {
    const payload = await request<{ ok?: boolean; update?: AboutUpdatePayload }>("/api/v1/update/check", {
      method: "POST",
      body: { force: true },
      timeoutMs: 30_000,
      acceptPartial: true,
    });
    const nextUpdate: AboutUpdatePayload = payload.update ?? { status: "offline", message: STATUS_LABELS.offline };
    localUpdateOverride.value = nextUpdate;
    const merged: AboutPayload = { ...(props.about ?? { ok: true }), ok: true, update: nextUpdate };
    // Sync the global system store immediately so the left rail update indicator reflects the check without waiting for SSE.
    system.about = merged;
    emit("updated", merged);
    const msg = nextUpdate.message || STATUS_LABELS[nextUpdate.status] || "更新检查完成。";
    toast(msg, ["offline", "invalid"].includes(nextUpdate.status) ? "error" : "info", 3800);
  } catch (cause) {
    const msg = errorText(cause) || STATUS_LABELS.offline || "当前无法连接更新源；系统本地功能不受影响。";
    localUpdateOverride.value = { status: "offline", message: msg };
    actionError.value = msg;
  } finally {
    checking.value = false;
    busy.value = "";
  }
}

async function installUpdate(): Promise<void> {
  if (busy.value) return;
  busy.value = "install";
  actionError.value = "";
  try {
    const bridge = macBridge();
    if (bridge?.installUpdate) {
      await bridge.installUpdate();
      toast("已启动系统更新安装程序");
    } else {
      // Delegate to the owned Tauri host updater endpoint when running in the desktop shell.
      await request("/api/v1/update/install", { method: "POST", body: {} });
      toast("已提交安装更新请求，应用将验证安装包并自动重启", "info", 4200);
    }
  } catch (cause) {
    const raw = errorText(cause);
    actionError.value =
      raw === "Update installation unavailable"
        ? "当前窗口未启用自动安装更新，请点击「前往下载」从发行页获取安装包。"
        : raw || "无法启动更新安装程序。";
  } finally {
    busy.value = "";
  }
}
</script>

<template>
  <section class="settings-panel" aria-label="关于">
    <div class="settings-panel__head">
      <h3>关于</h3>
      <p>查看版本、运行平台和更新状态。更新由用户决定，不会强制安装。</p>
    </div>

    <p v-if="error" class="banner banner--error" role="alert">版本信息读取失败：{{ error }}</p>
    <p v-if="actionError" class="banner banner--error" role="alert">{{ actionError }}</p>

    <article class="settings-card settings-about-hero">
      <div class="settings-about-identity">
        <span class="brand settings-about-mark" aria-hidden="true">hi.</span>
        <div>
          <h4>{{ product.display_name || product.name || "InvoiceHub" }}</h4>
          <p class="settings-about-meta">
            <span class="tag">版本 {{ product.version || "--" }}</span>
            <span v-if="pkg.platform || pkg.architecture" class="muted">{{ [pkg.platform, pkg.architecture].filter(Boolean).join(" · ") }}</span>
          </p>
        </div>
        <span v-if="updateAvailable" class="tag pill-ok settings-about-badge" role="status">
          <WorkspaceIcon name="up" />发现可升级版本
        </span>
      </div>
      <div class="actions">
        <button type="button" :disabled="Boolean(busy)" :aria-busy="busy === 'website'" @click="openLocalWebsite">
          {{ busy === "website" ? "打开中…" : "官方网站" }}
        </button>
        <button type="button" :disabled="Boolean(busy)" :aria-busy="busy === 'github'" @click="openAboutLink('github')">
          {{ busy === "github" ? "打开中…" : "GitHub" }}
        </button>
        <button type="button" :disabled="Boolean(busy)" :aria-busy="busy === 'changelog'" @click="openAboutLink('changelog')">
          {{ busy === "changelog" ? "打开中…" : "更新日志" }}
        </button>
        <button type="button" :disabled="Boolean(busy)" @click="emit('openFeedback')">建议与反馈</button>
      </div>
    </article>

    <article class="settings-card">
      <div class="settings-card__head">
        <div>
          <h4>软件更新</h4>
          <p role="status" aria-live="polite" :class="updateAvailable ? 'settings-update--ok' : ['offline', 'invalid'].includes(update.status) ? 'settings-update--warn' : 'muted'">
            {{ updateStatusText }}
          </p>
        </div>
      </div>

      <dl v-if="updateAvailable" class="settings-kv settings-kv--inner">
        <div class="settings-kv__row"><dt>最新版本</dt><dd>{{ update.latest_version || "--" }}</dd></div>
        <div class="settings-kv__row"><dt>发布时间</dt><dd>{{ update.published_at || "--" }}</dd></div>
        <div class="settings-kv__row"><dt>安装包大小</dt><dd>{{ formatBytes(update.artifact?.size_bytes) }}</dd></div>
        <div class="settings-kv__row"><dt>校验值 (SHA-256)</dt><dd class="settings-path">{{ update.artifact?.sha256 || "--" }}</dd></div>
      </dl>

      <div class="actions">
        <button type="button" class="primary" :disabled="Boolean(busy)" :aria-busy="busy === 'check'" @click="checkForUpdates">
          {{ busy === "check" ? "检查中…" : "检查更新" }}
        </button>
        <button
          v-if="updateAvailable && hasSafeReleasePage"
          type="button"
          :disabled="Boolean(busy)"
          :aria-busy="busy === 'releases'"
          @click="openAboutLink('releases')"
        >{{ busy === "releases" ? "打开中…" : "前往下载" }}</button>
        <button
          v-if="canInstallMac"
          type="button"
          :disabled="Boolean(busy)"
          :aria-busy="busy === 'install'"
          @click="installUpdate"
        >{{ busy === "install" ? "准备中…" : "安装更新" }}</button>
      </div>
    </article>

    <!-- Build identity stays collapsed by default per WEB_UI.md feedback/about rule. -->
    <details class="settings-card settings-details">
      <summary>技术详情</summary>
      <div class="settings-details__body">
        <dl class="settings-kv settings-kv--inner">
          <div class="settings-kv__row"><dt>平台与架构</dt><dd>{{ [pkg.platform, pkg.architecture].filter(Boolean).join(" / ") || "--" }}</dd></div>
          <div class="settings-kv__row"><dt>包类型</dt><dd>{{ pkg.type || "--" }}</dd></div>
          <div class="settings-kv__row"><dt>Package ID</dt><dd>{{ pkg.id || "--" }}</dd></div>
          <div class="settings-kv__row"><dt>核心 Build ID</dt><dd>{{ build.id || "--" }}</dd></div>
          <div class="settings-kv__row"><dt>API 契约</dt><dd>{{ build.api_contract_version || "--" }}</dd></div>
        </dl>
      </div>
    </details>
  </section>
</template>
