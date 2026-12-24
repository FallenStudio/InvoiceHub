<script setup lang="ts">
import { vTooltip } from "../tooltip";
import WorkspaceIcon from "./WorkspaceIcon.vue";

withDefaults(
  defineProps<{
    text: string;
    label?: string;
  }>(),
  {
    label: "说明",
  },
);
</script>

<template>
  <button
    v-if="text"
    v-tooltip="text"
    type="button"
    class="ws-info-tip"
    :aria-label="label"
  ><WorkspaceIcon name="help" /></button>
</template>
