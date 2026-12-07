<script setup lang="ts">
import { computed } from "vue";
import {
  SNAPSHOT_LABELS,
  SOURCE_BLOCKED_MODULES,
  SOURCE_READONLY_MODULES,
  type ServerSource,
  type ServerSourceCapabilities,
} from "../stores/sources";

const props = withDefaults(
  defineProps<{
    source: ServerSource;
    capabilities: ServerSourceCapabilities | null;
    compact?: boolean;
  }>(),
  { compact: false },
);

const snapshotLabel = computed(() => {
  if (props.source.snapshot === "none") return SNAPSHOT_LABELS.none;
  if (props.source.connection !== "online" && props.source.snapshot) return "离线（沿用上次快照）";
  return SNAPSHOT_LABELS[props.source.snapshot] ?? props.source.snapshot;
});

const snapshotTone = computed(() => {
  if (props.source.snapshot === "current" && props.source.connection === "online") return "pill-ok";
  if (props.source.snapshot && props.source.snapshot !== "none") return "pill-warn";
  return "";
});

const cursorModeLabel = computed(() => {
  if (!props.capabilities) return "目录轻量核对";
  return props.capabilities.change_cursor ? "可靠变更游标" : "目录轻量核对（无免枚举游标）";
});
</script>

<template>
  <div class="source-status-badges" :class="{ 'source-status-badges--compact': compact }">
    <div class="source-status-badges__row">
      <span class="tag" :class="snapshotTone">{{ snapshotLabel }}</span>
      <span class="tag">{{ cursorModeLabel }}</span>
      <span v-if="source.last_verified_at" class="muted">最后核验：{{ source.last_verified_at }}</span>
    </div>

    <div v-if="source.modules" class="source-status-badges__modules" aria-label="服务器只读模块接入状态">
      <span
        v-for="mod in SOURCE_READONLY_MODULES"
        :key="mod.key"
        class="tag"
        :class="source.modules[mod.key] ? 'pill-ok' : ''"
      >{{ mod.label }}：{{ source.modules[mod.key] ? "只读已接" : "未绑定" }}</span>
      <span
        v-for="mod in SOURCE_BLOCKED_MODULES"
        :key="mod.key"
        class="tag"
      >{{ mod.label }}：未接入</span>
    </div>
  </div>
</template>

<style scoped>
.source-status-badges {
  display: grid;
  gap: 6px;
  min-width: 0;
}
.source-status-badges__row,
.source-status-badges__modules {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  font-size: 12px;
}
.source-status-badges--compact .tag {
  font-size: 11.5px;
}
</style>
