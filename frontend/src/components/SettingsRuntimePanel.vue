<script setup lang="ts">
import { computed, ref } from "vue";
import { request } from "../api/client";
import type { BridgeStatusPayload, HealthPayload, PreferencesData, SettingsPayload } from "../api/types";
import { errorText } from "../format";
import { isBackendExternallyManaged, monitorLabel, monitorTone, shutdownBehaviorLabel, triggerLabelZh } from "../settingsHelpers";
import { toast } from "../toast";
import ShutdownDialog from "./ShutdownDialog.vue";
import WsInfoTip from "./WsInfoTip.vue";

const props = defineProps<{
  health: HealthPayload | null;
  settings: SettingsPayload | null;
  bridge: BridgeStatusPayload | null;
  preferences: PreferencesData;
  error?: string;
}>();
const emit = defineEmits<{
  reload: [];
  stateChanged: [];
  shutdownRemembered: [behavior: "keep_monitor" | "stop_monitor"];
}>();

const currentBridge = computed(() => props.bridge ?? props.settings?.bridge ?? null);
const externallyManaged = computed(() => isBackendExternallyManaged());
const running = computed(() => Boolean(currentBridge.value?.running));

const busy = ref<"" | "refresh" | "start" | "stop" | "incremental" | "rebuild" | "openLog" | "openRuntime">("");
const statusMessage = ref("刷新状态只读取当前运行信息；增量更新仅解析新增或改动文件，重新汇总会全量扫描重建。");
const statusTone = ref<"note" | "ok" | "warn" | "error">("note");
const shutdownModalOpen = ref(false);
const shutdownDirectBehavior = ref<"keep_monitor" | "stop_monitor" | undefined>(undefined);

const ACTION_CONFIG = {
  start: { url: "/api/v1/bridge/start", body: {}, success: "监控 daemon 已启动。", toast: "监控已启动", timeoutMs: 30_000 },
  stop: { url: "/api/v1/bridge/stop", body: {}, success: "监控 daemon 已停止；localhost 仍由正式停止入口单独管理。", toast: "监控已停止", timeoutMs: 30_000 },
  incremental: { url: "/api/v1/bridge/rebuild", body: { mode: "incremental" }, success: "增量更新已完成，已同步变动发票与成本分析。", toast: "增量更新已完成", timeoutMs: 120_000 },
  rebuild: { url: "/api/v1/bridge/rebuild", body: { mode: "full" }, success: "重新汇总完成，已扫描当前发票目录并重建普通汇总与成本分析。", toast: "重新汇总已完成", timeoutMs: 120_000 },
  openLog: { url: "/api/v1/bridge/open-log", body: {}, success: "已打开监控日志。", toast: "已打开监控日志", timeoutMs: 15_000 },
  openRuntime: { url: "/api/v1/bridge/open-runtime-dir", body: {}, success: "已打开运行状态目录。", toast: "已打开运行状态目录", timeoutMs: 15_000 },
} as const;

const shutdownSummary = computed(() => {
  if (externallyManaged.value) {
    return {
      current: "由外部服务管理",
      hint: "当前 WebUI 连接到外部兼容服务，不能从此页面关闭后端。",
      status: "关闭系统 / WebUI 由外部服务管理，请使用外部服务提供的停止入口。",
      button: "由外部服务管理",
      warn: true,
    };
  }
  const behavior = props.preferences.system_shutdown_behavior;
  if (behavior === "keep_monitor") {
    return {
      current: shutdownBehaviorLabel(behavior),
      hint: "已记住：关闭 WebUI 后，独立监控继续运行。",
      status: "点击后将直接关闭 WebUI；监控保持当前运行状态。",
      button: "关闭 WebUI",
      warn: false,
    };
  }
  if (behavior === "stop_monitor") {
    return {
      current: shutdownBehaviorLabel(behavior),
      hint: "已记住：关闭 WebUI 前先停止独立监控。",
      status: "点击后将直接停止监控并关闭 WebUI。",
      button: "关闭系统并停止监控",
      warn: true,
    };
  }
  return {
    current: shutdownBehaviorLabel("ask"),
    hint: "点击后将先询问是否保留监控。",
    status: "关闭浏览器标签不会停止 WebUI 或监控；只有点击上方按钮才执行系统关闭。",
    button: "关闭系统",
    warn: true,
  };
});

async function refreshRuntime(): Promise<void> {
  if (busy.value) return;
  busy.value = "refresh";
  statusTone.value = "note";
  statusMessage.value = "正在刷新运行状态…";
  try {
    await request<BridgeStatusPayload>("/api/v1/bridge/status");
    emit("reload");
    statusTone.value = "ok";
    statusMessage.value = "运行状态已刷新。";
    toast("运行状态已刷新");
  } catch (cause) {
    statusTone.value = "error";
    statusMessage.value = errorText(cause) || "刷新运行状态失败。";
  } finally {
    busy.value = "";
  }
}

