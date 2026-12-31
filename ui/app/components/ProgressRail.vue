<script setup lang="ts">
// The rule that fills (DESIGN.md, Progress). fraction null: nobody knows how long it takes.
const props = defineProps<{ label: string, fraction: number | null }>()
const percent = computed(() => props.fraction == null ? undefined : Math.round(props.fraction * 100))
</script>

<template>
  <div role="progressbar" :aria-label="label" aria-valuemin="0" aria-valuemax="100" :aria-valuenow="percent" class="shrink-0 overflow-hidden bg-(--ui-border-accented)">
    <!-- the whole rule, faint: a part of it would read as that much being done -->
    <div v-if="percent == null" class="h-full animate-pulse bg-primary/40" />
    <div v-else class="h-full bg-primary transition-[width] duration-700 ease-out" :style="{ width: `${percent}%` }" />
  </div>
</template>
