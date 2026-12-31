<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { request } from "../api/client";
import type {
  AboutAcknowledgementsPayload,
  AboutLinkKey,
  AboutPayload,
  AboutPrivacyPayload,
  AboutReleaseNotesPayload,
  AboutUpdatePayload,
  PreferencesData,
  PreferencesPayload,
  SupportPackagePayload,
} from "../api/types";
import { errorText } from "../format";
import { copyTextToClipboard, formatBytes, macBridge } from "../settingsHelpers";
import { useSystemStore } from "../stores/system";
import { toast } from "../toast";
import HotCoffeeCup from "./HotCoffeeCup.vue";
import WorkspaceIcon from "./WorkspaceIcon.vue";
import WsModal from "./WsModal.vue";

const props = defineProps<{
  about: AboutPayload | null;
  preferences?: PreferencesData;
  error?: string;
}>();
const emit = defineEmits<{
  openFeedback: [kind: "bug" | "feature"];
  preferencesUpdated: [payload: PreferencesPayload];
  reloadDiagnostics: [];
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

const SHARE_REVIEW_NOTICE =
  "包含系统信息和诊断日志。部分路径和已识别的敏感字段会被遮盖；仍可能保留少量事件或命令片段。分享前请检查内容。";

const busy = ref<
  | ""
  | "website"
  | AboutLinkKey
  | "check"
  | "install"
  | "autoUpdate:true"
  | "autoUpdate:false"
  | "exportDiag"
  | "modal:notes"
  | "modal:privacy"
  | "modal:ack"
>("");
const checking = ref(false);
const localUpdateOverride = ref<AboutUpdatePayload | null>(null);
const actionError = ref("");
const exportedPackageName = ref("");

const sponsorBtnHovered = ref(false);

// Bubble through the cached workspace modules to the single dialog owned by App.
function requestSponsor(event: MouseEvent): void {
  event.currentTarget?.dispatchEvent(new CustomEvent("open-sponsor", { bubbles: true }));
}

const activeModal = ref<"" | "notes" | "privacy" | "ack">("");
const releaseNotes = ref<AboutReleaseNotesPayload | null>(null);
const privacyNotice = ref<AboutPrivacyPayload | null>(null);
const acknowledgements = ref<AboutAcknowledgementsPayload | null>(null);

watch(() => props.about, () => { localUpdateOverride.value = null; });

const product = computed(() => props.about?.product ?? {});
const pkg = computed(() => props.about?.package ?? {});
const build = computed(() => props.about?.build ?? {});
const developerName = computed(() => props.about?.developer?.name || "手冻僵的Fallen");
const autoCheckUpdates = computed(() => props.preferences?.auto_check_updates ?? true);
const versionLabel = computed(() => product.value.version ? `v${String(product.value.version).replace(/^v/, "")}` : "版本待获取");

const update = computed<AboutUpdatePayload>(() => {
  if (checking.value) return { status: "checking", message: STATUS_LABELS.checking };
  return localUpdateOverride.value ?? props.about?.update ?? { status: "idle" };
});
async function copyChecksum() {
  const value = update.value.artifact?.sha256;
  if (!value) return;
  try { await copyTextToClipboard(value); toast("已复制安装包校验值"); }
  catch { toast("无法写入剪贴板，请检查权限"); }
}
const updateAvailable = computed(() => update.value.status === "available");
const hasSafeReleasePage = computed(() => String(update.value.release_notes_url || "").trim().startsWith("https://"));
const canDirectDownload = computed(() => {
  if (!updateAvailable.value) return false;
  if (typeof update.value.can_direct_download === "boolean") return update.value.can_direct_download;
  return String(update.value.artifact?.url || "").trim().startsWith("https://");
});
// Only surface in-app auto-install when the running host explicitly enables updater
// delegation (or the legacy macOS Sparkle bridge has a signed sparkle artifact).
const canAutoInstall = computed(() => {
  if (!updateAvailable.value) return false;
  if (update.value.can_auto_install === true) return true;
  return pkg.value.platform === "macos" && Boolean(macBridge()?.installUpdate) && Boolean(update.value.sparkle_artifact);
});
const upgradeHint = computed(() => {
  if (pkg.value.platform === "windows") {
    return "下载后请解压到新目录启动，不要直接覆盖运行中的旧目录（保留旧目录便于回退）。";
  }
  if (pkg.value.platform === "macos") {
    return "下载 DMG 后将应用拖入「应用程序」替换旧版；未公证版本首次打开可在「系统设置 › 隐私与安全性」中确认允许运行。";
  }
  return "请从发行页下载对应平台安装包，并按校验值核对文件完整性。";
});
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

async function openAboutLink(linkKey: AboutLinkKey): Promise<void> {
  if (busy.value) return;
  busy.value = linkKey;
  actionError.value = "";
  try {
    await request(`/api/v1/about/links/${encodeURIComponent(linkKey)}`, { method: "POST", body: {} });
    toast(linkKey === "download" ? "安装包下载已交由系统默认浏览器打开" : "已交由系统默认浏览器打开");
  } catch (cause) {
    actionError.value = errorText(cause) || "无法打开系统默认浏览器";
  } finally {
    busy.value = "";
  }
}

async function setAutoCheckUpdates(nextValue: boolean): Promise<void> {
  if (busy.value || autoCheckUpdates.value === nextValue) return;
  busy.value = nextValue ? "autoUpdate:true" : "autoUpdate:false";
  actionError.value = "";
  try {
    const saved = await request<PreferencesPayload>("/api/v1/preferences", {
      method: "PUT",
      body: { auto_check_updates: nextValue },
    });
    emit("preferencesUpdated", saved);
    toast(nextValue ? "已开启自动检查更新" : "已改为仅手工检查更新");
  } catch (cause) {
    actionError.value = errorText(cause) || "保存自动检查更新偏好失败。";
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
    const isErr = ["offline", "invalid"].includes(nextUpdate.status);
    toast(msg, isErr ? "error" : "info", isErr ? 4000 : undefined);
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
      await request("/api/v1/update/install", { method: "POST", body: {} });
      toast("已提交安装更新请求，应用将验证安装包并自动重启");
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

async function exportDiagnosticReport(): Promise<void> {
  if (busy.value) return;
  busy.value = "exportDiag";
  actionError.value = "";
  try {
    const payload = await request<SupportPackagePayload>("/api/v1/diagnostics/support-package", {
      method: "POST",
      body: {},
    });
    exportedPackageName.value = payload.package_name || payload.package_path || "诊断支持包已生成";
    toast("脱敏诊断报告已导出，分享前请自行检查内容。");
    emit("reloadDiagnostics");
  } catch (cause) {
    actionError.value = errorText(cause) || "导出诊断报告失败。";
  } finally {
    busy.value = "";
  }
}

async function openOfflineModal(kind: "notes" | "privacy" | "ack"): Promise<void> {
  if (busy.value) return;
  actionError.value = "";
  try {
    if (kind === "notes" && !releaseNotes.value) {
      busy.value = "modal:notes";
      releaseNotes.value = await request<AboutReleaseNotesPayload>("/api/v1/about/release-notes");
    } else if (kind === "privacy" && !privacyNotice.value) {
      busy.value = "modal:privacy";
      privacyNotice.value = await request<AboutPrivacyPayload>("/api/v1/about/privacy");
    } else if (kind === "ack" && !acknowledgements.value) {
      busy.value = "modal:ack";
      acknowledgements.value = await request<AboutAcknowledgementsPayload>("/api/v1/about/acknowledgements");
    }
    activeModal.value = kind;
  } catch (cause) {
    actionError.value = errorText(cause) || "读取本地离线说明失败。";
  } finally {
    busy.value = "";
  }
}
</script>

<template>
  <section class="settings-panel" aria-label="关于与更新">
    <div class="settings-panel__head">
      <h3>关于与更新</h3>
      <p>查看当前版本、离线更新要点、开发者与官网入口、问题反馈诊断，以及隐私与开源致谢说明。</p>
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
            <span class="muted">AGPL-3.0-or-later</span>
          </p>
        </div>
        <span v-if="updateAvailable" class="tag pill-ok settings-about-badge" role="status">
          <WorkspaceIcon name="up" />发现可升级版本
        </span>
      </div>
    </article>

    <!-- Group 1: Updates & Release Notes -->
    <article class="settings-card">
      <div class="settings-card__head">
        <div>
          <h4>更新与日志</h4>
          <p>更新完全由你决定，仅读取公开版本信息，绝不静默下载或安装。</p>
        </div>
      </div>

      <div class="settings-inline-pref">
        <div>
          <strong>软件更新</strong>
          <small role="status" aria-live="polite" :class="updateAvailable ? 'settings-update--ok' : ['offline', 'invalid'].includes(update.status) ? 'settings-update--warn' : 'muted'">
            {{ updateStatusText }}
          </small>
        </div>
        <div class="actions">
          <button
            type="button"
            :class="updateAvailable && canDirectDownload ? '' : 'primary'"
            :disabled="Boolean(busy)"
            :aria-busy="busy === 'check'"
            @click="checkForUpdates"
          >
            {{ busy === "check" ? "检查中…" : "检查更新" }}
          </button>
          <button
            v-if="updateAvailable && canDirectDownload"
            type="button"
            class="primary"
            :disabled="Boolean(busy)"
            :aria-busy="busy === 'download'"
            @click="openAboutLink('download')"
          >{{ busy === "download" ? "打开中…" : "直接下载安装包" }}</button>
          <button
            v-if="updateAvailable && hasSafeReleasePage"
            type="button"
            :disabled="Boolean(busy)"
            :aria-busy="busy === 'releases'"
            @click="openAboutLink('releases')"
          >{{ busy === "releases" ? "打开中…" : (canDirectDownload ? "查看发布页" : "前往下载") }}</button>
          <button
            v-if="canAutoInstall"
            type="button"
            :disabled="Boolean(busy)"
            :aria-busy="busy === 'install'"
            @click="installUpdate"
          >{{ busy === "install" ? "准备中…" : "安装更新" }}</button>
        </div>
      </div>

      <div v-if="updateAvailable" class="settings-about-update-box" aria-label="可用新版本详情">
        <span>最新版本：<strong>{{ update.latest_version || "--" }}</strong></span>
        <span>发布时间：{{ update.published_at || "--" }}</span>
        <span>安装包大小：{{ formatBytes(update.artifact?.size_bytes) }}</span>
        <span class="muted">{{ upgradeHint }}</span>
        <button v-if="update.artifact?.sha256" type="button" class="ghost" @click="copyChecksum">复制安装包校验值</button>
      </div>

      <div class="settings-inline-pref">
        <div>
          <strong>更新日志</strong>
          <small class="muted">重新查看此版本的更新内容（应用内离线可读）</small>
        </div>
        <button
          type="button"
          :disabled="Boolean(busy)"
          :aria-busy="busy === 'modal:notes'"
          @click="openOfflineModal('notes')"
        >查看更新日志 ({{ versionLabel }})</button>
      </div>

      <div class="settings-inline-pref">
        <div>
          <strong>自动检查更新</strong>
          <small class="muted">关闭后，仅在你手动点击「检查更新」时才查找新版本；绝不静默下载或安装。</small>
        </div>
        <div class="period-segment" role="group" aria-label="关于页自动检查更新开关">
          <button
            type="button"
            :aria-pressed="autoCheckUpdates === true"
            :disabled="Boolean(busy)"
            :aria-busy="busy === 'autoUpdate:true'"
            @click="setAutoCheckUpdates(true)"
          >自动检查</button>
          <button
            type="button"
            :aria-pressed="autoCheckUpdates === false"
            :disabled="Boolean(busy)"
            :aria-busy="busy === 'autoUpdate:false'"
            @click="setAutoCheckUpdates(false)"
          >仅手工检查</button>
        </div>
      </div>
    </article>

    <!-- Group 2: Website & Developer -->
    <article class="settings-card">
      <div class="settings-card__head">
        <div>
          <h4>官网与开发者</h4>
          <p>默认优先打开随包内置离线站点，同时提供在线站点与开源主页直达。</p>
        </div>
      </div>

      <div class="settings-inline-pref">
        <div>
          <strong>产品官网</strong>
          <small class="muted">内置离线站点免联网可用 · 在线域名 fallenstudio.github.io/InvoiceHub</small>
        </div>
        <div class="actions">
          <button type="button" :disabled="Boolean(busy)" :aria-busy="busy === 'website'" @click="openLocalWebsite">
            {{ busy === "website" ? "打开中…" : "官方网站" }}
          </button>
          <button type="button" class="ghost" :disabled="Boolean(busy)" :aria-busy="busy === 'website_online'" @click="openAboutLink('website_online')">
            {{ busy === "website_online" ? "打开中…" : "在线站点 ↗" }}
          </button>
        </div>
      </div>

      <div class="settings-inline-pref">
        <div>
          <strong>开发者与源码仓库</strong>
          <small class="muted">独立开源维护 · 欢迎审阅源码与参与共建</small>
        </div>
        <div class="actions">
          <button type="button" :disabled="Boolean(busy)" :aria-busy="busy === 'developer'" @click="openAboutLink('developer')">
            {{ busy === "developer" ? "打开中…" : `${developerName} ↗` }}
          </button>
          <button type="button" class="ghost" :disabled="Boolean(busy)" :aria-busy="busy === 'github'" @click="openAboutLink('github')">
            {{ busy === "github" ? "打开中…" : "GitHub 仓库 ↗" }}
          </button>
        </div>
      </div>

      <div class="settings-inline-pref settings-inline-pref--sponsor">
        <div>
          <strong>支持开源维护</strong>
          <small class="muted">全部功能永久免费、纯属自愿心意；本地离线双码，零遥测零抽成</small>
        </div>
        <button
          type="button"
          class="sponsor-cta-btn"
          :disabled="Boolean(busy)"
          @mouseenter="sponsorBtnHovered = true"
          @mouseleave="sponsorBtnHovered = false"
          @focus="sponsorBtnHovered = true"
          @blur="sponsorBtnHovered = false"
          aria-haspopup="dialog"
          @click="requestSponsor"
        >
          <span class="sponsor-cta-btn__cup" aria-hidden="true">
            <HotCoffeeCup size="button" :paused="sponsorBtnHovered" />
          </span>
          <span class="sponsor-cta-btn__label">请作者喝杯咖啡</span>
          <span class="sponsor-cta-btn__dot" aria-hidden="true">·</span>
          <span class="sponsor-cta-btn__price" aria-hidden="true">¥9.9 起</span>
          <span class="sponsor-cta-btn__arrow" aria-hidden="true">→</span>
        </button>
      </div>
    </article>

    <!-- Group 3: Feedback & Diagnostics -->
    <article class="settings-card">
      <div class="settings-card__head">
        <div>
          <h4>反馈与诊断</h4>
          <p>提交异常报告、功能建议，或导出已遮盖本机敏感路径的排障支持包。</p>
        </div>
      </div>

      <div class="settings-inline-pref">
        <div>
          <strong>报告问题</strong>
          <small class="muted">记录复现步骤与异常现象（先预览确认公开内容，绝不附带源发票）</small>
        </div>
        <button type="button" :disabled="Boolean(busy)" @click="emit('openFeedback', 'bug')">报告问题</button>
      </div>

      <div class="settings-inline-pref">
        <div>
          <strong>功能建议</strong>
          <small class="muted">提出新工作流想法或界面体验改进建议</small>
        </div>
        <button type="button" :disabled="Boolean(busy)" @click="emit('openFeedback', 'feature')">功能建议</button>
      </div>

      <div class="settings-inline-pref">
        <div>
          <strong>导出诊断报告</strong>
          <small class="muted">{{ SHARE_REVIEW_NOTICE }}</small>
          <small v-if="exportedPackageName" class="settings-update--ok">最近导出：{{ exportedPackageName }}</small>
        </div>
        <button type="button" :disabled="Boolean(busy)" :aria-busy="busy === 'exportDiag'" @click="exportDiagnosticReport">
          {{ busy === "exportDiag" ? "导出中…" : "导出诊断报告" }}
        </button>
      </div>
    </article>

    <!-- Group 4: Privacy & Acknowledgements -->
    <article class="settings-card">
      <div class="settings-card__head">
        <div>
          <h4>隐私与致谢</h4>
          <p>所有核心票据处理均在本机完成；感谢支撑本项目的开源社区组件。</p>
        </div>
      </div>

      <div class="settings-inline-pref">
        <div>
          <strong>隐私政策</strong>
          <small class="muted">本地优先数据主权、零产品遥测、按需 OCR 授权与诊断脱敏边界</small>
        </div>
        <button
          type="button"
          :disabled="Boolean(busy)"
          :aria-busy="busy === 'modal:privacy'"
          @click="openOfflineModal('privacy')"
        >隐私政策</button>
      </div>

      <div class="settings-inline-pref">
        <div>
          <strong>致谢、数据来源与免责声明</strong>
          <small class="muted">开源软件声明（Vue 3 / FastAPI / Tauri 2 等）、公开财税数据来源与学习免责声明</small>
        </div>
        <button
          type="button"
          :disabled="Boolean(busy)"
          :aria-busy="busy === 'modal:ack'"
          @click="openOfflineModal('ack')"
        >致谢</button>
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

    <!-- Offline Modal 1: Release Notes -->
    <WsModal
      v-if="activeModal === 'notes' && releaseNotes"
      :title="releaseNotes.title"
      :subtitle="releaseNotes.subtitle"
      :wide="true"
      @close="activeModal = ''"
    >
      <div class="settings-about-doc">
        <section v-for="group in releaseNotes.highlights" :key="group.category" class="settings-about-doc__section">
          <h4>{{ group.category }}</h4>
          <ul>
            <li v-for="item in group.items" :key="item">{{ item }}</li>
          </ul>
        </section>
      </div>
      <div class="actions">
        <button type="button" :disabled="Boolean(busy)" :aria-busy="busy === 'changelog'" @click="openAboutLink('changelog')">
          在 GitHub 查看完整变更记录 ↗
        </button>
        <button type="button" class="primary" @click="activeModal = ''">关闭</button>
      </div>
    </WsModal>

    <!-- Offline Modal 2: Privacy Notice -->
    <WsModal
      v-if="activeModal === 'privacy' && privacyNotice"
      :title="privacyNotice.title"
      :subtitle="`更新日期：${privacyNotice.updated_at}`"
      :wide="true"
      @close="activeModal = ''"
    >
      <div class="settings-about-doc">
        <p class="overview-notice">{{ privacyNotice.summary }}</p>
        <section v-for="sec in privacyNotice.sections" :key="sec.heading" class="settings-about-doc__section">
          <h4>{{ sec.heading }}</h4>
          <p>{{ sec.body }}</p>
        </section>
      </div>
      <div class="actions">
        <button type="button" :disabled="Boolean(busy)" :aria-busy="busy === 'privacy'" @click="openAboutLink('privacy')">
          在 GitHub 查看 PRIVACY.md ↗
        </button>
        <button type="button" class="primary" @click="activeModal = ''">关闭</button>
      </div>
    </WsModal>

    <!-- Offline Modal 3: Acknowledgements -->
    <WsModal
      v-if="activeModal === 'ack' && acknowledgements"
      :title="`开源致谢、公开数据来源与免责声明（v${acknowledgements.product_version}）`"
      :subtitle="`主项目协议：${acknowledgements.project_license}`"
      :wide="true"
      @close="activeModal = ''"
    >
      <div class="settings-about-doc">
        <p class="overview-notice">{{ acknowledgements.data_sovereignty_notice }}</p>

        <!-- Educational disclaimer & public tax/accounting data sources for Tax Workbench, Tax KB, Atlas & Novice Growth. -->
        <section v-if="acknowledgements.learning_disclaimer" class="settings-about-doc__section">
          <h4>{{ acknowledgements.learning_disclaimer.title }}</h4>
          <p class="overview-notice overview-notice--warn">{{ acknowledgements.learning_disclaimer.summary }}</p>
          <ul>
            <li v-for="point in acknowledgements.learning_disclaimer.points" :key="point">{{ point }}</li>
          </ul>
        </section>

        <section v-if="acknowledgements.public_data_sources?.length" class="settings-about-doc__section">
          <h4>公开财税数据来源（税务工作台 · 知识库 · 行业财税图谱与新手成长）</h4>
          <div class="overview-table-wrap">
            <table class="grid" aria-label="公开财税数据来源">
              <thead>
                <tr>
                  <th>公开来源</th>
                  <th>官方域名 / 规范标识</th>
                  <th>效力层级</th>
                  <th>对应模块与用途</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="src in acknowledgements.public_data_sources" :key="src.name">
                  <td><strong>{{ src.name }}</strong></td>
                  <td>{{ src.source }}</td>
                  <td><span class="tag">{{ src.authority }}</span></td>
                  <td>{{ src.role }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>

        <section v-for="group in acknowledgements.groups" :key="group.category" class="settings-about-doc__section">
          <h4>{{ group.category }}</h4>
          <div class="overview-table-wrap">
            <table class="grid" :aria-label="group.category">
              <thead>
                <tr>
                  <th>组件名称</th>
                  <th>版本</th>
                  <th>许可证</th>
                  <th>用途说明</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="item in group.items" :key="item.name">
                  <td><strong>{{ item.name }}</strong></td>
                  <td>{{ item.version }}</td>
                  <td><span class="tag">{{ item.license }}</span></td>
                  <td>{{ item.role }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </div>
      <div class="actions">
        <button type="button" :disabled="Boolean(busy)" :aria-busy="busy === 'notices'" @click="openAboutLink('notices')">
          查看完整 THIRD_PARTY_NOTICES.md ↗
        </button>
        <button type="button" class="primary" @click="activeModal = ''">关闭</button>
      </div>
    </WsModal>
  </section>
</template>

<style scoped>
.settings-about-update-box {
  display: grid;
  gap: 4px;
  padding: 10px 12px;
  border: 1px solid var(--line);
  border-radius: 4px;
  background: var(--surface-2);
  font-size: 13px;
}
.settings-about-doc {
  display: grid;
  gap: 14px;
}
.settings-about-doc__section h4 {
  margin: 0 0 6px;
  font-size: 14.5px;
}
.settings-about-doc__section p {
  margin: 0;
  line-height: 1.65;
}
.settings-about-doc__section ul {
  margin: 0;
  padding-left: 20px;
  display: grid;
  gap: 6px;
  line-height: 1.6;
}
</style>