async function runAction(action: keyof typeof ACTION_CONFIG): Promise<void> {
  if (busy.value) return;
  if ((action === "start" || action === "stop") && externallyManaged.value) {
    statusTone.value = "warn";
    statusMessage.value = "当前 WebUI 连接到外部兼容服务，不能改变其持续监控。";
    return;
  }
  const cfg = ACTION_CONFIG[action];
  busy.value = action;
  statusTone.value = "note";
  statusMessage.value = action === "rebuild" ? "正在重新汇总当前发票目录…" : action === "incremental" ? "正在增量更新当前发票目录…" : "正在执行操作…";
  try {
    const payload = await request<{ ok?: boolean; message?: string; error?: string }>(cfg.url, {
      method: "POST",
      body: cfg.body,
      timeoutMs: cfg.timeoutMs,
      acceptPartial: true,
    });
    const ok = payload.ok !== false;
    const message = (!ok && (payload.message || payload.error)) ? String(payload.message || payload.error) : cfg.success;
    statusTone.value = ok ? "ok" : "warn";
    statusMessage.value = message;
    toast(ok ? cfg.toast : message, ok ? "info" : "error");
    if (action === "start" || action === "stop" || action === "incremental" || action === "rebuild") {
      emit("reload");
      emit("stateChanged");
    }
  } catch (cause) {
    statusTone.value = "error";
    statusMessage.value = errorText(cause) || "运行控制失败。";
  } finally {
    busy.value = "";
  }
}

function triggerShutdown(): void {
  if (externallyManaged.value || busy.value) return;
  const behavior = props.preferences.system_shutdown_behavior;
  shutdownDirectBehavior.value = behavior === "keep_monitor" || behavior === "stop_monitor" ? behavior : undefined;
  shutdownModalOpen.value = true;
}

function closeShutdownModal(): void {
  shutdownModalOpen.value = false;
  shutdownDirectBehavior.value = undefined;
}
</script>

