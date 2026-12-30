<script setup lang="ts">
import type { CompareFocus } from "../compareFocus";

defineProps<{ focus: CompareFocus }>();
const emit = defineEmits<{ clear: [] }>();
</script>

<template>
  <section class="review-evidence" aria-label="核对链路明细">
    <header class="review-evidence__head">
      <strong>{{ focus.label }}</strong>
      <button type="button" class="ghost" @click="emit('clear')">清除筛选</button>
    </header>
    <ol class="review-evidence__steps">
      <li v-for="step in focus.steps" :key="step">{{ step }}</li>
    </ol>
  </section>
</template>
