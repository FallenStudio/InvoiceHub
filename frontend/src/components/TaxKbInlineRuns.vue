<script setup lang="ts">
import type { TaxKbInlineNode } from "../taxKbMarkdown";

// Renders pre-tokenized inline Markdown nodes safely as Vue text/link nodes (zero v-html).
defineProps<{ nodes?: readonly TaxKbInlineNode[] }>();
</script>

<template>
  <template v-for="(node, idx) in nodes || []" :key="idx">
    <strong v-if="node.kind === 'strong'">{{ node.text }}</strong>
    <em v-else-if="node.kind === 'em'">{{ node.text }}</em>
    <span v-else-if="node.kind === 'code'" class="tax-kb-inline-code">{{ node.text }}</span>
    <a
      v-else-if="node.kind === 'link' && node.href"
      :href="node.href"
      target="_blank"
      rel="noopener noreferrer"
    >{{ node.text }}</a>
    <template v-else>{{ node.text }}</template>
  </template>
</template>
