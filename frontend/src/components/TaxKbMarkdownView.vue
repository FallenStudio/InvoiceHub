<script setup lang="ts">
import type { TaxKbBlockNode } from "../taxKbMarkdown";
import TaxKbInlineRuns from "./TaxKbInlineRuns.vue";

withDefaults(
  defineProps<{
    blocks: readonly TaxKbBlockNode[];
    highlightedBlockId?: string;
    interactiveClauses?: boolean;
  }>(),
  { highlightedBlockId: "", interactiveClauses: false },
);

const emit = defineEmits<{ jumpClause: [clauseRef: string] }>();
</script>

<template>
  <div class="tax-kb-md">
    <template v-for="block in blocks" :key="block.id">
      <component
        :is="`h${Math.max(2, Math.min(6, block.level || 2))}`"
        v-if="block.kind === 'heading'"
        :data-kb-block-id="block.id"
        class="tax-kb-md__block"
        :class="{ 'is-highlighted': highlightedBlockId === block.id }"
      >
        <TaxKbInlineRuns
          :nodes="block.inlines"
          :interactive-clauses="interactiveClauses"
          @jump-clause="emit('jumpClause', $event)"
        />
      </component>

      <blockquote
        v-else-if="block.kind === 'blockquote'"
        :data-kb-block-id="block.id"
        class="tax-kb-md__block"
        :class="{ 'is-highlighted': highlightedBlockId === block.id }"
      >
        <TaxKbInlineRuns
          :nodes="block.inlines"
          :interactive-clauses="interactiveClauses"
          @jump-clause="emit('jumpClause', $event)"
        />
      </blockquote>

      <pre
        v-else-if="block.kind === 'code'"
        :data-kb-block-id="block.id"
        class="tax-kb-md__block tax-kb-md__code"
        :class="{ 'is-highlighted': highlightedBlockId === block.id }"
      >{{ block.text }}</pre>

      <div
        v-else-if="block.kind === 'table'"
        :data-kb-block-id="block.id"
        class="tax-kb-md__block tax-kb-md__table-wrap"
        :class="{ 'is-highlighted': highlightedBlockId === block.id }"
      >
        <table>
          <thead>
            <tr>
              <th v-for="(cell, ci) in block.headers" :key="ci">
                <TaxKbInlineRuns
                  :nodes="cell"
                  :interactive-clauses="interactiveClauses"
                  @jump-clause="emit('jumpClause', $event)"
                />
              </th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(row, ri) in block.rows" :key="ri">
              <td v-for="(cell, ci) in row" :key="ci">
                <TaxKbInlineRuns
                  :nodes="cell"
                  :interactive-clauses="interactiveClauses"
                  @jump-clause="emit('jumpClause', $event)"
                />
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <component
        :is="block.ordered ? 'ol' : 'ul'"
        v-else-if="block.kind === 'list'"
        :data-kb-block-id="block.id"
        class="tax-kb-md__block"
        :class="{ 'is-highlighted': highlightedBlockId === block.id }"
      >
        <li v-for="(itemNodes, li) in block.items" :key="li">
          <TaxKbInlineRuns
            :nodes="itemNodes"
            :interactive-clauses="interactiveClauses"
            @jump-clause="emit('jumpClause', $event)"
          />
        </li>
      </component>

      <p
        v-else
        :data-kb-block-id="block.id"
        class="tax-kb-md__block"
        :class="{ 'is-highlighted': highlightedBlockId === block.id }"
      >
        <TaxKbInlineRuns
          :nodes="block.inlines"
          :interactive-clauses="interactiveClauses"
          @jump-clause="emit('jumpClause', $event)"
        />
      </p>
    </template>
  </div>
</template>
