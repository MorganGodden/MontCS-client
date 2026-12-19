<script setup lang="ts">
// A picture of a recording or a finished video. Without one it says so, striped like a clip in the timeline.
const props = defineProps<{ src?: string, none?: string }>()
const failed = ref(false)
watch(() => props.src, () => { failed.value = false })
</script>

<template>
  <span class="relative block aspect-video overflow-hidden rounded-[4px] bg-black ring-1 ring-(--ui-text-highlighted)/10">
    <img v-if="src && !failed" :src="src" alt="" loading="lazy" decoding="async" class="size-full object-contain" @error="failed = true">
    <span v-else class="grid size-full place-items-center bg-[repeating-linear-gradient(135deg,var(--ui-bg-elevated)_0_6px,var(--ui-bg-accented)_6px_12px)]">
      <span class="rounded-[2px] bg-elevated px-1.5 text-center text-xs text-muted">{{ src ? 'No picture' : none }}</span>
    </span>
  </span>
</template>
