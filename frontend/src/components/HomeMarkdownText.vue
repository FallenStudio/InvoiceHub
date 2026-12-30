<script setup lang="ts">
import { computed } from "vue";
import { parseTaskInlineMarkdown } from "../homeTasksMarkdown";

const props = defineProps<{ text: string }>();
const nodes = computed(() => parseTaskInlineMarkdown(props.text));
</script>

<template>
  <span class="home-md-inline">
    <template v-for="(node, idx) in nodes" :key="idx">
      <strong v-if="node.kind === 'strong'">{{ node.text }}</strong>
      <em v-else-if="node.kind === 'em'">{{ node.text }}</em>
      <code v-else-if="node.kind === 'code'">{{ node.text }}</code>
      <del v-else-if="node.kind === 'del'">{{ node.text }}</del>
      <a
        v-else-if="node.kind === 'link' && node.href"
        :href="node.href"
        target="_blank"
        rel="noopener noreferrer"
        @click.stop
      >{{ node.text }}</a>
      <template v-else>{{ node.text }}</template>
    </template>
  </span>
</template>
