<script setup lang="ts">
import type { ModuleId } from "../modules";
import WorkspaceOcr from "./WorkspaceOcr.vue";
import WorkspaceSettings from "./WorkspaceSettings.vue";
defineProps<{ module: ModuleId; path: string; label: string; active: boolean; recovery: boolean }>();
const emit = defineEmits<{
  navigate: [path: string];
  appearance: [];
  stateChanged: [];
  openFeedback: [kind?: "bug" | "feature"];
  openServerConnect: [];
  openServerPanel: [sourceId: string];
}>();
</script>

<template>
  <section class="workspace-module workspace-module--native" :class="{ 'workspace-module--settings': module === 'settings' }" :aria-label="label + '工作区'">
    <WorkspaceSettings
      v-if="module === 'settings'"
      :active="active"
      :recovery="recovery"
      @open-feedback="emit('openFeedback', $event)"
      @appearance="emit('appearance')"
      @state-changed="emit('stateChanged')"
      @navigate="emit('navigate', $event)"
      @open-server-connect="emit('openServerConnect')"
      @open-server-panel="emit('openServerPanel', $event)"
    />
    <template v-else-if="module === 'ocr'">
      <header class="module-context"><h2>OCR</h2><p>全局 PaddleOCR 服务配置与单文件识别，不随公司切换</p></header>
      <WorkspaceOcr :active="active" @navigate="emit('navigate', $event)" />
    </template>
  </section>
</template>
