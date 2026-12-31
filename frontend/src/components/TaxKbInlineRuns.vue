<script setup lang="ts">
import type { TaxKbInlineNode } from "../taxKbMarkdown";

// Renders pre-tokenized inline Markdown nodes safely as Vue text/link/clause-button nodes (zero v-html).
const props = withDefaults(
  defineProps<{
    nodes?: readonly TaxKbInlineNode[];
    interactiveClauses?: boolean;
  }>(),
  { nodes: undefined, interactiveClauses: false },
);

const emit = defineEmits<{ jumpClause: [clauseRef: string] }>();
</script>

<template>
  <template v-for="(node, idx) in props.nodes || []" :key="idx">
    <strong v-if="node.kind === 'strong'">{{ node.text }}</strong>
    <em v-else-if="node.kind === 'em'">{{ node.text }}</em>
    <span v-else-if="node.kind === 'code'" class="tax-kb-inline-code">{{ node.text }}</span>
    <button
      v-else-if="node.kind === 'clause_ref' && node.clauseRef && props.interactiveClauses"
      type="button"
      class="tax-kb-clause-btn tax-kb-clause-btn--inline"
      @click="emit('jumpClause', node.clauseRef)"
    >{{ node.text }}</button>
    <span v-else-if="node.kind === 'clause_ref'" class="tag">{{ node.text }}</span>
    <a
      v-else-if="node.kind === 'link' && node.href"
      :href="node.href"
      target="_blank"
      rel="noopener noreferrer"
    >{{ node.text }}</a>
    <template v-else>{{ node.text }}</template>
  </template>
</template>