<template>
  <section class="settings-panel" aria-label="运行与监控">
    <div class="settings-panel__head">
      <h3>运行与监控</h3>
      <p>本地界面服务与独立后台监控分开管理：关闭窗口不会停止后台监控。</p>
    </div>

    <p v-if="error" class="banner banner--error" role="alert">读取运行状态失败：{{ error }}</p>

    <div class="settings-summary-grid" aria-label="服务运行概览">
      <article class="settings-summary-card">
        <span>本地界面服务</span>
        <strong>
          <span class="tag" :class="health?.ok ? 'pill-ok' : 'pill-warn'">
            {{ health?.ok ? "运行正常" : "状态未读取" }}
          </span>
        </strong>
        <small>提供本机页面与数据查询，仅在点击“关闭本系统”时停止。</small>
      </article>
      <article class="settings-summary-card">
        <span>独立文件监控</span>
        <strong>
          <span class="tag" :class="monitorTone(currentBridge) === 'ok' ? 'pill-ok' : monitorTone(currentBridge) === 'warn' ? 'pill-warn' : ''">
            {{ monitorLabel(currentBridge) }}
          </span>
        </strong>
        <small>
          {{
            currentBridge?.running
              ? (currentBridge.last_sync_at ? `最近同步：${currentBridge.last_sync_at}` : "正在监听当前发票目录变化")
              : "未启动；可点击下方「启动监控」自动同步新增或修改的发票。"
          }}
        </small>
      </article>
    </div>

    <article class="settings-card">
      <div class="settings-card__head">
        <div>
          <h4>监控控制与重新汇总 <WsInfoTip text="控制当前活动发票目录的后台自动监控，增量更新仅解析变动文件，重新汇总会全量扫描重建。" label="监控控制说明" /></h4>
        </div>
      </div>
      <div class="actions">
        <button type="button" class="primary" :disabled="externallyManaged || Boolean(busy) || running" :aria-busy="busy === 'start'" @click="runAction('start')">
          {{ busy === "start" ? "启动中…" : "启动监控" }}
        </button>
        <button type="button" :disabled="externallyManaged || Boolean(busy) || !running" :aria-busy="busy === 'stop'" @click="runAction('stop')">
          {{ busy === "stop" ? "停止中…" : "停止监控" }}
        </button>
        <button type="button" :disabled="Boolean(busy)" :aria-busy="busy === 'incremental'" @click="runAction('incremental')">
          {{ busy === "incremental" ? "更新中…" : "增量更新" }}
        </button>
        <button type="button" :disabled="Boolean(busy)" :aria-busy="busy === 'rebuild'" @click="runAction('rebuild')">
          {{ busy === "rebuild" ? "重建中…" : "重新汇总" }}
        </button>
        <button type="button" class="ghost" :disabled="Boolean(busy)" :aria-busy="busy === 'refresh'" @click="refreshRuntime">
          {{ busy === "refresh" ? "刷新中…" : "刷新状态" }}
        </button>
        <button type="button" class="ghost" :disabled="Boolean(busy)" :aria-busy="busy === 'openLog'" @click="runAction('openLog')">
          {{ busy === "openLog" ? "打开中…" : "打开监控日志" }}
        </button>
        <button type="button" class="ghost" :disabled="Boolean(busy)" :aria-busy="busy === 'openRuntime'" @click="runAction('openRuntime')">
          {{ busy === "openRuntime" ? "打开中…" : "打开运行目录" }}
        </button>
      </div>
      <p
        class="banner"
        :class="statusTone === 'error' ? 'banner--error' : statusTone === 'ok' ? 'banner--ok' : 'banner--note'"
        role="status"
      >{{ statusMessage }}</p>
    </article>

    <article class="settings-card settings-card--danger">
      <div class="settings-card__head">
        <div>
          <h4>关闭本系统 <WsInfoTip text="只停止本地界面服务，或者先停止独立监控再关闭；不会删除源发票和已生成产物。" label="关闭方式说明" /></h4>
        </div>
      </div>
      <div class="settings-shutdown-bar">
        <div>
          <span class="muted">当前关闭方式</span>
          <strong>{{ shutdownSummary.current }}</strong>
          <small class="muted">{{ shutdownSummary.hint }}</small>
        </div>
        <button
          type="button"
          class="danger-fill"
          :disabled="externallyManaged || Boolean(busy)"
          :title="externallyManaged ? '当前页面无权关闭外部服务' : ''"
          @click="triggerShutdown"
        >{{ shutdownSummary.button }}</button>
      </div>
      <p class="overview-notice" :class="{ 'overview-notice--warn': shutdownSummary.warn }" role="status">
        <span>{{ shutdownSummary.status }}</span>
      </p>
    </article>

    <!-- Low-level daemon PID, lock/stop paths, and heartbeats stay folded so settings remain calm. -->
    <details class="settings-card settings-details">
      <summary>查看进程与锁文件详情</summary>
      <div class="settings-details__body">
        <dl class="settings-kv settings-kv--inner">
          <div class="settings-kv__row"><dt>监控进程 PID</dt><dd>{{ running ? (currentBridge?.pid || "--") : "--" }}</dd></div>
          <div class="settings-kv__row"><dt>文件监听模式</dt><dd>{{ currentBridge?.observer_active ? "实时文件事件" : currentBridge?.ready ? "周期巡检兜底" : "未就绪" }}</dd></div>
          <div class="settings-kv__row"><dt>最近同步方式</dt><dd>{{ triggerLabelZh(currentBridge?.last_trigger) }}</dd></div>
          <div class="settings-kv__row"><dt>最近同步时间</dt><dd>{{ currentBridge?.last_sync_at || "--" }}</dd></div>
          <div class="settings-kv__row"><dt>最近心跳时间</dt><dd>{{ currentBridge?.last_heartbeat_at || "--" }}</dd></div>
          <div class="settings-kv__row"><dt>最近文件事件</dt><dd>{{ currentBridge?.last_event_at || "--" }}</dd></div>
          <div class="settings-kv__row">
            <dt>运行锁状态</dt>
            <dd>
              <span class="tag" :class="currentBridge?.lock_exists ? 'pill-ok' : ''">{{ currentBridge?.lock_exists ? "已持有" : "无" }}</span>
              <span v-if="currentBridge?.lock_path" class="settings-path" :title="currentBridge.lock_path">{{ currentBridge.lock_path }}</span>
            </dd>
          </div>
          <div class="settings-kv__row">
            <dt>停止标记</dt>
            <dd>
              <span class="tag" :class="currentBridge?.stop_file_exists ? 'pill-warn' : ''">{{ currentBridge?.stop_file_exists ? "存在" : "无" }}</span>
              <span v-if="currentBridge?.stop_file_path" class="settings-path" :title="currentBridge.stop_file_path">{{ currentBridge.stop_file_path }}</span>
            </dd>
          </div>
          <div class="settings-kv__row">
            <dt>日志文件</dt>
            <dd><span class="settings-path" :title="currentBridge?.log_path">{{ currentBridge?.log_path || "--" }}</span></dd>
          </div>
        </dl>
      </div>
    </details>

    <ShutdownDialog
      v-if="shutdownModalOpen"
      :direct-behavior="shutdownDirectBehavior"
      @close="closeShutdownModal"
      @remembered="emit('shutdownRemembered', $event)"
    />
  </section>
</template>
